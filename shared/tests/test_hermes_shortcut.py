"""Exercise the host launcher against an isolated tmux server and a TUI fixture."""

from concurrent.futures import ThreadPoolExecutor
import importlib.machinery
import importlib.util
from io import BytesIO
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / "hosts/nexus/files/usr/local/bin/hermes-shortcut"
loader = importlib.machinery.SourceFileLoader("hermes_shortcut", str(SOURCE))
launcher = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(launcher)

PROMPT = b'/skills; $(printf forbidden) `id` "quoted"\nsecond line\ttext\n'


class ShortcutTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="shortcut-test-")))
        tmux = ("/usr/bin/tmux", "-f", "/dev/null", "-S", str(root / "socket"))
        self.addCleanup(subprocess.run, [*tmux, "kill-server"], capture_output=True, timeout=4)
        self.tmux = tmux
        self.root = root
        (root / "cache").mkdir()
        (root / str(os.getuid())).mkdir()
        (root / "expected").write_bytes(PROMPT)
        docker = root / "docker"
        docker.write_text("""#!/usr/bin/python3
import json, os, re, sys
from pathlib import Path
mode = sys.argv[2]
assert sys.argv[1] == 'exec'
assert '--user' in sys.argv and 'hermes' in sys.argv
root = os.path.dirname(sys.argv[0])
argv = sys.argv[sys.argv.index('python3'):]
if argv[1:3] == ['-m', 'gateway.photon_shortcut_status']:
    assert '/opt/hermes' in sys.argv
    control = Path(root) / 'control'
    behavior = control.read_text() if control.exists() else ''
    if argv[3] == 'check':
        assert mode == '--user'
        session_id = argv[4]
        assert re.fullmatch(r'fixture-[a-f0-9]{32}', session_id)
        marker = Path(root) / 'cache' / session_id.replace('fixture-', 'shortcut-')
        assert json.loads((marker / 'hermes-tui-active-session-exact.json').read_text())['session_id'] == session_id
        print(json.dumps({'attached': behavior != 'route-unverified', 'admitted': True}))
    else:
        assert argv[3:] == ['notify'] and mode == '-i'
        message = sys.stdin.buffer.read()
        with (Path(root) / 'notices').open('ab', buffering=0) as notices:
            notices.write(message)
        if behavior == 'notify-failed':
            sys.exit(1)
    sys.exit(0)
assert '--workdir' in sys.argv and '/opt/data/workspace' in sys.argv
os.environ['PATH'] = root + os.pathsep + os.environ['PATH']
os.environ['FIXTURE_ROOT'] = root
assert mode == {'stage': '-i', 'tui': '-it', 'receipt': '--user', 'discard': '--user'}[argv[3]]
os.execv('/usr/bin/python3', argv)
""")
        hermes = root / "hermes"
        hermes.write_text("""#!/usr/bin/python3
import json, os, sys, time
from pathlib import Path
assert sys.argv[1:] == ['--tui']
assert sys.stdin.isatty() and sys.stdout.isatty()
directory = Path(os.environ['TMPDIR'])
assert not (directory / 'prompt').exists()
message = os.environ['HERMES_TUI_QUERY'].encode()
if message == b'no receipt':
    time.sleep(8)
else:
    assert message == (Path(os.environ['FIXTURE_ROOT']) / 'expected').read_bytes()
    session_id = 'fixture-' + directory.name.removeprefix('shortcut-')
    marker = directory / 'hermes-tui-active-session-exact.json'
    marker.write_text(json.dumps({'session_id': session_id}))
    time.sleep(8)
""")
        for executable in (docker, hermes):
            executable.chmod(0o700)
        self.enterContext(patch.multiple(
            launcher,
            TMUX=tmux,
            DOCKER=(str(docker),),
            RUNTIME_DIR=root,
            ATTACH_SECONDS=2,
            CONTAINER_CODE=launcher.CONTAINER_CODE.replace("'/opt/data/cache'", repr(str(root / "cache"))),
        ))
        self.enterContext(patch.object(launcher.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=os.getuid())))
        self.tmux_run("new-session", "-d", "-s", "nexus", "/usr/bin/sleep", "12")
        self.tmux_run("new-window", "-d", "-t", "nexus:4", "/usr/bin/sleep", "12")

    def tmux_run(self, *args):
        return subprocess.run(
            [*self.tmux, *args], check=True, capture_output=True, text=True, timeout=4
        ).stdout

    def test_concurrent_literal_launches_open_tty_and_return_exact_receipts(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(launcher.launch, (BytesIO(PROMPT), BytesIO(PROMPT))))
        self.assertEqual({result["window_index"] for result in results}, {3, 5}, results)
        self.assertEqual(len({result["pane_id"] for result in results}), 2)
        for result in results:
            with self.subTest(window=result["window_index"]):
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["attachment_status"], "attached")
                self.assertEqual(result["notification_status"], "sent")
                self.assertEqual(result["session_id"], "fixture-" + result["launch_id"])
                self.assertEqual(
                    self.tmux_run("display-message", "-p", "-t", result["pane_id"], "#{window_name}").strip(),
                    result["window_name"],
                )
                self.assertNotIn("printf forbidden", self.tmux_run("capture-pane", "-p", "-t", result["pane_id"]))
                notice = f"Open the nexus tmux window {result['window_index']} ({result['window_id']}), pane {result['pane_id']}."
                self.assertIn(notice, (self.root / "notices").read_text())

    def test_live_pane_without_receipt_stays_unconfirmed(self):
        result = launcher.launch(BytesIO(b"no receipt"))
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["stage"], "attach")
        self.assertEqual(result["attachment_status"], "unconfirmed")
        self.assertIsNone(result["session_id"])
        self.assertEqual(
            self.tmux_run("display-message", "-p", "-t", result["pane_id"], "#{pane_dead}").strip(), "0"
        )

    def test_startup_admission_without_photon_route_sends_only_a_failure_notice(self):
        (self.root / "control").write_text("route-unverified")
        result = launcher.launch(BytesIO(PROMPT))
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["stage"], "photon")
        self.assertEqual(result["attachment_status"], "attached")
        self.assertTrue(result["admitted"])
        self.assertFalse(result["photon_attached"])
        self.assertEqual(result["notification_status"], "sent")
        self.assertEqual(
            (self.root / "notices").read_text(),
            "Hermes Shortcut could not complete startup admission and Photon routing verification.\n",
        )

    def test_notification_failure_preserves_verified_launch(self):
        (self.root / "control").write_text("notify-failed")
        result = launcher.launch(BytesIO(PROMPT))
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["admitted"])
        self.assertTrue(result["photon_attached"])
        self.assertEqual(result["notification_status"], "failed")
        self.assertEqual(len((self.root / "notices").read_text().splitlines()), 1)

    def test_invalid_input_sends_a_fixed_failure_notice_without_allocating(self):
        windows = self.tmux_run("list-windows", "-t", "nexus", "-F", "#{window_id}")
        result = launcher.launch(BytesIO(b"private input\x00"))
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(result["notification_status"], "sent")
        self.assertEqual(self.tmux_run("list-windows", "-t", "nexus", "-F", "#{window_id}"), windows)
        self.assertEqual(
            (self.root / "notices").read_text(),
            "Hermes Shortcut could not complete input validation.\n",
        )
