"""Parts questions on the printed page (HTML; the PDF is this page printed on the device).

Layout parts become HTML layout (grid, flex, tables), so text stays text; drawn parts become small SVG pictures
from ``parts_scenes``. Built-in activity designs still in their exact shape are drawn by ``layouts.py`` as one
picture, exactly as today (``designs.to_old_block``). Right to left comes from the page's ``dir``: rows, columns
and tables then run from the right, and full-width drawings are mirrored.
"""
import hashlib
import random
from html import escape
from typing import Any, Dict, List, Optional

from ..html_sanitize import sanitize_for_docx, sanitize_for_html
from . import parts_scenes
from .parts import list_items, table_cells
from .scene import to_svg
from .text_blocks import BLANK, URDU_LETTERS, _lines_html, _picture_img, _urdu, part_label

MM_PER_UNIT = 174 / parts_scenes.W
PICTURE_HEIGHTS_MM = {'s': 12, 'm': 20, 'l': 28, 'xl': 42}

PARTS_CSS = """
.pparts > * + * { margin-top: 2mm; }
.pt > * + .prow, .pt > * + .ptable, .pt > * + .pcols { margin-top: 1.5mm; }
.prow > .pcell > .ptext p:last-child { margin-bottom: 0; }
.ptext p { margin: 0 0 1mm; }
.ptext.heading { font-weight: 700; }
.ptext.small { font-size: 9.5pt; }
.pinl p { display: inline; margin: 0; }
.opts-inline { margin-inline-start: 3mm; font-weight: 700; }
.prow { display: flex; flex-wrap: wrap; gap: 3mm; align-items: flex-start; }
.prow.gap-s { gap: 1.5mm; } .prow.gap-l { gap: 6mm; }
.prow.spread-center { justify-content: center; } .prow.spread-spread { justify-content: space-between; }
.prow.grid { display: grid; }
.prow.grid.centre { display: flex; justify-content: center; }
.prow > .pcell { min-width: 0; }
.prow > .pcell.grow { flex: 1 1 40mm; }
.pcell.al-center { text-align: center; } .pcell.al-end { margin-inline-start: auto; text-align: end; }
.pdraw { display: inline-block; max-width: 100%; vertical-align: middle; }
.pdraw svg { display: block; width: 100%; height: auto; }
.ppic { display: block; max-width: 100%; object-fit: contain; }
.ppic.full { width: 100%; height: auto; max-height: 230mm; }
span.ppic { display: block; } span.ppic svg { display: block; height: 100%; width: auto; max-width: 100%; margin: 0 auto; }
span.ppic.full svg { width: 100%; height: auto; }
.al-center > .ppic, .al-center > .pdraw { margin: 0 auto; }
.pcols { width: 100%; border-collapse: collapse; }
.pcols th { text-align: start; border-bottom: 1.5px solid #1f2937; padding: 1.2mm 2mm; }
.pcols td { padding: 1.8mm 2mm; vertical-align: middle; }
.pcols.keyed td { border-bottom: 1px solid #e2e8f0; }
.pcols td b.k { display: inline-block; min-width: 6mm; }
.pcols td.mid { text-align: center; }
/* The dot to draw a line from sits beside the words or picture, not under it. */
.pcols.dotted td > .ptext, .pcols.dotted td > .ppic { display: inline-block; vertical-align: middle; }
.pcols.dotted .ptext p { margin: 0; }
.pbox { display: inline-block; border: 1.4px solid #1f2937; padding: 1mm 2.5mm; min-width: 9mm; text-align: center; }
.pbox.dashed { border-style: dashed; border-color: #64748b; }
.pdot { display: inline-block; width: 2.2mm; height: 2.2mm; border-radius: 50%; background: #1f2937; vertical-align: middle;
        margin: 0 2mm; }
.ptable { border-collapse: collapse; width: 100%; table-layout: fixed; }
.ptable td, .ptable th { padding: 1.5mm 2mm; vertical-align: top; height: 9mm; text-align: start; }
.ptable.b-all td, .ptable.b-all th { border: 1px solid #1f2937; }
.ptable.b-outer { border: 1.4px solid #1f2937; }
.ptable th { background: #f1f5f9; font-weight: 700; }
.pcard { border: 1.4px solid #1f2937; display: flex; flex-direction: column; }
.pcard.dashed { border-style: dashed; }
.pcard > div { padding: 1.5mm 2mm; } .pcard > div + div { border-top: 1.4px solid #1f2937; }
.pframe { position: relative; padding: 2mm 3mm; }
.pframe.solid { border: 1.4px solid #1f2937; } .pframe.dashed { border: 1.4px dashed #64748b; border-radius: 2mm; }
.pframe.rounded { border: 1.2px solid #cbd5e1; border-radius: 3mm; }
.pframe.none { padding: 0; }
/* Wavy: a scalloped edge of small arcs repeated along each side (printed: backgrounds kept on purpose). */
.pframe.wavy { padding: 3.5mm 4mm; -webkit-print-color-adjust: exact; print-color-adjust: exact;
  background: radial-gradient(circle at 50% 100%, #0000 4.3px, #1f2937 4.5px 5.7px, #0000 5.9px) top left / 12px 6px repeat-x,
    radial-gradient(circle at 50% 0, #0000 4.3px, #1f2937 4.5px 5.7px, #0000 5.9px) bottom left / 12px 6px repeat-x,
    radial-gradient(circle at 100% 50%, #0000 4.3px, #1f2937 4.5px 5.7px, #0000 5.9px) top left / 6px 12px repeat-y,
    radial-gradient(circle at 0 50%, #0000 4.3px, #1f2937 4.5px 5.7px, #0000 5.9px) top right / 6px 12px repeat-y; }
.pframe.bubble { border: 1.4px solid #1f2937; border-radius: 4mm; margin-bottom: 3.5mm; text-align: center; }
.pframe.bubble .ppic { margin: 0 auto; }
.pframe.bubble::after { content: ''; position: absolute; bottom: -2.1mm; width: 3.6mm; height: 3.6mm; background: #fff;
  border-inline-end: 1.4px solid #1f2937; border-bottom: 1.4px solid #1f2937; transform: rotate(45deg);
  inset-inline-start: 6mm; }
.pframe.bubble.tail-center::after { inset-inline-start: calc(50% - 1.8mm); }
.pframe.bubble.tail-end::after { inset-inline-start: auto; inset-inline-end: 6mm; }
.pframe .plabel { position: absolute; top: -2.6mm; inset-inline-start: 3mm; background: #fff; padding: 0 1.5mm; font-size: 9pt; }
.abox { display: inline-block; border: 1.4px solid #1f2937; vertical-align: middle; }
.abox.s { width: 10mm; height: 9mm; } .abox.m { width: 15mm; height: 12mm; } .abox.l { width: 32mm; height: 12mm; }
.aline { display: inline-block; border-bottom: 1.2px solid #1f2937; height: 6mm; vertical-align: bottom; }
.aline.dotted { border-bottom-style: dotted; border-bottom-width: 2px; }
.aline.short { width: 25mm; } .aline.medium { width: 60mm; } .aline.full { display: block; width: 100%; }
.blank.dotted { border-bottom-style: dotted; border-bottom-width: 2px; }
.blank.box { border: 1.2px solid #1f2937; height: 7mm; vertical-align: middle; }
.lines.dotted div { border-bottom-style: dotted; border-bottom-width: 2px; }
.opts.c3 { grid-template-columns: repeat(3, 1fr); }
.opts.boxed { display: flex; gap: 0; margin-top: 1.5mm; }
.opts.boxed .opt { flex: 1; border: 1.2px solid #1f2937; padding: 1.2mm 2mm; text-align: center; }
.opts.boxed .opt + .opt { border-inline-start: 0; }
.opt .tick { display: inline-block; width: 4.5mm; height: 4.5mm; border: 1.2px solid #1f2937; vertical-align: -0.8mm;
             margin-inline-end: 2mm; }
.opt .bub { display: inline-flex; align-items: center; justify-content: center; width: 5.5mm; height: 5.5mm;
            border: 1.2px solid #1f2937; border-radius: 50%; font-size: 8.5pt; margin-inline-end: 2mm; }
.part.flat { display: block; }
.ppassage { display: flow-root; }
.ppassage .ptitle { font-weight: 700; text-align: center; margin-bottom: 1.5mm; }
.ppassage img.qpic, .ppassage span.qpic { float: inline-end; max-width: 45mm; max-height: 40mm; margin-inline-start: 3mm; }
.ppassage.numbered .ptext { counter-reset: pl; }
.ppassage.numbered .ptext p { counter-increment: pl; position: relative; padding-inline-start: 8mm; }
.ppassage.numbered .ptext p::before { content: counter(pl); position: absolute; inset-inline-start: 0; color: #64748b;
                                      font-size: 9pt; }
.pframe.none .plabel { position: static; padding: 0; font-weight: 700; }
.pwbank { padding-top: 3.5mm; }
.wbs { display: flex; flex-wrap: wrap; gap: 1.5mm 7mm; justify-content: center; font-weight: 600; }
.ptiles { display: flex; flex-wrap: wrap; align-items: center; gap: 2mm; }
.tile { border: 1.4px solid #1f2937; border-radius: 1mm; padding: 1mm 3mm; min-width: 8mm; text-align: center; }
.tplus { font-weight: 700; }
.pitems { display: flex; flex-wrap: wrap; gap: 3mm 7mm; align-items: flex-end; }
.pitems.grid { display: grid; }
.pitems.down { flex-direction: column; align-items: flex-start; gap: 2mm; }
.pitem { display: flex; flex-direction: column; align-items: center; gap: 1mm; text-align: center; min-width: 10mm; }
.pitem.beside { flex-direction: row; text-align: start; gap: 2.5mm; }
.pitem .tick { display: inline-block; width: 4.5mm; height: 4.5mm; border: 1.2px solid #1f2937; }
.pitem .etext { font-size: 12pt; }
.pdrawbox { position: relative; padding: 2mm 3mm; break-inside: avoid; }
.pdrawbox.solid { border: 1.4px solid #1f2937; } .pdrawbox.dashed { border: 1.4px dashed #64748b; }
.pdrawbox .dlabel { font-size: 9.5pt; color: #475569; }
/* The items to sort sit in a dashed box, like a word bank, so they read as one set above the groups. */
.psort > .pitems { margin-bottom: 2.5mm; justify-content: center; border: 1.2px dashed #94a3b8; border-radius: 2mm;
                  padding: 2mm 3mm; }
.psort .ptable th { text-align: center; }
.psort .ptable td { height: auto; }
.psort .boxes { display: flex; gap: 3mm; }
.psort .boxes > .pframe { flex: 1; padding-top: 3.5mm; }
.plegend { display: inline-block; min-width: 45mm; padding: 3.5mm 4mm 2mm; }
.plegend .lrow { display: flex; align-items: center; gap: 2mm; margin: 1mm 0; }
.plegend .leq { font-weight: 700; }
.ppuzzle { display: flex; gap: 6mm; align-items: flex-start; flex-wrap: wrap; break-inside: avoid; }
.ppuzzle > .pdraw, .ppuzzle > svg { flex: 0 0 auto; }
.pwords { flex-direction: column; flex-wrap: nowrap; gap: 1mm; justify-content: flex-start; }
.pcluecols { flex: 1; min-width: 55mm; display: flex; flex-direction: column; gap: 2.5mm; }
.pclues > div { margin: 0.6mm 0; }
.pcut { break-inside: avoid; }
.pwarn { color: #b91c1c; font-size: 9.5pt; margin-top: 1.5mm; }
.cboxes { display: flex; gap: 3mm; flex-wrap: wrap; }
.cbox { flex: 1; min-width: 28mm; min-height: 26mm; border: 1.4px solid #1f2937; display: flex; flex-direction: column;
        justify-content: space-between; align-items: center; padding: 1mm; }
.cpaste { color: #94a3b8; font-size: 9pt; } .clabel { font-weight: 600; }
.ccut { margin-top: 6mm; border-top: 1.4px dashed #64748b; padding-top: 2mm; }
.cscissors { font-size: 9.5pt; color: #475569; }
.cpieces { display: flex; gap: 0; flex-wrap: wrap; margin-top: 1.5mm; }
.cpiece { flex: 1; min-width: 28mm; min-height: 20mm; border: 1.4px dashed #64748b; display: flex; flex-direction: column;
          align-items: center; justify-content: center; padding: 1mm; text-align: center; }
"""


class Ctx:
    def __init__(self, block: Dict[str, Any], store, labels: Dict[str, str], rtl: bool, width_mm=None):
        self.block, self.store, self.labels, self.rtl = block, store, labels, rtl
        # Word only: the width a question is written in (half the page when it sits beside another one).
        self.width_mm = width_mm


def _rich(value: Any) -> str:
    return sanitize_for_html(str(value or ''))


def _svg(scene, ctx: Ctx) -> str:
    if scene is None:
        return ''
    if ctx.rtl:
        scene = scene.mirrored()
    if scene.width >= parts_scenes.W * 0.9:
        return to_svg(scene, ctx.store)
    return f'<span class="pdraw" style="width:{scene.width * MM_PER_UNIT:.1f}mm">{to_svg(scene, ctx.store)}</span>'


def render_parts(parts: List[Any], ctx: Ctx) -> str:
    out: List[str] = []
    parts = [p for p in parts or [] if isinstance(p, dict)]
    index = 0
    while index < len(parts):
        part = parts[index]
        following = parts[index + 1] if index + 1 < len(parts) else None
        if part.get('kind') == 'text' and following and following.get('kind') == 'options' and following.get('style') == 'inline':
            out.append(f'<div class="pinl">{_rich(part.get("text"))}{_options(following, ctx)}</div>')
            index += 2
            continue
        out.append(render_part(part, ctx))
        index += 1
    return ''.join(out)


def render_part(part: Dict[str, Any], ctx: Ctx) -> str:
    renderer = RENDERERS.get(part.get('kind'))
    return renderer(part, ctx) if renderer else ''


# ---------------------------------------------------------------- layout

def _list(part, ctx) -> str:
    rows = list_items(part)
    if parts_scenes.is_drawn_list(part):
        return _svg(parts_scenes.drawn_list_scene([resolved for _item, resolved in rows]), ctx)
    style = part.get('numbering') or 'roman'
    out = []
    for index, (_item, resolved) in enumerate(rows, start=1):
        trailing = ''
        if resolved and resolved[-1].get('kind') == 'true_false':
            trailing = _true_false(resolved[-1], ctx)
            resolved = resolved[:-1]
        inner = render_parts(resolved, ctx)
        if index > 1 and part.get('or_between') is True:
            out.append(f'<li class="or-line">{escape(ctx.labels.get("or", "OR"))}</li>')
        if style == 'none':
            out.append(f'<li class="part flat"><div class="pt">{inner}</div>{trailing}</li>')
        else:
            label = part_label(index, style, ctx.labels)
            out.append(f'<li class="part"><span class="pn">({escape(label)})</span><div class="pt">{inner}</div>{trailing}</li>')
    return f'<ol class="parts">{"".join(out)}</ol>'


def _cell(child: Dict[str, Any], ctx: Ctx) -> str:
    classes = ['pcell']
    # A whole-line answer next to text ("198 ________") takes the rest of the row: on its own the cell has no width,
    # so a 100% line would print as nothing (found by the Phase 7 test-set run, page 10).
    if child.get('kind') == 'answer_line' and child.get('length') == 'full' or child.get('kind') == 'writing':
        classes.append('grow')
    if child.get('align') in ('center', 'end'):
        classes.append(f'al-{child["align"]}')
    style = f' style="flex:0 0 {child["width"]}%;max-width:{child["width"]}%"' if isinstance(child.get('width'), int) else ''
    return f'<div class="{" ".join(classes)}"{style}>{render_part(child, ctx)}</div>'


def _row(part, ctx) -> str:
    children = [c for c in part.get('children') or [] if isinstance(c, dict)]
    if parts_scenes.is_shape_row(part):
        if part.get('arrange') == 'path':
            return _svg(parts_scenes.path_row_scene(part), ctx)
        return _svg(parts_scenes.shape_row_scene(children, part.get('per_row'), bool(part.get('centre_last'))), ctx)
    classes = ['prow', f'gap-{part.get("gap") or "m"}', f'spread-{part.get("spread") or "start"}']
    per_row = part.get('per_row')
    style = ''
    if isinstance(per_row, int) and not isinstance(per_row, bool):
        if part.get('centre_last'):
            classes.append('grid centre')
            cells = ''.join(f'<div class="pcell" style="flex:0 0 calc({100 / per_row:.3f}% - 3mm)">{render_part(c, ctx)}</div>'
                            for c in children)
            return f'<div class="{" ".join(classes)}">{cells}</div>'
        classes.append('grid')
        style = f' style="grid-template-columns:repeat({per_row},minmax(0,1fr))"'
    return f'<div class="{" ".join(classes)}"{style}>{"".join(_cell(c, ctx) for c in children)}</div>'


def shuffle_order(count: int, seed_text: str) -> List[int]:
    """The printed order of a column marked to be mixed: fixed for a paper (seeded like today's Matching), never the
    saved order when there are two or more entries."""
    rng = random.Random(int(hashlib.sha1(seed_text.encode('utf-8')).hexdigest()[:12], 16))
    order = list(range(count))
    for _ in range(5):
        rng.shuffle(order)
        if count < 2 or any(i != j for i, j in enumerate(order)):
            break
    return order


def printed_columns(part: Dict[str, Any], block: Dict[str, Any]) -> List[List[Optional[int]]]:
    """For each column, the saved entry index printed in each row (the last column mixed when ``shuffle``)."""
    columns = [c if isinstance(c, list) else [] for c in part.get('columns') or []]
    out = [list(range(len(c))) for c in columns]
    if part.get('shuffle') and out:
        last = columns[-1]
        seed = str(block.get('id') or '') or '|'.join(sanitize_for_docx(str(p.get('text') or '')) for p in last if isinstance(p, dict))
        out[-1] = shuffle_order(len(last), seed)
    return out


def column_key(column: int, row: int, labels) -> str:
    """Entries are numbered 1, 2 in the first column and lettered a, b (Urdu الف، ب) in the others."""
    if column == 0:
        return str(row + 1)
    return URDU_LETTERS[row % len(URDU_LETTERS)] if _urdu(labels) else chr(97 + row % 26)


def _columns(part, ctx) -> str:
    columns = [c if isinstance(c, list) else [] for c in part.get('columns') or []]
    order = printed_columns(part, ctx.block)
    keyed = part.get('keys') == 'number_letter'
    headings = [h for h in part.get('headings') or [] if isinstance(h, str)]
    if not headings and keyed:
        headings = [ctx.labels['column_a'], ctx.labels['column_b']][:len(columns)]
    box = list(part.get('box') or []) + ['none'] * 3
    dots = bool(part.get('dots'))
    count = len(columns)
    rows = max([len(c) for c in columns] + [0])
    body = []
    for r in range(rows):
        cells = []
        for c, column in enumerate(columns):
            if r >= len(order[c]):
                cells.append('<td></td>')
                continue
            entry = column[order[c][r]]
            inner = render_part(entry, ctx) if isinstance(entry, dict) else ''
            if box[c] in ('solid', 'dashed'):
                inner = f'<span class="pbox{" dashed" if box[c] == "dashed" else ""}">{inner}</span>'
            if keyed:
                inner = f'<b class="k">{escape(column_key(c, r, ctx.labels))}.</b> {inner}'
            if dots:
                before = '<span class="pdot"></span>' if c > 0 else ''
                after = '<span class="pdot"></span>' if c < count - 1 else ''
                inner = f'{before}{inner}{after}'
            align = ' class="mid"' if 0 < c < count - 1 or (c == count - 1 and not keyed) else ''
            cells.append(f'<td{align}>{inner}</td>')
        body.append(f'<tr>{"".join(cells)}</tr>')
    head = ''
    if headings:
        head = '<tr>' + ''.join(f'<th>{escape(h)}</th>' for h in (headings + [''] * count)[:count]) + '</tr>'
    return f'<table class="pcols{" keyed" if keyed else ""}{" dotted" if dots else ""}">{head}{"".join(body)}</table>'


def _table(part, ctx) -> str:
    rows = table_cells(part)
    widths = [w for w in part.get('widths') or [] if isinstance(w, int)]
    cols = max([len(r) for r in rows] + [1])
    colgroup = ''.join(f'<col style="width:{w}%">' for w in widths[:cols]) if widths else ''
    out = []
    for r, row in enumerate(rows):
        tag = 'th' if r == 0 and part.get('heading_row') else 'td'
        cells = ''.join(f'<{tag}>{render_parts((cell or {}).get("parts") or [], ctx)}</{tag}>'
                        for cell in row if isinstance(cell, dict) or cell is None)
        out.append(f'<tr>{cells}</tr>')
    border = part.get('border') or 'all'
    return f'<table class="ptable b-{border}"><colgroup>{colgroup}</colgroup>{"".join(out)}</table>'


def _card(part, ctx) -> str:
    sections = ''.join(f'<div>{render_parts(s, ctx)}</div>' for s in part.get('sections') or [] if isinstance(s, list))
    return f'<div class="pcard{" dashed" if part.get("border") == "dashed" else ""}">{sections}</div>'


def _frame(part, ctx) -> str:
    style = part.get('style') or 'solid'
    height = f' style="min-height:{part["height"] * MM_PER_UNIT:.1f}mm"' if isinstance(part.get('height'), int) else ''
    label = f'<span class="plabel">{escape(str(part["label"]))}</span>' if part.get('label') else ''
    tail = f' tail-{part.get("tail") or "start"}' if style == 'bubble' else ''
    return f'<div class="pframe {style}{tail}"{height}>{label}{render_parts(part.get("children") or [], ctx)}</div>'


# ---------------------------------------------------------------- content

def _text(part, ctx) -> str:
    return f'<div class="ptext {part.get("style") or "normal"}">{_rich(part.get("text"))}</div>'


def _blanks(part, ctx) -> str:
    style = part.get('blank_style') or 'line'
    gap = f'<span class="blank{"" if style == "line" else " " + style}"></span>'
    text, found = BLANK.subn(gap, _rich(part.get('text')))
    return f'<div class="ptext">{text if found else text + " " + gap}</div>'


def _drawn(part, ctx) -> str:
    return _svg(parts_scenes.part_scene(part), ctx)


def true_size(ref) -> bool:
    """A ruler or a line to measure: printed at its real size, never fitted to the picture size."""
    return isinstance(ref, dict) and ref.get('make') == 'ruler'


def _picture(part, ctx) -> str:
    ref = part.get('picture')
    if not ref:
        return ''
    if true_size(ref):
        from .makers import make
        scene = make(ref)
        return f'<span class="pdraw" style="width:{scene.width * MM_PER_UNIT:.2f}mm">{to_svg(scene, ctx.store)}</span>'
    if part.get('place') == 'beside':
        return _picture_img(ctx.store, ref)
    size = part.get('size') or 'm'
    if size == 'full':
        return _picture_img(ctx.store, ref, 'ppic full')
    html = _picture_img(ctx.store, ref, 'ppic')
    height = PICTURE_HEIGHTS_MM.get(size, 20)
    return html.replace('class="ppic"', f'class="ppic" style="height:{height}mm"', 1)


# ---------------------------------------------------------------- answers

def _writing(part, ctx) -> str:
    if part.get('style') in ('band', 'grid'):
        return _drawn(part, ctx)
    lines = part.get('lines') if isinstance(part.get('lines'), int) else 2
    html = _lines_html(lines)
    return html.replace('class="lines"', 'class="lines dotted"', 1) if part.get('style') == 'dotted_lines' else html


def _answer_box(part, ctx) -> str:
    return f'<span class="abox {part.get("size") or "m"}"></span>'


def _answer_line(part, ctx) -> str:
    dotted = ' dotted' if part.get('style') == 'dotted' else ''
    return f'<span class="aline {part.get("length") or "medium"}{dotted}"></span>'


def option_columns(part: Dict[str, Any], options: List[Dict[str, Any]]) -> int:
    """Options per line: as chosen, else as today's multiple choice decides (pictures four to a line, short words
    four, longer two, long one)."""
    setting = part.get('per_row')
    if isinstance(setting, int) and not isinstance(setting, bool) and setting in (1, 2, 3, 4):
        return setting
    if any(o.get('picture') for o in options):
        return 4 if len(options) <= 4 else 2
    longest = max((len(sanitize_for_docx(o.get('text') or '')) for o in options), default=0)
    if longest <= 14 and len(options) <= 4:
        return 4
    return 2 if longest <= 34 else 1


def option_key(index: int, part: Dict[str, Any], labels) -> str:
    keys = part.get('keys') or 'letter'
    if keys == 'none':
        return ''
    if keys == 'number':
        return str(index + 1)
    return URDU_LETTERS[index] if _urdu(labels) else 'ABCDEF'[index]


def _options(part, ctx) -> str:
    options = [o if isinstance(o, dict) else {'text': o} for o in part.get('options') or []][:6]
    style = part.get('style') or 'plain'
    if style == 'inline':
        sep = '، ' if ctx.rtl else ' / '
        words = sep.join(sanitize_for_html(sanitize_for_docx(o.get('text') or '')) for o in options)
        return f'<span class="opts-inline">{words}</span>'
    cells = []
    for i, option in enumerate(options):
        key = option_key(i, part, ctx.labels)
        picture = _picture_img(ctx.store, option.get('picture'), '')
        text = _rich(option.get('text'))
        if style == 'tick':
            lead = '<span class="tick"></span>'
        elif style == 'bubble':
            lead = f'<span class="bub">{escape(key or str(i + 1))}</span>'
        else:
            lead = f'<b>{escape(key)}.</b> ' if key else ''
        cells.append(f'<span class="opt">{lead}{text}{picture}</span>')
    if style == 'boxed':
        return f'<div class="opts boxed">{"".join(cells)}</div>'
    return f'<div class="opts c{option_columns(part, options)}">{"".join(cells)}</div>'


def _true_false(part, ctx) -> str:
    return f'<span class="tf">{ctx.labels["true_false"]}</span>'


# ---------------------------------------------------------------- Wave 2 (Phase 5, batch 5a)

DRAWING_HEIGHTS_MM = {'s': 40, 'm': 70, 'l': 110}


def entries_of(part: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [e if isinstance(e, dict) else {'text': str(e)} for e in part.get('entries') or []]


def printed_words(part: Dict[str, Any], block: Dict[str, Any], name: str) -> List[str]:
    """A word bank's words or a part's tiles in print order: mixed (seeded, so the same paper prints the same way)
    when the teacher asks for it."""
    words = [str(w) for w in part.get(name) or [] if str(w).strip()]
    if not part.get('shuffle') or len(words) < 2:
        return words
    order = shuffle_order(len(words), f'{block.get("id") or ""}|{part.get("id") or ""}|' + '|'.join(words))
    return [words[i] for i in order]


def _entry_html(entry: Dict[str, Any], ctx: Ctx) -> str:
    picture = _picture_img(ctx.store, entry.get('picture'), 'ppic') if entry.get('picture') else ''
    picture = picture.replace('class="ppic"', 'class="ppic" style="height:18mm"', 1)
    text = str(entry.get('text') or '').strip()
    return picture + (f'<span class="etext">{escape(text)}</span>' if text else '')


def _items_box(cells: List[str], per_row: Any, extra: str = '') -> str:
    if isinstance(per_row, int) and not isinstance(per_row, bool):
        return (f'<div class="pitems grid{extra}" style="grid-template-columns:repeat({per_row},minmax(0,1fr))">'
                f'{"".join(cells)}</div>')
    return f'<div class="pitems{extra}">{"".join(cells)}</div>'


def _passage(part, ctx) -> str:
    style = part.get('style') or 'rounded'
    title = f'<div class="ptitle">{escape(str(part["title"]))}</div>' if part.get('title') else ''
    picture = _picture_img(ctx.store, part.get('picture')) if part.get('picture') else ''
    numbered = ' numbered' if part.get('line_numbers') else ''
    return f'<div class="pframe {style} ppassage{numbered}">{title}{picture}<div class="ptext">{_rich(part.get("text"))}</div></div>'


def _word_bank(part, ctx) -> str:
    style = part.get('style') or 'dashed'
    title = str(part.get('title') or '').strip() or ctx.labels['word_bank']
    words = ''.join(f'<span>{escape(w)}</span>' for w in printed_words(part, ctx.block, 'words'))
    return f'<div class="pframe {style} pwbank"><span class="plabel">{escape(title)}</span><div class="wbs">{words}</div></div>'


def _tiles(part, ctx) -> str:
    tiles = [f'<span class="tile">{escape(t)}</span>' for t in printed_words(part, ctx.block, 'tiles')]
    if part.get('style') != 'join':
        return f'<div class="ptiles">{"".join(tiles)}</div>'
    joined = '<span class="tplus">+</span>'.join(tiles)
    return f'<div class="ptiles">{joined}<span class="tplus">=</span><span class="aline medium"></span></div>'


def _mark_items(part, ctx) -> str:
    action = part.get('action') or 'circle'
    tick = '<span class="tick"></span>' if action == 'tick' else ''
    cells = [f'<span class="pitem">{_entry_html(e, ctx)}{tick}</span>' for e in entries_of(part)]
    return _items_box(cells, part.get('per_row'))


def _ordering(part, ctx) -> str:
    entries = entries_of(part)
    box = '<span class="abox s"></span>'
    if part.get('layout') == 'below':
        return _items_box([f'<span class="pitem">{_entry_html(e, ctx)}{box}</span>' for e in entries], part.get('per_row'))
    cells = [f'<span class="pitem beside">{box}{_entry_html(e, ctx)}</span>' for e in entries]
    # Sentences (a story to put in order) read down the page; pictures sit side by side.
    down = '' if any(e.get('picture') for e in entries) or isinstance(part.get('per_row'), int) else ' down'
    return _items_box(cells, part.get('per_row'), down)


def _drawing(part, ctx) -> str:
    style = part.get('style') or 'solid'
    height = DRAWING_HEIGHTS_MM.get(part.get('height') or 'm', 70)
    label = f'<div class="dlabel">{escape(str(part["label"]))}</div>' if part.get('label') else ''
    picture = ''
    if part.get('picture'):
        picture = _picture_img(ctx.store, part['picture'], 'ppic').replace(
            'class="ppic"', f'class="ppic" style="height:{min(height - 10, 45)}mm;margin:2mm auto 0"', 1)
    return f'<div class="pdrawbox {style}" style="min-height:{height}mm">{label}{picture}</div>'


def _sort_groups(part, ctx) -> str:
    groups = [str(g) for g in part.get('groups') or []]
    lines = part.get('lines') if isinstance(part.get('lines'), int) else 4
    items = _items_box([f'<span class="pitem">{_entry_html(e, ctx)}</span>' for e in entries_of(part)], None)
    space = _lines_html(lines)
    if part.get('layout') == 'boxes':
        boxes = ''.join(f'<div class="pframe solid"><span class="plabel">{escape(g)}</span>{space}</div>' for g in groups)
        return f'<div class="psort">{items}<div class="boxes">{boxes}</div></div>'
    head = ''.join(f'<th>{escape(g)}</th>' for g in groups)
    body = ''.join(f'<td>{space}</td>' for _g in groups)
    return f'<div class="psort">{items}<table class="ptable b-all"><tr>{head}</tr><tr>{body}</tr></table></div>'


def _legend(part, ctx) -> str:
    style = part.get('style') or 'solid'
    title = str(part.get('title') or '').strip() or ctx.labels['key']
    rows = []
    for row in part.get('rows') or []:
        if not isinstance(row, dict):
            continue
        picture = _picture_img(ctx.store, row.get('picture'), 'ppic') if row.get('picture') else ''
        picture = picture.replace('class="ppic"', 'class="ppic" style="height:9mm;width:auto"', 1)
        rows.append(f'<div class="lrow">{picture}<span class="leq">=</span><span>{escape(str(row.get("text") or ""))}</span></div>')
    return f'<div class="pframe {style} plegend"><span class="plabel">{escape(title)}</span>{"".join(rows)}</div>'


def _not_placed(part) -> str:
    """A note in the editor's preview naming the words the app could not fit. A paper with them never prints: the
    check lists them as still to fill."""
    from .parts_puzzles import unplaced
    left_out = unplaced(part)
    if not left_out:
        return ''
    return (f'<div class="pwarn">These words do not fit: {escape(", ".join(left_out))}. '
            f'Change them or press Shuffle.</div>')


def _word_search(part, ctx) -> str:
    words = ''.join(f'<span>{escape(str(w).strip())}</span>' for w in part.get('words') or [] if str(w).strip())
    return f'<div class="ppuzzle">{_drawn(part, ctx)}<div class="wbs pwords">{words}</div></div>{_not_placed(part)}'


def _crossword(part, ctx) -> str:
    from .parts_puzzles import crossword_clues
    clues = crossword_clues(part)
    lists = ''.join(
        f'<div class="pclues"><b>{escape(ctx.labels[name])}</b>'
        + ''.join(f'<div><b>{n}.</b> {escape(text)}</div>' for n, text in clues[name]) + '</div>'
        for name in ('across', 'down') if clues[name])
    return f'<div class="ppuzzle">{_drawn(part, ctx)}<div class="pcluecols">{lists}</div></div>{_not_placed(part)}'


def cut_order(part: Dict[str, Any], block: Dict[str, Any]) -> List[int]:
    """The order the cut-out pieces print in: mixed (seeded, the same every print) unless the teacher says not to."""
    count = len(part.get('pieces') or [])
    if part.get('shuffle') is False or count < 2:
        return list(range(count))
    return shuffle_order(count, f'{block.get("id") or ""}|{part.get("id") or ""}|cut|{count}')


def _cut_strip(part, ctx) -> str:
    pieces = [p if isinstance(p, dict) else {'text': str(p)} for p in part.get('pieces') or []]
    cells = ''.join(f'<span class="cpiece">{_entry_html(pieces[i], ctx)}</span>' for i in cut_order(part, ctx.block))
    labels = [str(x) for x in part.get('labels') or []]
    boxes = ''.join(f'<span class="cbox"><span class="cpaste">{escape(ctx.labels["paste"])}</span>'
                    f'<span class="clabel">{escape(labels[i]) if i < len(labels) else ""}</span></span>'
                    for i in range(len(pieces)))
    return (f'<div class="pcut"><div class="cboxes">{boxes}</div>'
            f'<div class="ccut"><span class="cscissors">✂ {escape(ctx.labels["cut"])}</span><div class="cpieces">{cells}</div></div></div>')


RENDERERS = {
    'list': _list, 'row': _row, 'columns': _columns, 'table': _table, 'card': _card, 'frame': _frame,
    'text': _text, 'blanks': _blanks, 'shape_label': _drawn, 'outline': _drawn, 'letter_rows': _drawn,
    'picture': _picture, 'picture_repeat': _drawn, 'compare': _drawn, 'decoration': _drawn,
    'writing': _writing, 'answer_box': _answer_box, 'answer_line': _answer_line, 'options': _options,
    'true_false': _true_false,
    'passage': _passage, 'word_bank': _word_bank, 'tiles': _tiles, 'mark_items': _mark_items, 'ordering': _ordering,
    'drawing': _drawing, 'sort_groups': _sort_groups,
    'trace': _drawn, 'label_picture': _drawn, 'column_sum': _drawn, 'long_division': _drawn,
    'legend': _legend, 'venn': _drawn, 'flow': _drawn, 'timeline': _drawn, 'mind_map': _drawn,
    'number_bond': _drawn, 'bar_model': _drawn, 'graph': _drawn,
    'word_search': _word_search, 'crossword': _crossword, 'cut_strip': _cut_strip,
}


def render_block_html(block: Dict[str, Any], store, labels: Dict[str, str], rtl: bool) -> (str, bool):
    """The body of a parts question (the title is drawn by html_renderer). Returns the HTML and whether it is one
    drawing (then the question is kept on one page, like today's activity questions)."""
    from .designs import to_old_block
    from .layouts import build_scene
    old = to_old_block(block)
    if old is not None and old['type'] != 'oral':
        scene = build_scene(old, rtl)
        if scene is not None:
            return to_svg(scene, store), True
    ctx = Ctx(block, store, labels, rtl)
    parts = (block.get('data') or {}).get('parts') or []
    return render_parts(parts, ctx), _all_drawing(parts)


def _all_drawing(parts: List[Any]) -> bool:
    """A question that is only drawings (a writing grid, copybook lines, a row of shapes...) is kept on one page, as
    today's activity questions are; one with text may break across pages."""
    from .parts import DRAWN_KINDS
    parts = [p for p in parts if isinstance(p, dict)]
    return bool(parts) and all(
        p.get('kind') in DRAWN_KINDS or parts_scenes.is_shape_row(p)
        or (p.get('kind') == 'writing' and p.get('style') in ('band', 'grid'))
        for p in parts)
