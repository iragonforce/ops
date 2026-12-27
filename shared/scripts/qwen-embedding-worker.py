#!/usr/bin/env python3
"""Restricted, local Qwen FP16 stdio worker. See qwen-embedding-worker(1)."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import uuid

import embedding_activity as activity
import memory_routes as routes


def run(*command):
    return subprocess.check_output(command, timeout=2, stderr=subprocess.DEVNULL)


def signals(host):
    if host == 'qubit':
        pm = '/usr/bin/pmset'
        idle = routes.hid_idle(run('/usr/sbin/ioreg', '-a', '-c', 'IOHIDSystem', '-d', '1', '-r'))
        ac = b'AC Power' in run(pm, '-g', 'batt').splitlines()[0]
        thermal = run(pm, '-g', 'therm').decode().strip().splitlines()
        normal = thermal == ['Note: No thermal warning level has been recorded',
                             'Note: No performance warning level has been recorded',
                             'Note: No CPU power status has been recorded']
        vm = run('/usr/bin/vm_stat').decode()
        free = int(re.search(r'Pages free:\s*(\d+)', vm)[1]) * int(re.search(r'page size of (\d+)', vm)[1])
        pressure = int(re.search(rb'free percentage: (\d+)%', run('/usr/bin/memory_pressure', '-Q'))[1])
        return dict(available=free, idle=idle, ac=ac, thermal=normal and pressure >= 30)
    available = int(re.search(r'MemAvailable:\s*(\d+)', Path('/proc/meminfo').read_text())[1])*1024
    return dict(available=available)


def ready(host):
    home = activity.profile(host)
    if not (home / 'embedding-capacity.json').is_file():
        return False
    cfg = json.loads(routes.read_private(home, 'embedding-capacity.json'))
    if set(cfg) != {'host', 'peak', 'artifact'} or cfg['host'] != host or cfg['artifact'] != routes.PIN:
        return False
    status = signals(host)
    return (routes.mac_ok if host == 'qubit' else routes.capacity)(peak=cfg['peak'], **status)


def result(root, job):
    if not isinstance(job, str) or str(uuid.UUID(job)) != job:
        raise ValueError('invalid job')
    try:
        return json.loads(routes.read_private(root, job + '.json'))
    except FileNotFoundError:
        return dict(job_id=job, state='absent')


def submit(host, root, data):
    job = data['job_id']
    if data != routes.envelope(job, data['inputs'], data['stage']):
        raise ValueError('invalid envelope')
    with routes.locked(root, 'worker'):
        saved = result(root, job)
        if saved['state'] != 'absent':
            if saved['digest'] != data['digest'] or saved['stage'] != data['stage']:
                raise ValueError('receipt collision')
            return saved
        if not ready(host):
            return dict(job_id=job, state='not_accepted')
        def notify(state):
            activity.notify(host, job, data['stage'], state, 1, len(data['inputs']), routes.MODEL)
        record = dict(job_id=job, digest=data['digest'], stage=data['stage'], state='running')
        routes.save(root, job + '.json', record)
        notify('running')
        try:
            cpu = host == 'nexus'
            endpoint = 'http://qdrant-writer-embedding:11434' if cpu else 'http://127.0.0.1:11434'
            batch = routes.ollama_vectors(data['inputs'], endpoint=endpoint, cpu=cpu,
                                           timeout=2 if data['stage'] == 'query' else 180)
        except Exception:
            routes.save(root, job + '.json', dict(record, state='failed'))
            notify('failed')
            raise
        routes.save(root, job + '.json', dict(record, state='completed', result=batch))
        notify('completed')
        return result(root, job)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['probe', 'submit', 'result', 'flush-activity'])
    action = parser.parse_args().action
    host = 'qubit' if sys.platform == 'darwin' and socket.gethostname().split('.')[0].lower() == 'qubit' else 'nexus'
    home = activity.profile(host)
    if os.geteuid() == 0 or (host == 'nexus' and (sys.platform != 'linux' or os.geteuid() != 10000)):
        raise ValueError('wrong identity')
    activity.settings(home, host)
    root = home / 'embedding-receipts'
    if action == 'probe':
        return dict(host=host, profile=activity.PROFILES[host], admitted=ready(host), signals=signals(host))
    if action == 'flush-activity':
        return {'flushed': activity.flush_local(host)}
    limit = routes.MAX_WIRE_BYTES + 2048
    raw = sys.stdin.buffer.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('oversize')
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError('invalid request')
    if action == 'result' and set(data) == {'job_id'}:
        with routes.locked(root, 'worker'):
            return result(root, data['job_id'])
    if action == 'submit':
        return submit(host, root, data)
    raise ValueError('invalid request')


if __name__ == '__main__':
    try:
        print(json.dumps(main(), allow_nan=False, separators=(',', ':')))
    except Exception:
        sys.exit('STOP: local embedding worker refused or could not verify the request')
