import importlib.util


from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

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

    def test_local_archive_checks_pages_and_copies_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            pdf=root/'source.pdf'
            pdf.write_bytes(b'fixture')
            archive=root/'native.zip'
            with zipfile.ZipFile(archive,'w') as f:
                f.writestr('markdown.md','See this image.\n![](images/a.jpg)\n')
                f.writestr('middle_json.json','{"pages":[{"page_idx":0}]}')
                f.writestr('structured_content.json','[]')
                f.writestr('images/a.jpg',b'fixture-image')
            with patch.object(pilot.subprocess,'check_output',return_value='Pages: 1\n'):
                pilot.export_archive(archive,pdf,root/'review')
            self.assertEqual((root/'review/images/a.jpg').read_bytes(),b'fixture-image')
            with zipfile.ZipFile(archive,'a') as f:
                f.writestr('../outside','unsafe')
            with self.assertRaises(ValueError):
                pilot.export_archive(archive,pdf,root/'bad-review')
            self.assertFalse((root/'outside').exists())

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

    def test_atomization_retries_invalid_count_or_unsafe_title_once(self):
        lines = ['First source line', 'Second source line']
        valid = [['Arithmetic Unit', 1], ['Logic Unit', 2]]
        for invalid in ([['Topic', 1]] * 5, [['Adder/Subtractor', 1], valid[1]]):
            with self.subTest(invalid=invalid):
                with patch.object(pilot,'chat',side_effect=[invalid,valid]) as chat:
                    self.assertEqual(pilot.select_concepts(None,'',lines,None),
                                     [['Arithmetic Unit',lines[0]],['Logic Unit',lines[1]]])
                    self.assertEqual(chat.call_count,2)
                    self.assertNotEqual(chat.call_args_list[0],chat.call_args_list[1])
                with patch.object(pilot,'chat',return_value=invalid) as chat:
                    with self.assertRaises(ValueError):
                        pilot.select_concepts(None,'',lines,None)
                    self.assertEqual(chat.call_count,2)

    def test_link_response_wrappers_and_invalid_shape_retry(self):
        for key in ('matches','See Also'):
            with patch.object(pilot,'chat',return_value={key:[[0,.95],[1,.7]]}) as chat:
                self.assertEqual(pilot.choose_links(None,'','Topic','Text',['Good','Weak'],None),['Good'])
                self.assertEqual(chat.call_count,1)
        with patch.object(pilot,'chat',side_effect=[{'unknown':[[0,1]]},[[0,.9]]]):
            self.assertEqual(pilot.choose_links(None,'','Topic','Text',['Good'],None),['Good'])
        with patch.object(pilot,'chat',return_value={'links':'Good'}) as chat:
            self.assertEqual(pilot.choose_links(None,'','Topic','Text',['Good'],None),[])
            self.assertEqual(chat.call_count,2)

    def test_note_layout_matches_title_and_multiline_cards(self):
        cards = [['Question 1?', 'Answer 1.'], ['Question 2?', 'Answer 2.'], ['Question 3?', 'Answer 3.']]
        note = pilot.render_note('Function Limits','This is body text.','abcdef012345','2026-12-15T10:00',
                                 'MTH207','Inbox/PDF/test.pdf',['Calculus/Continuity'],cards)
        self.assertEqual(pilot.title_filename('Function Limits'), 'Function Limits.md')
        self.assertIn('id: abcdef012345\n',note)
        self.assertIn('\n---\n# Function Limits\n\nThis is body text.\n',note)
        self.assertIn('## Flashcards\n\nQuestion 1?\n??\nAnswer 1.\n\nQuestion 2?\n??\nAnswer 2.'
                      '\n\nQuestion 3?\n??\nAnswer 3.\n',note)
        self.assertIn('## See Also\n- [[Calculus/Continuity]]\n',note)
        for title in ('../../escape','Bad: Title','LPT1','A#B','C??','Ends.'):
            with self.subTest(title=title), self.assertRaises(ValueError):
                pilot.title_filename(title)

    def test_lecture_sections_cover_long_utf8_input_with_real_line_numbers(self):
        text = '# Start\n' + 'αβ words '*1200 + '\n\n# End\nThe last topic.\n'
        sections = pilot.lecture_sections(text, budget=1000)
        self.assertGreater(len(sections), 5)
        self.assertTrue(all(len(s.encode())<=1000 for _,s in sections))
        self.assertIn('1: # Start',sections[0][1])
        self.assertIn('5: The last topic.',sections[-1][1])
        self.assertEqual(sum(s.count('αβ') for _,s in sections),1200)

    def test_discovered_topics_are_not_limited_to_four_and_require_evidence(self):
        replies = [[f'Learn Topic {i}',[i]] for i in range(1,7)]
        self.assertEqual(len(pilot.lecture_topics(replies,set(range(1,7)))),6)
        with self.assertRaises(ValueError):
            pilot.lecture_topics([['Unsupported Topic',[99]]],{1,2})

    def test_staged_cards_require_exact_quotes(self):
        body = 'Alpha comes first. Beta comes second. Gamma comes third.'
        pairs = [['What comes first?', 'Alpha'], ['What comes second?', 'Beta'], ['What comes third?', 'Gamma']]
        self.assertEqual(pilot.staged_cards(pairs,body),pairs)
        with self.assertRaises(ValueError):
            pilot.staged_cards([['What comes first?','alpha'],*pairs[1:]],body)

    def test_staged_pass_retries_failed_job_but_not_unresolved_or_cancelled_jobs(self):
        with patch.object(pilot,'chat',side_effect=[pilot.ModelJobFailed('failed'),[]]) as chat:
            self.assertEqual(pilot.staged_pass(None,None,'TOPICS','Topics',lambda v:v,'[]'),[])
            self.assertEqual(chat.call_count,2)
            self.assertNotEqual(chat.call_args_list[0],chat.call_args_list[1])
        for exc in (TimeoutError('still pending'),ValueError('cancelled')):
            with patch.object(pilot,'chat',side_effect=exc) as chat:
                with self.assertRaises(type(exc)):
                    pilot.staged_pass(None,None,'TOPICS','Topics',lambda v:v,'[]')
                self.assertEqual(chat.call_count,1)

    def test_provisional_prose_keeps_line_numbers_and_omits_equations(self):
        text='Intro.\n$$\nx+1=2\n$$\nThe value $x=1$ is a solution.\nBroken $abc\nThe final line.\n'
        output=pilot.provisional_prose(text).splitlines()
        self.assertEqual(len(output),7)
        self.assertNotIn('x+1', ''.join(output))
        self.assertNotIn('x=1', ''.join(output))
        self.assertIn('is a solution.',output[4])
        self.assertEqual(output[5],'')
        self.assertEqual(output[6],'The final line.')

    def test_staged_generation_orders_passes_and_uses_closed_link_array(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); inp=root/'input'; inp.mkdir(); state=root/'state'
            lecture='# Logic\nAn ALU selects arithmetic or Boolean operations.\nA control signal selects a function.\n'
            for n,content in [('source.pdf','pdf'),('lecture.md',lecture),('lecture-raw.md',lecture)]:
                (inp/n).write_text(content)
            (inp/'extraction.json').write_text(pilot.json.dumps({'images':{},'math':{'ocr_review_required':False},
                'source_sha256':pilot.digest(inp/'source.pdf'),'lecture_sha256':pilot.digest(inp/'lecture.md'),
                'raw_lecture_sha256':pilot.digest(inp/'lecture-raw.md')}))
            catalog=root/'catalog.json'; catalog.write_text(pilot.json.dumps({'revision':'test',
                'paths':['Logic/Control Signal.md','Logic/Arithmetic Units.md']}))
            body='An ALU selects arithmetic operations. It can also perform Boolean operations. The control signal selects the function.'
            cards=[['What does an ALU select?','arithmetic operations'],['What other operations can it perform?','Boolean operations'],['What selects the function?','The control signal']]
            responses=[[['Arithmetic Logic Unit',[2]]],{'body':body},[[0,.95],[999,1]],cards]
            with patch.object(pilot,'chat',side_effect=responses) as chat, patch.object(pilot.subprocess,'check_output',return_value='abcdef012345'):
                pilot.generate_staged(inp,root/'out','Logic/lab.pdf','uncategorized',catalog,root/'id.js',None,state)
            prompts=[call.args[1] for call in chat.call_args_list]
            self.assertEqual([p.split('PASS ')[1].split(':')[0] for p in prompts],['TOPICS','BODY','LINKS','CARDS'])
            self.assertIn('A control signal selects a function',prompts[1])
            self.assertIn('Logic/Control Signal.md',prompts[2])
            self.assertNotIn('Logic/Control Signal.md',prompts[3])
            note=(root/'out'/'Arithmetic Logic Unit.md').read_text()
            self.assertIn('- [[Logic/',note)
            self.assertEqual(note.count('\n??\n'),3)

    def test_link_candidates_include_siblings_without_self_or_ambiguous_names(self):
        paths = ['Calculus/Continuity.md','Math/Function Limits.md','Course/Review.md','Definitions/Home.md']
        result = pilot.link_candidates(paths, 'Function Limits', 'The limiting value of a function and its continuity.',
                                       ['Function Limits','Continuity','Composite Limits'])
        self.assertIn('Composite Limits', result)
        self.assertIn('Calculus/Continuity', result)
        self.assertNotIn('Continuity', result)
        self.assertNotIn('Math/Function Limits', result)
        self.assertTrue(all('Home' not in link for link in result))

    def test_previous_draft_id_is_retained_only_for_same_pdf(self):
        with tempfile.TemporaryDirectory() as root:
            b = Path(root)
            note = pilot.render_note('Function Limits','Body','abcdef012345','2026-12-15T10:00',
                                     'MTH207','Inbox/PDF/test.pdf',[],[])
            (b/'old-id.md').write_text(note)
            self.assertEqual(pilot.previous_note_ids(b,'Inbox/PDF/test.pdf'),
                             {'Function Limits':('abcdef012345','2026-12-15T10:00')})
            self.assertEqual(pilot.previous_note_ids(b,'Inbox/PDF/other.pdf'),{})

    def test_only_distinct_verified_model_link_choices_are_emitted(self):
        candidates = ['Related Note','Calculus/Continuity','Unrelated Note']
        with patch.object(pilot,'chat',return_value=[[1,.98],[0,.9],[1,.91],[2,.75],[3,1],['0',1]]):
            self.assertEqual(pilot.choose_links(None,'','Limits','Note text',candidates,None),
                             ['Calculus/Continuity','Related Note'])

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
