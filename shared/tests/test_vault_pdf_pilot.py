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

    def test_concept_evidence_resolves_to_exact_source_lines(self):
        lines = ['first exact source line', 'second exact source line']
        self.assertEqual(pilot.grounded_concepts([['a',2],['b',1]], lines),
                         [['a',lines[1]],['b',lines[0]]])
        for bad in (0, 3, True, '2'):
            with self.assertRaises(ValueError):
                pilot.grounded_concepts([['a',bad],['b',1]], lines)

    def test_normalizes_explicit_math_without_touching_code_or_prices(self):
        source = (r'Fine: \(\frac{1}{2}\), price $9.95 and literal \$x.' '\n'
                  r'Code: `\(x\)`.' '\n~~~js\n' r'let x = "\(y\)";' '\n~~~\n\n'
                  r'\[\begin{aligned}x&=2\\y&=3\end{aligned}\]' '\n')
        result, report = pilot.math_markdown(source)
        self.assertIn(r'Fine: $\frac{1}{2}$, price $9.95 and literal \$x.', result)
        self.assertIn(r'Code: `\(x\)`.', result)
        self.assertIn(r'let x = "\(y\)";', result)
        self.assertIn('$$\n' + r'\begin{aligned}x&=2\\y&=3\end{aligned}' + '\n$$', result)
        self.assertEqual(report['expressions'], 2)
        self.assertEqual(report['issues'], [])
        self.assertEqual(pilot.math_markdown(result)[0], result)

    def test_does_not_guess_at_broken_tex(self):
        text = r'$\frac{1}{2$' + '\n' + r'$\begin{cases}x\end{matrix}$' + '\n' + r'$x+2'
        result, report = pilot.math_markdown(text)
        self.assertEqual(result, text)
        self.assertEqual([x['code'] for x in report['issues']],
                         ['unbalanced-braces','mismatched-environment','unclosed-inline-math'])

    def test_currency_prices_do_not_become_math(self):
        text = 'Prices $9.95 and $12; arithmetic $2$.'
        result, report = pilot.math_markdown(text)
        self.assertEqual(result, text)
        self.assertEqual(report['expressions'], 1)
        self.assertEqual(report['issues'], [])

    def test_math_review_is_bound_to_exact_lecture_and_checks_syntax(self):
        with tempfile.TemporaryDirectory() as tmp:
            lecture = Path(tmp) / 'lecture.md'
            lecture.write_text('Read $x+1$.\n')
            _, report = pilot.math_markdown(lecture.read_text())
            meta = {'lecture_sha256': pilot.digest(lecture), 'math': report}
            with self.assertRaisesRegex(ValueError, 'OCR review'):
                pilot.reviewed_reference(lecture, meta, None)
            self.assertEqual(pilot.reviewed_reference(lecture, meta, meta['lecture_sha256']), lecture.read_text())
            edited = lecture.with_name('reviewed.md')
            edited.write_text(r'The source reads \(x-1\).' '\n')
            with self.assertRaisesRegex(ValueError, 'OCR review'):
                pilot.reviewed_reference(lecture, meta, meta['lecture_sha256'], edited)
            self.assertEqual(pilot.reviewed_reference(lecture, meta, pilot.digest(edited), edited),
                             'The source reads $x-1$.\n')
            lecture.write_text('$x+1\n')
            _, report = pilot.math_markdown(lecture.read_text())
            meta = {'lecture_sha256': pilot.digest(lecture), 'math': report}
            with self.assertRaisesRegex(ValueError, 'syntax'):
                pilot.reviewed_reference(lecture, meta, meta['lecture_sha256'])
