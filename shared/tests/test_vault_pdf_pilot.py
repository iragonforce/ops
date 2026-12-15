import importlib.util

from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('pilot', Path(__file__).parents[1] / 'scripts/vault-pdf-pilot.py')
assert spec is not None and spec.loader is not None
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


class VaultPdfPilot(unittest.TestCase):
    def test_require_portable_relative_paths(self):
        for path in ('../escape', 'x/../escape', '/tmp/no', 'x\\z', '.git/config'):
            with self.assertRaises(ValueError):
                pilot.relative(path)
        self.assertEqual(str(pilot.relative('images/test.png')), 'images/test.png')

    def test_missing_asset_blocks_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                pilot.assets(root, '![broken](images/missing.png)')
            (root / 'images').mkdir()
            (root / 'images/a.png').write_bytes(b'fixture')
            self.assertEqual(pilot.assets(root, '![](images/a.png)'), [Path('images/a.png')])

    def test_exclusions_apply_to_both_pdfs_and_notes(self):
        for path, kind in (('_courses/example.pdf','.pdf'),('bash/commands/help.md','.md'),
                           ('Notes/Home.md','.md'),('Notes/graph.excalidraw.md','.md')):
            self.assertFalse(pilot.eligible(path, kind=kind))
        self.assertTrue(pilot.eligible('Inbox/PDF/example.pdf', kind='.pdf'))

    def test_requires_three_grounded_cards(self):
        body = 'A linear map preserves vector addition.'
        cards = [['What does it preserve?', 'vector addition'], ['Which operation is preserved?', 'addition'],
                 ['Which type of map is described?', 'linear map']]
        self.assertEqual(pilot.checked_cards(cards, body), cards)
        for invalid in (cards[:2], cards[:2] + [cards[0]], cards[:2] + [['Why?', 'multiplication']]):
            with self.assertRaises(ValueError):
                pilot.checked_cards(invalid, body)

    def test_retry_json_is_not_coerced(self):
        self.assertEqual(pilot.json_reply('```json\n[1,2]\n```'), [1, 2])
        with self.assertRaises(ValueError):
            pilot.json_reply('[1,')
