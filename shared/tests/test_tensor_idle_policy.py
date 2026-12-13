"""Non-destructive checks for the two-stage idle policy and local helper names.

No test invokes actual Hyprland, hibernate, RGB, CPU/GPU power controls or DPMS.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / 'hosts/tensor/files'
CONFIG = FILES / '.config/hypr/hypridle.conf'
ACTION = FILES / '.local/bin/idle-action'
MEDIA = FILES / '.local/bin/idle-media'
CAFFEINATE = FILES / '.local/bin/caffeinate'


class IdleConfigurationTests(unittest.TestCase):
    def test_two_5_and_10_minute_listeners(self):
        text = CONFIG.read_text()
        blocks = re.findall(r'listener\s*\{([^}]*)\}', text, flags=re.S)
        self.assertEqual(len(blocks), 2)
        for block, timeout, action in zip(blocks, (300, 600), ('lock', 'standby')):
            self.assertRegex(block, rf'(?m)^\s*timeout\s*=\s*{timeout}\s*$')
            self.assertRegex(block, rf'(?m)^\s*on-timeout\s*=\s*\S*/idle-action {action}\s*$')
            self.assertRegex(block, r'(?m)^\s*condition_cmd\s*=\s*\S*/idle-media\s*$')
            self.assertRegex(block, r'(?m)^\s*condition_retry\s*=\s*15\s*$')
            self.assertRegex(block, r'(?m)^\s*ignore_inhibit\s*=\s*false\s*$')

    def test_no_redundant_helper_names_or_auto_purge(self):
        for content in (CONFIG.read_text(), ACTION.read_text(), MEDIA.read_text()):
            self.assertNotIn('tensor-idle-action', content)
            self.assertNotIn('tensor-idle-media', content)
            self.assertNotIn('vram_purge', content)
            self.assertNotIn('SIGTERM', content)
        self.assertNotIn('hibernate', re.findall(r'listener\s*\{([^}]*)\}', CONFIG.read_text(), re.S)[0])


class IdleActionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.runtime = self.home / 'runtime'
        self.runtime.mkdir(mode=0o700)
        localbin = self.home / '.local/bin'
        localbin.mkdir(parents=True)
        (self.home / '.config/hypr/scripts').mkdir(parents=True)
        fakebin = self.home / 'fakebin'
        fakebin.mkdir()
        self.log = self.home / 'events.txt'
        self.log.write_text('')
        self._script(localbin / 'idle-media', '#!/bin/sh\n[ "${TEST_BLOCKED:-0}" != 1 ]\n')
        self._script(localbin / 'hibernate', '#!/bin/sh\nprintf "hibernate:%s\\n" "$1" >> "$TEST_LOG"\n')
        self._script(self.home / '.config/hypr/scripts/lock-manual.sh',
                     '#!/bin/sh\nprintf "lock\\n" >> "$TEST_LOG"\n')
        self._script(fakebin / 'pidof', '#!/bin/sh\n[ "${TEST_LOCKED:-0}" = 1 ]\n')
        self.env = {**os.environ, 'HOME': str(self.home),
                    'XDG_RUNTIME_DIR': str(self.runtime),
                    'PATH': str(fakebin) + os.pathsep + os.environ['PATH'],
                    'TEST_LOG': str(self.log), 'TEST_BLOCKED': '0', 'TEST_LOCKED': '0'}

    @staticmethod
    def _script(path, body):
        path.write_text(body)
        path.chmod(0o700)

    def call(self, action, *, blocked='0', locked='0'):
        return subprocess.run(['bash', str(ACTION), action], capture_output=True,
                              text=True, timeout=3,
                              env={**self.env, 'TEST_BLOCKED': blocked, 'TEST_LOCKED': locked})

    def events(self):
        return self.log.read_text().splitlines()

    def test_five_minutes_only_locks(self):
        self.assertEqual(self.call('lock').returncode, 0)
        self.assertEqual(self.events(), ['lock'])

    def test_second_timeout_enters_visual_standby_only_with_lock(self):
        self.assertEqual(self.call('standby', locked='1').returncode, 0)
        self.assertEqual(self.events(), ['hibernate:enter'])

    def test_standby_refused_if_lock_never_appeared(self):
        self.assertEqual(self.call('standby').returncode, 0)
        self.assertEqual(self.events(), [])

    def test_existing_lock_not_relaunched(self):
        self.assertEqual(self.call('lock', locked='1').returncode, 0)
        self.assertEqual(self.events(), [])

    def test_standby_marker_suppresses_both_actions(self):
        (self.runtime / 'tensor-visual-standby.json').write_text('standby\n')
        self.assertEqual(self.call('lock').returncode, 0)
        self.assertEqual(self.call('standby', locked='1').returncode, 0)
        self.assertEqual(self.events(), [])

    def test_symlink_marker_suppresses_both_actions(self):
        (self.runtime / 'tensor-visual-standby.json').symlink_to(
            self.home / 'missing')
        self.assertEqual(self.call('lock').returncode, 0)
        self.assertEqual(self.call('standby', locked='1').returncode, 0)
        self.assertEqual(self.events(), [])

    def test_playback_or_caffeinate_blocks_both_actions(self):
        for action in ('lock', 'standby'):
            self.assertEqual(self.call(action, blocked='1', locked='1').returncode, 0)
        self.assertEqual(self.events(), [])

    def test_unknown_action_rejected_without_side_effects(self):
        self.assertEqual(self.call('invalid').returncode, 2)
        self.assertEqual(self.events(), [])


class MediaAndCaffeinateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.bin = self.home / 'fakebin'
        self.bin.mkdir()
        self._script('pactl', '#!/bin/sh\necho "[]"\n')
        self._script('playerctl', '#!/bin/sh\nif [ "${TEST_PLAYING:-0}" = 1 ]; then printf "spotify\\tPlaying\\n"; fi\n')
        self.env = {**os.environ, 'HOME': str(self.home),
                    'PATH': str(self.bin) + os.pathsep + os.environ['PATH'],
                    'TEST_PLAYING': '0'}

    def _script(self, name, text):
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o700)

    def media(self, *args, playing='0'):
        return subprocess.run([sys.executable, str(MEDIA), *args], env={**self.env,'TEST_PLAYING':playing},
                              capture_output=True, text=True, timeout=5)

    def caffeinate(self, action):
        return subprocess.run(['bash', str(CAFFEINATE), action], env=self.env,
                              capture_output=True, text=True, timeout=3)

    def test_no_media_allows_both_idle_timeouts(self):
        self.assertEqual(self.media().returncode, 0)

    def test_playing_media_blocks_both_idle_timeouts(self):
        self.assertEqual(self.media(playing='1').returncode, 1)

    def test_caffeinate_inhibits_both_with_legacy_flag_path(self):
        self.assertEqual(self.caffeinate('on').returncode, 0)
        self.assertEqual(self.media().returncode, 1)
        self.assertIn('CAFFEINATE ACTIVE', self.media('status').stdout)
        self.assertIn('automatic lock and standby inhibited', self.caffeinate('status').stdout)
        self.assertEqual(self.caffeinate('off').returncode, 0)
        self.assertEqual(self.media().returncode, 0)


if __name__ == '__main__':
    unittest.main()
