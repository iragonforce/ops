"""Validate active Compose binds and fixed addresses before stack(1) starts a project."""

import json
from pathlib import Path
import subprocess
import sys


def check_service(name, service):
    if service.get('profiles'):
        return
    for mount in service.get('volumes', []):
        if mount.get('type') == 'bind' and not Path(mount['source']).exists():
            raise SystemExit(f'Missing source for {name}: {mount["source"]}')

    running = None
    for network in service.get('networks', {}).values():
        ip = (network or {}).get('ipv4_address')
        if not ip or not ip.startswith(('192.168.2.', '192.168.3.', '192.168.4.', '192.168.5.')):
            continue
        if running is None:
            existing = subprocess.run(['docker', 'inspect', '--type', 'container', '--format',
                                       '{{.State.Running}}', service.get('container_name', name)],
                                      capture_output=True, text=True)
            running = existing.returncode == 0 and existing.stdout.strip() == 'true'
        if running:
            return
        vlan = ip.split('.')[2]
        probe = subprocess.run(['arping', '-D', '-c', '2', '-w', '3', '-I', 'enp6s0.' + vlan, ip],
                               capture_output=True)
        if probe.returncode:
            raise SystemExit(f'Address conflict or failed probe for {name}: {ip}')


def main(file):
    model = subprocess.check_output(['docker', 'compose', '-f', file, 'config', '--format', 'json'],
                                    text=True)
    for name, service in json.loads(model)['services'].items():
        check_service(name, service)


if __name__ == '__main__':
    main(sys.argv[1])
