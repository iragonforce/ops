"""Check repository ownership, not deployment state. Never resolve a host target."""

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
ASSETS = json.loads((ROOT / 'inventory/deployments.json').read_text())['assets']


class DeploymentOwnership(unittest.TestCase):
    def test_sources_are_files_inside_checkout(self):
        for source in sorted({row['source'] for row in ASSETS}):
            with self.subTest(source=source):
                path = (ROOT / source).resolve()
                self.assertTrue(path.is_relative_to(ROOT) and path.is_file(), source)

    def test_one_owner_per_absolute_host_target(self):
        seen = set()
        for row in ASSETS:
            target = Path(row['target'])
            self.assertTrue(target.is_absolute() and '..' not in target.parts)
            key = row['host'], target
            self.assertNotIn(key, seen)
            seen.add(key)

    def test_compatibility_aliases_keep_one_canonical_source(self):
        dns = [r['source'] for r in ASSETS if r['host'] == 'nexus' and
               r['target'] == '/opt/data/network-alias-dns/compose.yaml']
        self.assertEqual(dns, ['hosts/nexus/files/srv/containers/compose/network-alias-dns/compose.yaml'])
        mouse = [r for r in ASSETS if r['target'].endswith('/tmux/mouse-interaction.conf')]
        self.assertEqual({r['host'] for r in mouse}, {'nexus', 'qubit', 'tensor'})
        self.assertEqual({r['source'] for r in mouse}, {'shared/unified/tmux/mouse-interaction.conf'})
