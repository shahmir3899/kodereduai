"""Paper Builder gaps, Gap 1 (docs/PAPER_BUILDER_GAPS_PLAN.md): equations in the Word download are Word's own maths,
not their LaTeX source."""
import io
import zipfile
from pathlib import Path

import pytest

from examinations.html_sanitize import MATH_MARK_CLOSE, MATH_MARK_OPEN, sanitize_for_docx, sanitize_for_docx_math
from examinations.paper_blocks import layouts
from examinations.paper_blocks.answer_key import render_key_docx
from examinations.paper_blocks.docx_math import latex_to_omml, latex_to_text, plain
from examinations.paper_blocks.docx_renderer import render_docx
from examinations.paper_blocks.pictures import PictureStore

M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'


def equation(latex):
    """An equation as the editors save it (TipTap's inline maths node)."""
    return f'<span data-type="inlineMath" data-latex="{latex}"></span>'


@pytest.fixture(scope='module')
def store():
    return PictureStore([Path(layouts.__file__).parent / 'samples' / 'pictures'])


def body_xml(docx_bytes):
    return zipfile.ZipFile(io.BytesIO(docx_bytes)).read('word/document.xml').decode('utf-8')


class TestConverter:
    def test_fraction(self):
        omath = latex_to_omml(r'\frac{3}{4}')
        fraction = omath.find(f'{M}f')
        assert fraction.find(f'{M}num').xpath('string()') == '3' and fraction.find(f'{M}den').xpath('string()') == '4'

    def test_mixed_number_keeps_the_whole_part_before_the_fraction(self):
        omath = latex_to_omml(r'2\frac{1}{3}')
        assert [child.tag.replace(M, '') for child in omath] == ['r', 'f']

    @pytest.mark.parametrize('latex,tag', [('x^{2}', 'sSup'), ('a_{1}', 'sSub'), (r'\sqrt{49}', 'rad'), (r'\sqrt[3]{8}', 'rad')])
    def test_powers_subscripts_and_roots(self, latex, tag):
        assert latex_to_omml(latex).find(f'{M}{tag}') is not None

    def test_signs_are_kept(self):
        assert latex_to_omml(r'5 \times 3 \div 4').xpath('string()') == '5×3÷4'

    def test_something_unsupported_gives_none_and_readable_text(self):
        assert latex_to_omml(r'\overline{AB}') is None
        assert latex_to_text(r'\overline{AB}') == 'AB'

    @pytest.mark.parametrize('latex,text', [(r'\frac{3}{4}', '3/4'), (r'2\frac{1}{3}', '2 1/3'), ('x^2', 'x²'),
                                            (r'\sqrt{49}', '√49'), (r'5 \times 3 \div 4', '5 × 3 ÷ 4')])
    def test_text_fallback(self, latex, text):
        assert latex_to_text(latex) == text


class TestSanitizer:
    def test_equations_are_marked_for_word_only(self):
        html = f'<p>Add {equation(r"\frac{1}{2}")} now</p>'
        assert sanitize_for_docx_math(html) == f'Add {MATH_MARK_OPEN}\\frac{{1}}{{2}}{MATH_MARK_CLOSE} now'
        assert MATH_MARK_OPEN not in sanitize_for_docx(html)
        assert plain(sanitize_for_docx_math(html)) == 'Add 1/2 now'


def maths_paper(direction='ltr'):
    blocks = [
        {'id': 'f', 'type': 'fill_blank', 'title': 'Fill in the blanks.', 'marks': 2, 'data': {'items': [
            {'text': f'<p>{equation(r"\frac{1}{2}")} + {equation(r"\frac{1}{4}")} = ___</p>', 'answers': ['3/4']}]}},
        {'id': 'm', 'type': 'mcq', 'title': 'Choose.', 'marks': 1, 'data': {'items': [
            {'text': '<p>Which is a unit fraction?</p>',
             'options': [{'text': equation(r'\frac{1}{5}')}, {'text': equation(r'\frac{2}{5}')}], 'answer': 'A'}]}},
        {'id': 's', 'type': 'short_answer', 'title': 'Solve.', 'marks': 2, 'data': {'items': [
            {'text': f'<p>{equation(r"2\frac{1}{3}")} - {equation(r"\frac{2}{3}")}</p>',
             'answer': f'<p>{equation(r"1\frac{2}{3}")}</p>'}]}},
    ]
    return {'direction': direction, 'header': {'school_name': 'Focus', 'subject': 'Maths'}, 'blocks': blocks}


@pytest.mark.parametrize('direction', ['ltr', 'rtl'])
def test_a_maths_paper_in_word_has_real_fractions_and_no_latex(direction, store):
    xml = body_xml(render_docx(maths_paper(direction), store))
    assert xml.count('<m:f>') == 6 and xml.count('<m:oMath>') == 6
    assert '\\frac' not in xml and MATH_MARK_OPEN not in xml


def test_the_answer_key_in_word_has_real_fractions():
    xml = body_xml(render_key_docx(maths_paper()))
    assert '<m:f>' in xml and '\\frac' not in xml and MATH_MARK_OPEN not in xml
