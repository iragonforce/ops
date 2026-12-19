#!/usr/bin/python3
# Relay the existing Checkmk monitoring request. See relay.py(1) for source and integration details.
"""Forced SSH command on Nexus, root owned; four fixed read-only collectors."""

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path("/etc/nexus/secrets/checkmk")
RELAY = "/usr/local/libexec/checkmk/relay.py"
PEERS = {
    "qubit": ("iragonforce@100.103.67.56", b"qubit"),
    "tensor": ("iragonforce@100.114.178.50", b"tensor"),
    "udr7": ("root@192.168.1.1", b"Dream-Router-7"),
}
COLLECTORS = {"nexus", *PEERS}


def check_identity(output, expected):
    header = output.split(b"\n<<<", 1)[0].splitlines()
    names = [line for line in header if line.startswith(b"Hostname:")]
    return bool(header and header[0] == b"<<<check_mk>>>" and names == [b"Hostname: " + expected])


def main(args):
    if args == ["--help"]:
        print("Usage: relay.py nexus|qubit|tensor|udr7\n"
              "       relay.py --from-ssh (fixed authorized_keys command)\n"
              "See relay.py(1) for deployment and validation.")
        return
    from_ssh = args == ["--from-ssh"]
    host = os.environ.get("SSH_ORIGINAL_COMMAND", "") if from_ssh else (args[0] if len(args) == 1 else "")
    if host not in COLLECTORS:
        raise SystemExit("Collector must be nexus, qubit, tensor, or udr7")
    if from_ssh:
        os.execv("/usr/bin/sudo", ["sudo", "-n", "--", RELAY, host])

    if host == "nexus":
        command = ["/usr/local/libexec/checkmk/agent-linux"]
        expected = b"nexus"
    else:
        target, expected = PEERS[host]
        command = ["/usr/bin/ssh", "-F", "/dev/null", "-T", "-o", "BatchMode=yes",
                   "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8",
                   "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=2",
                   "-o", "UserKnownHostsFile=" + str(ROOT / "known_hosts"),
                   "-i", str(ROOT / "relay_ed25519"), target]
    try:
        data = subprocess.run(command, check=True, stdout=subprocess.PIPE, timeout=80).stdout
        if not check_identity(data, expected):
            raise SystemExit(f"Checkmk collector {host}: missing or unexpected agent identity")
        if host == "nexus":
            local = subprocess.run(["/usr/bin/python3", "/usr/local/libexec/checkmk/local-checks.py"],
                                   check=True, stdout=subprocess.PIPE, timeout=80).stdout
            data = data.rstrip(b"\n") + b"\n<<<local:sep(0)>>>\n" + local
    except (subprocess.SubprocessError, OSError) as exc:
        raise SystemExit(f"Checkmk collector {host} failed ({type(exc).__name__})") from None
    sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main(sys.argv[1:])
