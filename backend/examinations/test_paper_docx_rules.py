"""Word papers read without AI (docs/WORD_PAPER_WITHOUT_AI_PLAN.md). Storage is mocked and the AI must never be called."""
import io
import json
from unittest.mock import patch

import pytest
from docx import Document

from examinations import paper_docx_rules as rules
from examinations.paper_document import check_document, normalize_document
from examinations.test_paper_docx import _docx
from examinations.test_paper_scan_blocks import stored  # noqa: F401


@pytest.fixture(autouse=True)
def no_ai():
    with patch('examinations.paper_scan_blocks.requests.post', side_effect=AssertionError('the AI was called')):
        yield


def _paper(*lines):
    """A Word file of these lines; a list of lists is a table."""
    document = Document()
    for line in lines:
        if isinstance(line, str):
            document.add_paragraph(line)
            continue
        table = document.add_table(rows=len(line), cols=len(line[0]))
        for r, row in enumerate(line):
            for c, text in enumerate(row):
                table.cell(r, c).text = text
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _read(*lines):
    return rules.scan_docx_rules(_paper(*lines), {'school_id': 1})


def _all(result):
    return json.dumps(result['blocks'], ensure_ascii=False)


def test_numbers_marks_and_pictures(stored):  # noqa: F811
    result = rules.scan_docx_rules(_docx(), {'school_id': 1})
    assert [b['label'] for b in result['blocks']] == ['1', '2', '2']
    assert [b['marks'] for b in result['blocks']] == [5, 10, 4]
    assert result['provider'] == 'rules' and result['source'] == 'docx'
    assert check_document(normalize_document({'direction': result['direction'], 'header': result['header'],
                                              'blocks': result['blocks']})) == []


def test_the_usual_kinds():
    result = _read('Q1. Choose the correct answer. (2)', 'a. The sky is', 'A. blue   B. red', 'b. Grass is', 'A. blue   B. green',
                   'Q2. Fill in the blanks. (2)', 'a. The sun rises in the _________.', 'b. It sets in the ________.',
                   'Q3. Make sentences. (2)', [['Words', 'Sentences'], ['Park', ''], ['Hockey', '']])
    text = _all(result)
    assert [b['marks'] for b in result['blocks']] == [2, 2, 2]
    for kind in ('options', 'blanks', 'table'):
        assert f'"kind": "{kind}"' in text, kind
    assert not any(b.get('flag') for b in result['blocks'])


def test_nothing_on_the_paper_is_lost():
    result = _read('Q1. Do this odd thing. (5)', 'Alpha beta', [['one', 'two', 'three'], ['four', '', '']], 'gamma ~ delta',
                   'Q2. Answer. (5)', '1. Why epsilon?', '2. Why zeta?')
    for word in ('Alpha', 'beta', 'one', 'two', 'three', 'four', 'gamma', 'delta', 'epsilon', 'zeta'):
        assert word in _all(result), word


def test_urdu_paper_reads_right_to_left_and_oral_is_its_own_question():
    result = _read('سوال 1: خالی جگہ پُر کریں۔ (5)', '(الف) پرچم ________ ہوتا ہے۔', '(ب) بادشاہ نے ________ لیا۔', 'ناظرہ: زبانی (5)')
    assert result['direction'] == 'rtl'
    assert [b['marks'] for b in result['blocks']] == [5, 5]
    assert 'ناظرہ' in result['blocks'][1]['title']
    assert 'الف' not in _all(result) and 'lost' not in _all(result)


def test_urdu_choices_lettered_alif():
    result = _read('سوال 1: درست جواب کا انتخاب کریں۔ (2)', '(الف) پرچم کا رنگ ہے۔', 'الف۔ سبز   ب۔ سفید   ج۔ نیلا',
                   '(ب) آسمان کا رنگ ہے۔', 'الف۔ سبز   ب۔ سفید   ج۔ نیلا')
    assert _all(result).count('"options": [{') == 2 and 'الف' not in _all(result)


def test_missing_marks_are_flagged():
    result = _read('Q1. Answer.', '1. Why?', '2. How?')
    assert result['blocks'][0]['flag']



# ---------------------------------------------------------------- one school format (docs/PAPER_UPLOAD_NEXT_PLAN.md, step 1)

def _scan(document):
    buffer = io.BytesIO()
    document.save(buffer)
    return rules.scan_docx_rules(buffer.getvalue(), {'school_id': 1})


def _parts(result, index=0):
    return result['blocks'][index]['data']['parts']


def _kinds(part):
    return [p['kind'] for p in part['template']]


def _png(width, height, bands=()):
    """A white picture with a black block from each (top, end)."""
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (width, height), 'white')
    for top, end in bands:
        ImageDraw.Draw(image).rectangle([width // 4, top, width * 3 // 4, end], fill='black')
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    buffer.seek(0)
    return buffer


def _drawn_box(paragraph, attributes):
    from lxml import etree
    from docx.oxml.ns import qn
    pict = etree.SubElement(paragraph.add_run()._r, qn('w:pict'))
    etree.SubElement(pict, '{urn:schemas-microsoft-com:vml}rect', attributes)


def test_underlined_words_are_kept_and_print_underlined_in_word():
    from examinations.paper_blocks.docx_renderer import render_docx
    from examinations.paper_blocks.pictures import PictureStore
    document = Document()
    document.add_paragraph('Q1. Write plurals of the underlined words. (2)')
    for before, word in (('a. She ate the ', 'biscuit'), ('b. He bought a ', 'shirt')):
        p = document.add_paragraph(before)
        p.add_run(word).underline = True
        p.add_run('. ________')
    result = _scan(document)
    assert '<u>biscuit</u>' in _all(result) and '<u>shirt</u>' in _all(result)
    doc = normalize_document({'direction': 'ltr', 'header': {}, 'blocks': result['blocks']})
    printed = Document(io.BytesIO(render_docx(doc, PictureStore(fetch=lambda url: None))))
    runs = [r for p in printed.element.body.iter() if p.tag.endswith('}r') for r in [p]]
    underlined = ''.join(t.text or '' for r in runs if r.find('{*}rPr/{*}u') is not None for t in r.findall('{*}t'))
    assert 'biscuit' in underlined and 'shirt' in underlined and 'She ate' not in underlined


@pytest.mark.parametrize('gap, lines', [('_' * 300, 4), ('ـ' * 471, 3)], ids=['underscores', 'kashida'])
def test_a_gap_over_several_lines_gives_that_many_lines(gap, lines):
    result = _read('Q1. Answer. (4)', 'a. Define pollution?', gap, 'b. Define light?', gap)
    part = _parts(result)[0]
    assert _kinds(part) == ['text', 'writing']
    # python-docx's own page is narrow: about 78 underscores a line.
    assert part['template'][1]['lines'] == lines


def test_empty_drawn_boxes_are_boxes_to_answer_in():
    document = Document()
    document.add_paragraph('Q1. Say what kind of change this is. (2)')
    for text in ('1. Rotten egg', '2. Cut grass'):
        _drawn_box(document.add_paragraph(text), {'style': 'position:absolute;width:400pt;height:100pt'})
    part = _parts(_scan(document))[0]
    assert _kinds(part) == ['text', 'frame'] and part['template'][1]['style'] == 'solid'


def test_a_white_box_over_a_picture_is_flagged(stored):  # noqa: F811
    document = Document()
    document.add_paragraph('Q1. Colour the short one. (2)')
    p = document.add_paragraph()
    _drawn_box(p, {'style': 'position:absolute;width:90pt;height:30pt', 'stroked': 'f'})
    p.add_run().add_picture(_png(60, 60))
    assert rules.FLAG_COVER in _scan(document)['blocks'][0]['flag']


@pytest.mark.parametrize('title, text, kind, size', [
    ('Solve the following.', '12.5 + 3.1', 'frame', rules._units(25)),
    ('Attempt any two.', 'Ali had 54 sweets and gave 12 of them away. How many are left?', 'frame', rules._units(45)),
    ('Answer the questions.', 'What is the capital of Pakistan?', 'writing', 2),
])
def test_standard_space_where_the_file_gives_none(title, text, kind, size):
    part = _parts(_read(f'Q1. {title} (4)', f'a. {text}', f'b. {text}'))[0]
    space = part['template'][-1]
    assert space['kind'] == kind and space.get('height', space.get('lines')) == size


def test_essay_gets_lines_and_choosing_gets_none():
    result = _read('Q1. Write an essay on My School. (5)', 'Q2. Circle the noun. (2)', 'a. The boy runs.', 'b. The cat eats.')
    assert _parts(result)[0]['lines'] == rules.ESSAY_LINES
    assert _kinds(_parts(result, 1)[0]) == ['text']


def test_word_list_beside_one_tall_picture_becomes_a_match(stored):  # noqa: F811
    document = Document()
    document.add_paragraph('Q1. Match the picture. (3)')
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = 'Pin'
    for word in ('Dad', 'Sad'):
        table.cell(0, 0).add_paragraph(word)
    # Uneven on purpose: the cuts must fall in the blank, not at thirds.
    table.cell(0, 1).paragraphs[0].add_run().add_picture(_png(100, 300, [(5, 70), (90, 190), (215, 295)]))
    result = _scan(document)
    part = _parts(result)[0]
    assert part['kind'] == 'columns' and [len(c) for c in part['columns']] == [3, 3]
    assert result['blocks'][0]['flag']
    bands = rules._bands(_png(100, 300, [(5, 70), (90, 190), (215, 295)]).getvalue(), 3)
    assert 233 < bands[0][1] < 300 and 633 < bands[1][1] < 717


def test_table_pictures_are_usable_and_only_a_lone_picture_fills_the_page(stored):  # noqa: F811
    from docx.shared import Mm
    document = Document()
    document.add_paragraph('Q1. Name the animals. (2)')
    table = document.add_table(rows=2, cols=3)
    table.cell(0, 0).paragraphs[0].add_run().add_picture(_png(60, 60))
    document.add_paragraph('Q2. Colour the picture. (2)')
    document.add_paragraph().add_run().add_picture(_png(300, 200), width=Mm(140))
    document.add_paragraph('Q3. Read and answer. (2)')
    document.add_paragraph('a. Who is it?')
    document.add_paragraph('b. Where is it?')
    document.add_paragraph().add_run().add_picture(_png(300, 200), width=Mm(140))
    result = _scan(document)
    assert _parts(result)[0]['cells'][0][0]['parts'][0]['size'] == 'm'
    assert _parts(result, 1)[0]['size'] == 'full'
    assert _parts(result, 2)[-1]['size'] == 'xl'
