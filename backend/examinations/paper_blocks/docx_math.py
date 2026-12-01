"""Equations in the Word download as Word's own maths (OMML), so a fraction is a real stacked fraction a teacher can
still edit in Word (docs/PAPER_BUILDER_GAPS_PLAN.md, Gap 1). Before, the Word file printed the LaTeX source
(``\\frac{3}{4}``), while print and PDF drew it with KaTeX; Class 3-5 Maths papers are full of fractions.

LaTeX -> MathML by ``latex2mathml``, then our own walk from MathML to OMML for what school papers use: numbers,
letters, signs, fractions, powers, subscripts and roots. Anything else falls back to readable text ("3/4", "x²"),
never to the LaTeX source.
"""
import re
from typing import Optional

from lxml import etree

from ..html_sanitize import MATH_MARK_CLOSE, MATH_MARK_OPEN

M_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
MML_NS = 'http://www.w3.org/1998/Math/MathML'
_PIECE = re.compile(f'{MATH_MARK_OPEN}(.*?){MATH_MARK_CLOSE}', re.S)


class _Unsupported(Exception):
    pass


def _m(tag: str, parent=None):
    element = etree.Element(f'{{{M_NS}}}{tag}') if parent is None else etree.SubElement(parent, f'{{{M_NS}}}{tag}')
    return element


def _local(element) -> str:
    return etree.QName(element).localname


def _text_run(parent, text: str, plain: bool = False) -> None:
    run = _m('r', parent)
    if plain:
        # Word text (upright, not maths italic) for words typed inside an equation.
        _m('nor', _m('rPr', run))
    t = _m('t', run)
    t.text = text
    if text != text.strip():
        t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')


def _children(source, target) -> None:
    for child in source:
        _node(child, target)


def _slot(source, parent, tag: str) -> None:
    """``<m:num>``, ``<m:e>``... holding one MathML node."""
    _node(source, _m(tag, parent))


def _node(source, target) -> None:
    name = _local(source)
    kids = list(source)
    if name in ('math', 'mrow', 'mstyle', 'semantics', 'mpadded', 'mphantom'):
        _children(source, target)
    elif name in ('mi', 'mn', 'mo'):
        if source.text:
            _text_run(target, source.text)
    elif name == 'mtext':
        if source.text:
            _text_run(target, source.text, plain=True)
    elif name == 'mspace':
        _text_run(target, ' ')
    elif name == 'mfrac' and len(kids) == 2:
        fraction = _m('f', target)
        _slot(kids[0], fraction, 'num')
        _slot(kids[1], fraction, 'den')
    elif name in ('msup', 'msub') and len(kids) == 2:
        tag = 'sSup' if name == 'msup' else 'sSub'
        script = _m(tag, target)
        _slot(kids[0], script, 'e')
        _slot(kids[1], script, 'sup' if name == 'msup' else 'sub')
    elif name == 'msubsup' and len(kids) == 3:
        script = _m('sSubSup', target)
        _slot(kids[0], script, 'e')
        _slot(kids[1], script, 'sub')
        _slot(kids[2], script, 'sup')
    elif name == 'msqrt':
        root = _m('rad', target)
        _m('degHide', _m('radPr', root)).set(f'{{{M_NS}}}val', '1')
        _m('deg', root)
        _children(source, _m('e', root))
    elif name == 'mroot' and len(kids) == 2:
        root = _m('rad', target)
        _slot(kids[1], root, 'deg')
        _slot(kids[0], root, 'e')
    elif name == 'annotation':
        return
    else:
        raise _Unsupported(name)


def latex_to_omml(latex: str) -> Optional[etree._Element]:
    """An ``<m:oMath>`` for ``latex``, or None when it uses something this walk does not draw."""
    latex = (latex or '').strip()
    if not latex:
        return None
    try:
        from latex2mathml.converter import convert
        mathml = etree.fromstring(convert(latex).encode('utf-8'))
        omath = _m('oMath')
        _node(mathml, omath)
    except Exception:  # an odd command or bad LaTeX: the caller writes readable text instead
        return None
    return omath if len(omath) else None


_SUPER = str.maketrans('0123456789+-=()n', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ')
_SUB = str.maketrans('0123456789+-=()', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎')
_SIGNS = {'times': '×', 'div': '÷', 'cdot': '·', 'pm': '±', 'le': '≤', 'leq': '≤', 'ge': '≥', 'geq': '≥',
          'ne': '≠', 'neq': '≠', 'approx': '≈', 'pi': 'π', 'degree': '°', 'circ': '°', 'infty': '∞',
          'angle': '∠', 'triangle': '△', 'therefore': '∴', 'percent': '%', '%': '%', 'alpha': 'α', 'beta': 'β',
          'theta': 'θ', 'Delta': 'Δ', 'rightarrow': '→', 'to': '→', 'quad': ' ', 'qquad': ' '}
_GROUP = r'\{([^{}]*)\}'


def latex_to_text(latex: str) -> str:
    """Readable text for an equation Word cannot be given as maths: ``\\frac{3}{4}`` -> ``3/4``, ``x^2`` -> ``x²``."""
    text = latex or ''
    for _round in range(5):  # nested fractions and roots, innermost first
        # The space keeps a mixed number apart: 2\frac{1}{3} -> "2 1/3", not "21/3".
        text = re.sub(r'\\[dt]?frac' + _GROUP + _GROUP, lambda m: f' {m[1]}/{m[2]}', text)
        text = re.sub(r'\\sqrt\[([^\]]*)\]' + _GROUP, lambda m: f'{m[1].translate(_SUPER)}√{m[2]}', text)
        text = re.sub(r'\\sqrt' + _GROUP, lambda m: f'√{m[1]}', text)
    text = re.sub(r'\\(begin|end)' + _GROUP, ' ', text)
    text = re.sub(r'\^' + _GROUP, lambda m: m[1].translate(_SUPER) if m[1].translate(_SUPER) != m[1] else f'^({m[1]})', text)
    text = re.sub(r'\^(\w)', lambda m: m[1].translate(_SUPER), text)
    text = re.sub(r'_' + _GROUP, lambda m: m[1].translate(_SUB), text)
    text = re.sub(r'_(\w)', lambda m: m[1].translate(_SUB), text)
    text = re.sub(r'\\text' + _GROUP, r'\1', text)
    # A command we have no sign for (\overline, \left...) is dropped; what it wraps still prints.
    text = re.sub(r'\\([A-Za-z]+|%)', lambda m: _SIGNS.get(m[1], ''), text)
    text = text.replace('\\,', ' ').replace('\\ ', ' ').replace('{', '').replace('}', '')
    return re.sub(r'\s+', ' ', text).strip()


def has_marks(text: str) -> bool:
    return MATH_MARK_OPEN in (text or '')


def add_text_with_math(paragraph, text: str) -> None:
    """Writes ``text`` into ``paragraph``: plain stretches as runs, each marked equation as Word maths."""
    position = 0
    for match in _PIECE.finditer(text):
        if match.start() > position:
            paragraph.add_run(text[position:match.start()])
        omath = latex_to_omml(match.group(1))
        if omath is None:
            paragraph.add_run(latex_to_text(match.group(1)))
        else:
            paragraph._p.append(omath)
        position = match.end()
    rest = text[position:].replace(MATH_MARK_OPEN, '').replace(MATH_MARK_CLOSE, '')
    if rest:
        paragraph.add_run(rest)


def plain(text: str) -> str:
    """Marked text as one plain string (for places that can only hold text): equations become readable text."""
    return _PIECE.sub(lambda m: latex_to_text(m.group(1)), text or '')
