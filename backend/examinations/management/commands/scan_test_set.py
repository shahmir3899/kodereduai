"""Question Parts Phase 7 (docs/QUESTION_PARTS_PHASE7.md): scan the parts test set and say how close the scan comes.

    python manage.py scan_test_set --out <folder>                 # every page, with Gemini
    python manage.py scan_test_set --out <folder> --pages 2,9     # some pages
    python manage.py scan_test_set --out <folder> --fake          # no AI: the expected answers as the replies
    python manage.py scan_test_set --out <folder> --replies <dir> # no AI: replies saved by an earlier run

Reads the page images in docs/paper-builder-v2-samples/parts-test-set from disk. **Writes nothing to the database or
to storage:** cut-out pictures stay in memory and go into the report only. Google Vision is not used (its text step
needs a web address); a real scan adds Vision's text, which only helps the wording.

For each test-set question (TS01-TS35) the scanned question with the closest title on the same page is compared:
- no edit: the same part tree (kinds, nesting, number of numbered parts), the same title and texts (case, spaces,
  punctuation and numbering ignored) and every picture present (any library name, maker or crop);
- small edit: the same part tree, with texts at least 85% alike, or only the title or a picture to fix;
- redo: a different tree, or no matching question.
Layout-only settings (size, align, per row) and answers are not compared.
"""
import base64
import difflib
import io
import json
import re
import time
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

ROOT = Path(settings.BASE_DIR).parent
TEST_SET = ROOT / 'docs' / 'paper-builder-v2-samples' / 'parts-test-set'
FIXTURES = ROOT / 'docs' / 'paper-contract' / 'parts-fixtures.json'
FAKE_HOST = 'https://scan-test.invalid'


# ---------------------------------------------------------------- comparing

def kinds(parts: List[Any]) -> list:
    out = []
    for part in parts or []:
        if not isinstance(part, dict):
            continue
        entry = [part.get('kind')]
        if part.get('kind') == 'list':
            entry += [kinds(part.get('template')), len(part.get('items') or [])]
        if part.get('children'):
            entry.append(kinds(part['children']))
        for key in ('columns', 'sections'):
            if isinstance(part.get(key), list):
                entry.append([kinds(c) for c in part[key] if isinstance(c, list)])
        if isinstance(part.get('cells'), list):
            entry.append([[kinds((c or {}).get('parts')) for c in row] for row in part['cells'] if isinstance(row, list)])
        out.append(entry)
    return out


_TAG = re.compile(r'<[^>]+>')
_LEAD = re.compile(r'^\s*(?:\(?[a-z0-9ivx]{1,4}[.)]|\(?[؀-ۿ]\))\s+', re.I)


def norm(text: Any) -> str:
    from html import unescape
    # Twice: the cleaner escapes text it is given, so HTML typed into an expected answer arrives escaped once more.
    text = unescape(_TAG.sub(' ', unescape(str(text or ''))))
    text = _TAG.sub(' ', text)
    text = _LEAD.sub('', text)
    text = re.sub(r'[^\w؀-ۿ]+', ' ', text.lower())
    return ' '.join(text.split())


TEXT_KEYS = {'text', 'label', 'title', 'words', 'tiles', 'groups', 'circles', 'centre', 'headings', 'rows', 'clue',
             'word', 'date', 'value', 'whole', 'pieces', 'numbers', 'dividend', 'divisor', 'target'}


def texts(value: Any, key: str = '') -> List[str]:
    """Every printed text in a parts tree (not answers), normalised."""
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ('answer', 'answers', 'id', 'kind', 'picture', 'make', 'crop'):
                continue
            out += texts(v, k)
    elif isinstance(value, list):
        for v in value:
            out += texts(v, key)
    elif isinstance(value, (str, int, float)) and not isinstance(value, bool) and key in TEXT_KEYS:
        n = norm(value)
        if n:
            out.append(n)
    return out


def pictures(value: Any, key: str = '') -> List[Any]:
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            if k == 'picture' or k.endswith('_picture'):
                if v:
                    out.append(v)
            else:
                out += pictures(v, k)
    elif isinstance(value, list):
        for v in value:
            out += pictures(v, key)
    return out


def compare(expected: Dict[str, Any], scanned: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if scanned is None or scanned.get('type') != 'custom':
        return {'verdict': 'redo', 'why': 'no matching question was read'}
    e_parts, s_parts = expected['data']['parts'], scanned['data']['parts']
    same_tree = kinds(e_parts) == kinds(s_parts)
    title_ok = norm(expected.get('title')) == norm(scanned.get('title'))
    e_text, s_text = ' | '.join(texts(e_parts)), ' | '.join(texts(s_parts))
    text_ok = sorted(texts(e_parts)) == sorted(texts(s_parts))
    likeness = difflib.SequenceMatcher(None, e_text, s_text).ratio() if (e_text or s_text) else 1.0
    e_pics, s_pics = pictures(e_parts), pictures(s_parts)
    pics_ok = len(e_pics) == len(s_pics)
    wrong_library = sum(1 for a, b in zip(e_pics, s_pics) if isinstance(a, str) and isinstance(b, str) and a != b)
    why = []
    if not same_tree:
        why.append('different parts')
    if not title_ok:
        why.append('title')
    if not text_ok:
        why.append(f'texts {likeness:.0%} alike')
    if not pics_ok:
        why.append(f'{len(s_pics)} of {len(e_pics)} pictures')
    if same_tree and title_ok and text_ok and pics_ok:
        verdict = 'no edit'
    elif same_tree and (text_ok or likeness >= 0.85):
        verdict = 'small edit'
    else:
        verdict = 'redo'
    return {'verdict': verdict, 'why': ', '.join(why) or 'all the same', 'likeness': round(likeness, 3),
            'wrong_library': wrong_library}


def best_match(expected: Dict[str, Any], scanned: List[Dict[str, Any]], used: set) -> Optional[Dict[str, Any]]:
    best, best_score = None, 0.0
    for index, block in enumerate(scanned):
        if index in used:
            continue
        score = difflib.SequenceMatcher(None, norm(expected.get('title')), norm(block.get('title'))).ratio()
        if block.get('type') == 'custom' and kinds(block['data']['parts']) == kinds(expected['data']['parts']):
            score += 0.3
        if score > best_score:
            best, best_score = index, score
    if best is None or best_score < 0.45:
        return None
    used.add(best)
    return scanned[best]


# ---------------------------------------------------------------- the command

class Command(BaseCommand):
    help = 'Scan the Question Parts test set (Phase 7) and report how many questions need no edit, and tokens per page.'

    def add_arguments(self, parser):
        parser.add_argument('--out', required=True, help='Folder for the report, the replies and the numbers.')
        parser.add_argument('--pages', default='', help='Page numbers, e.g. 2,9 (default: all 23).')
        parser.add_argument('--fake', action='store_true', help='No AI: use the expected answers as replies.')
        parser.add_argument('--replies', default='', help='No AI: reuse the replies saved by an earlier run.')
        parser.add_argument('--pause', type=float, default=6.0, help='Seconds between pages (free-plan limits).')
        parser.add_argument('--label', default='run', help='Name of this run in the report.')

    def handle(self, *args, **options):
        out = Path(options['out'])
        out.mkdir(parents=True, exist_ok=True)
        (out / 'replies').mkdir(exist_ok=True)
        expected = self._expected()
        # Every page is scanned (tokens per page are counted on all 23); only questions with an expected answer in
        # parts-fixtures.json are scored.
        pages = sorted(int(p.name[4:6]) for p in TEST_SET.glob('page*_*'))
        if options['pages']:
            wanted = {int(p) for p in options['pages'].split(',') if p.strip()}
            pages = [p for p in pages if p in wanted] or sorted(wanted)
        mode = 'fake' if options['fake'] else 'replies' if options['replies'] else 'gemini'
        if mode == 'gemini' and not getattr(settings, 'GEMINI_API_KEY', ''):
            raise CommandError('GEMINI_API_KEY is not set.')
        # The test reads local files: no Vision (it needs a web address) and nothing stored anywhere.
        settings.GOOGLE_VISION_API_KEY = ''
        settings.SUPABASE_URL = FAKE_HOST
        rows, page_rows, crops = [], [], {}
        for number, page in enumerate(pages):
            if number and mode == 'gemini':
                time.sleep(options['pause'])
            image_path = next(TEST_SET.glob(f'page{page:02d}_*'))
            jpeg = self._jpeg(image_path)
            started = time.time()
            try:
                result = self._scan(page, jpeg, mode, options, expected, crops)
            except Exception as exc:  # one page's failure must not stop the run
                self.stderr.write(f'page {page:02d}: {exc}')
                result = {'blocks': [], 'notes': [str(exc)], 'usage': None, 'pictures': {}}
            seconds = time.time() - started
            usage = result.get('usage') or {}
            page_rows.append({'page': page, 'file': image_path.name, 'questions': len(result.get('blocks') or []),
                              'blocks': result.get('blocks') or [], 'direction': result.get('direction') or 'ltr',
                              'prompt_tokens': usage.get('prompt_tokens'), 'output_tokens': usage.get('output_tokens'),
                              'seconds': round(seconds, 1), 'notes': result.get('notes') or [],
                              'pictures': result.get('pictures') or {}})
            used: set = set()
            for ts, (p, block) in expected.items():
                if p != page:
                    continue
                scanned = best_match(block, result.get('blocks') or [], used)
                rows.append({'id': ts, 'page': page, 'expected': block, 'scanned': scanned, **compare(block, scanned)})
            self.stdout.write(f"page {page:02d}: {page_rows[-1]['questions']} questions, "
                              f"{usage.get('prompt_tokens')} + {usage.get('output_tokens')} tokens, {seconds:.0f}s")
        summary = self._summary(rows, page_rows, mode, options['label'])
        (out / f"{options['label']}.json").write_text(json.dumps(
            {'summary': summary, 'pages': [{k: v for k, v in p.items() if k != 'blocks'} for p in page_rows],
             'questions': [{k: v for k, v in r.items() if k not in ('expected', 'scanned')} for r in rows]},
            ensure_ascii=False, indent=1), encoding='utf-8')
        (out / f"{options['label']}.html").write_text(self._report(summary, rows, page_rows, crops), encoding='utf-8')
        self.stdout.write(json.dumps(summary, ensure_ascii=False))

    # ------------------------------------------------------------ helpers

    @staticmethod
    def _expected() -> Dict[str, Tuple[int, Dict[str, Any]]]:
        table = (TEST_SET / 'README.md').read_text(encoding='utf-8')
        pages = {m.group(1): int(m.group(2)) for m in re.finditer(r'^\| (TS\d+) \| (\d+) \|', table, re.M)}
        questions = json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']
        return {q['id']: (pages[q['id']], q['block']) for q in questions if q['id'] in pages}

    @staticmethod
    def _jpeg(path: Path) -> bytes:
        from PIL import Image
        with Image.open(path) as image:
            image = image.convert('RGB')
            image.thumbnail((2000, 2000))
            buffer = io.BytesIO()
            image.save(buffer, format='JPEG', quality=88)
        return buffer.getvalue()

    def _scan(self, page, jpeg, mode, options, expected, crops) -> Dict[str, Any]:
        from examinations import paper_scan_blocks as scan
        out = Path(options['out'])
        resolver = _MemoryResolver(jpeg, crops, page)
        if mode == 'gemini':
            context = {'image_bytes': jpeg, 'picture_resolver': resolver, 'raw_replies': []}
            try:
                return scan.scan_page(f'{FAKE_HOST}/page{page:02d}.jpg', context, provider='gemini')
            finally:
                if context['raw_replies']:
                    (out / 'replies' / f'page{page:02d}.json').write_text(
                        json.dumps(context['raw_replies'][0], ensure_ascii=False, indent=1), encoding='utf-8')
        if mode == 'replies':
            raw = json.loads((Path(options['replies']) / f'page{page:02d}.json').read_text(encoding='utf-8'))
        else:
            raw = {'questions': [{'title': b.get('title'), 'marks': b.get('marks'), 'design': b.get('design'),
                                  'parts': b['data']['parts']} for p, b in expected.values() if p == page]}
        return scan.clean_result(json.loads(json.dumps(raw)), resolver)

    @staticmethod
    def _summary(rows, page_rows, mode, label) -> Dict[str, Any]:
        count = len(rows) or 1
        verdicts = {v: sum(1 for r in rows if r['verdict'] == v) for v in ('no edit', 'small edit', 'redo')}
        prompt = [p['prompt_tokens'] for p in page_rows if p['prompt_tokens']]
        output = [p['output_tokens'] for p in page_rows if p['output_tokens']]
        totals = [a + b for a, b in zip(prompt, output)]
        return {
            'label': label, 'mode': mode, 'pages': len(page_rows), 'questions': len(rows),
            **{v.replace(' ', '_'): n for v, n in verdicts.items()},
            'no_edit_share': round(verdicts['no edit'] / count, 3),
            'small_edit_share': round(verdicts['small edit'] / count, 3),
            'tokens_per_page_avg': round(sum(totals) / len(totals)) if totals else None,
            'tokens_per_page_max': max(totals) if totals else None,
            'prompt_tokens_avg': round(sum(prompt) / len(prompt)) if prompt else None,
            'output_tokens_avg': round(sum(output) / len(output)) if output else None,
            'wrong_library_pictures': sum(r.get('wrong_library', 0) for r in rows),
        }

    @staticmethod
    def _photo(name: str) -> str:
        from PIL import Image
        with Image.open(TEST_SET / name) as image:
            image = image.convert('RGB')
            image.thumbnail((900, 1300))
            buffer = io.BytesIO()
            image.save(buffer, format='JPEG', quality=70)
        return 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')

    @classmethod
    def _render_page(cls, blocks: List[Dict[str, Any]], direction: str, crops: Dict[str, bytes]) -> str:
        if not blocks:
            return '<p class="none">Nothing read</p>'
        return cls._render(None, direction, crops, blocks=blocks, height=1200)

    @staticmethod
    def _render(block: Optional[Dict[str, Any]], direction: str, crops: Dict[str, bytes], blocks=None, height=340) -> str:
        if block is None and not blocks:
            return '<p class="none">Not read</p>'
        from examinations.paper_blocks import layouts
        from examinations.paper_blocks.html_renderer import render_html
        from examinations.paper_blocks.pictures import PictureStore
        store = PictureStore([Path(layouts.__file__).parent / 'samples' / 'pictures'], fetch=lambda url: crops.get(url))
        html = render_html({'direction': direction, 'header': {}, 'blocks': blocks or [block]}, store)
        body = html[html.find('<section'):html.rfind('</section>') + 10] if '<section' in html else html
        style = html[html.find('<style'):html.find('</style>') + 8] if '<style' in html else ''
        for url, data in crops.items():
            body = body.replace(url, 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii'))
        return (f'<iframe style="height:{height}px" '
                f'srcdoc="{escape("<html><head>" + style + "</head><body>" + body + "</body></html>")}"></iframe>')

    def _report(self, summary, rows, page_rows, crops) -> str:
        expected_dir = json.loads(FIXTURES.read_text(encoding='utf-8'))['questions']
        direction = {q['id']: q.get('direction', 'ltr') for q in expected_dir}
        head = ''.join(f'<li><b>{escape(k)}</b>: {escape(str(v))}</li>' for k, v in summary.items())
        pages = ''.join(
            f"<tr><td>{p['page']:02d}</td><td>{p['questions']}</td><td>{p['prompt_tokens']}</td><td>{p['output_tokens']}</td>"
            f"<td>{p['seconds']}</td><td>{escape('; '.join(p['notes'])[:400])}</td></tr>" for p in page_rows)
        photos = ''.join(
            f"<section class='q'><h3>Page {p['page']:02d} · {escape(p['file'])}</h3><div class='pair'>"
            f"<div><img src='{self._photo(p['file'])}' style='width:100%;border:1px solid #cbd5e1'></div>"
            f"<div>{self._render_page(p['blocks'], p['direction'], crops)}</div></div></section>" for p in page_rows)
        items = []
        for row in rows:
            colour = {'no edit': '#16a34a', 'small edit': '#d97706', 'redo': '#dc2626'}[row['verdict']]
            items.append(
                f"<section class='q'><h3>{row['id']} · page {row['page']:02d} · <span style='color:{colour}'>{row['verdict']}"
                f"</span> <small>({escape(row['why'])})</small></h3><div class='pair'>"
                f"<div><h4>Expected</h4>{self._render(row['expected'], direction[row['id']], crops)}</div>"
                f"<div><h4>Scanned</h4>{self._render(row['scanned'], direction[row['id']], crops)}</div></div></section>")
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>Scan test set: {escape(summary['label'])}</title>
<style>body{{font:14px system-ui,sans-serif;margin:16px;color:#0f172a}} .pair{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
iframe{{width:100%;height:340px;border:1px solid #cbd5e1;border-radius:6px;background:#fff}} table{{border-collapse:collapse}}
td,th{{border:1px solid #cbd5e1;padding:3px 6px;font-size:12px;vertical-align:top}} .q{{border-top:1px solid #e2e8f0;margin-top:14px}}
h3{{font-size:15px}} h4{{margin:4px 0;font-size:12px;color:#475569}}</style></head><body>
<h1>Scan test set: {escape(summary['label'])}</h1><ul>{head}</ul>
<h2>Pages</h2><table><tr><th>Page</th><th>Questions read</th><th>Prompt tokens</th><th>Output tokens</th><th>Seconds</th><th>Notes</th></tr>{pages}</table>
<h2>Every page: the photo and what the scan read</h2>{photos}
<h2>Test-set questions against the expected answers (Phase 0 shapes, often shortened: a guide, not the score)</h2>
{''.join(items)}</body></html>"""


class _MemoryResolver:
    """The scan's picture resolver, with cut-out pictures kept in memory (never stored) and the raw reply kept for
    later re-cleaning."""

    def __new__(cls, jpeg: bytes, crops: Dict[str, bytes], page: int):
        from examinations import paper_scan_blocks as scan

        class Resolver(scan._PictureResolver):
            def _crop(self, box):
                from PIL import Image
                if self.crops >= scan.MAX_CROPS_PER_PAGE or not isinstance(box, (list, tuple)) or len(box) != 4:
                    return None
                try:
                    ymin, xmin, ymax, xmax = (min(max(float(v) / scan.BOX_SCALE, 0.0), 1.0) for v in box)
                except (TypeError, ValueError):
                    return None
                if ymax <= ymin or xmax <= xmin or not 0.0004 <= (ymax - ymin) * (xmax - xmin) <= 0.6:
                    return None
                image = Image.open(io.BytesIO(jpeg))
                w, h = image.size
                piece = image.crop((int(xmin * w), int(ymin * h), int(xmax * w), int(ymax * h))).convert('RGB')
                buffer = io.BytesIO()
                piece.save(buffer, format='JPEG', quality=80)
                self.crops += 1
                url = f'{FAKE_HOST}/page{page:02d}/fig{self.crops}.jpg'
                crops[url] = buffer.getvalue()
                return url

        resolver = Resolver(f'{FAKE_HOST}/page{page:02d}.jpg', None, jpeg)
        return resolver
