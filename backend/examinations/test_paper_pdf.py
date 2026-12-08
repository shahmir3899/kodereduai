"""PDF paper upload (docs/PAPER_IMPORT_IMPROVEMENTS.md, Part D). Files are made here; every AI and storage call is mocked."""
import io
import zipfile
from unittest.mock import MagicMock, patch

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from fpdf import FPDF

from examinations import paper_ai_status as ai_status, paper_pdf_reader as reader, paper_pdf_rules as rules
from examinations.models import PaperUpload
from examinations.paper_docx_guess import plain
from examinations.paper_docx_reader import DocxError
from examinations.paper_scan_blocks import ScanError, ask_gemini
from examinations.paper_scan_pdf import NOTE_PROOFREAD, _PagePictures, scan_pdf
from examinations.test_paper_docx import TestEndpoint as _Word, _gemini, _question
from examinations.test_paper_scan_blocks import stored  # noqa: F401

PAGES = [['Test School', 'Q1. Fill in the blanks. (5)', 'The sun rises in the ____.'], ['Q2. Name this picture. [4 marks]']]


def _pdf(pages=PAGES, password=None) -> bytes:
    pdf = FPDF()
    if password:
        pdf.set_encryption(owner_password='owner', user_password=password)
    pdf.set_font('helvetica')
    for lines in pages:
        pdf.add_page()
        for line in lines:
            pdf.cell(text=line, new_x='LMARGIN', new_y='NEXT')
        pdf.set_fill_color(200, 30, 30)
        pdf.rect(50, 100, 60, 60, style='F')
    return bytes(pdf.output())


def _reply(**picture):
    return {'questions': [_question('1', 'Fill in the blanks.', 5), {
        'number': '2', 'title': 'Name this picture.', 'marks': 6,
        'parts': [{'id': 'p', 'kind': 'picture', 'picture': {'label': 'zzz shape', **picture}}]}]}


class TestReader:
    def test_pages_and_text(self):
        paper = reader.read_pdf(_pdf())
        assert list(paper.pages) == [1, 2] and all(p.startswith(b'\xff\xd8') for p in paper.pages.values())
        assert 'Q1. Fill in the blanks. (5)' in paper.lines and reader.first_page_lines(_pdf())[0] == 'Test School'

    def test_a_page_with_urdu_gives_no_text(self):
        assert reader._is_english(['Paper: Math', 'Q1. Add'])
        assert not reader._is_english(['THE FOCUS SCHOOL Paper: Islamiat', 'خالی جگہ پر کریں۔'])
        assert not reader._is_english([])

    @pytest.mark.parametrize('data, message', [
        (b'junk', reader.MSG_BROKEN), (b'%PDF-1.7 junk', reader.MSG_BROKEN), (_pdf(password='x'), reader.MSG_LOCKED),
        (_pdf([[]] * (reader.MAX_PAGES + 1)), reader.MSG_TOO_LONG)])
    def test_bad_files(self, data, message):
        for read in (reader.read_pdf, reader.first_page_lines):
            with pytest.raises(DocxError) as error:
                read(data)
            assert str(error.value) == message


class TestScan:
    def _scan(self, settings, reply, data=None):
        settings.GEMINI_API_KEY = 'test'
        with patch('examinations.paper_scan_blocks.requests.post', return_value=_gemini(reply)) as post:
            return scan_pdf(data or _pdf(), {'school_id': 7}), post

    def test_blocks_marks_and_a_drawing(self, settings, stored):  # noqa: F811
        result, post = self._scan(settings, _reply(page=2, crop=[330, 230, 550, 530]))
        one, two = result['blocks']
        assert (one['label'], one['marks']) == ('1', 5) and 'ends with 4' in two['flag']
        assert two['data']['parts'][0]['picture']['url'] in stored
        assert result['source'] == 'pdf' and result['notes'] == [NOTE_PROOFREAD]
        content = post.call_args.kwargs['json']['contents'][0]['parts']
        assert 'Q2. Name this picture.' in content[0]['text'] and '{"page": 2, "crop": [' in content[0]['text']
        assert [c['text'] for c in content[1:] if 'text' in c] == ['Page 1:', 'Page 2:']

    @pytest.mark.parametrize('picture', [
        {'crop': [330, 230, 550, 530]}, {'page': 9, 'crop': [330, 230, 550, 530]}, {'page': 1, 'crop': [0, 0, 1000, 1000]},
        {'page': 1}, {'page': 1, 'crop': 'x'}, {'page': 1, 'crop': [1, 2]}, {'page': 1, 'crop': [float('nan')] * 4}])
    def test_a_drawing_that_cannot_be_placed_is_left_to_the_teacher(self, settings, stored, picture):  # noqa: F811
        result, _ = self._scan(settings, _reply(**picture))
        assert result['pictures']['cropped'] == 0 and result['pictures']['missing'] == 1 and not stored

    def test_one_page_needs_no_page_number(self, settings, stored):  # noqa: F811
        result, _ = self._scan(settings, _reply(crop=[330, 230, 550, 530]), _pdf(PAGES[:1]))
        assert result['pictures']['cropped'] == 1

    def test_the_crop_is_the_drawing(self):
        pictures, saved = _PagePictures(reader.read_pdf(_pdf()).pages, 7), []
        with patch.object(pictures, '_store', side_effect=lambda jpeg: saved.append(jpeg) or 'https://x/1.jpg'):
            assert pictures.resolve({'page': 1, 'crop': [360, 260, 520, 500]}) == {'url': 'https://x/1.jpg'}
        from PIL import Image
        image = Image.open(io.BytesIO(saved[0]))
        assert image.getpixel((image.width // 2, image.height // 2))[0] > 180


@pytest.mark.django_db
class TestEndpoint:
    _post, _subject, URL = _Word._post, staticmethod(_Word._subject), _Word.URL

    def test_upload(self, api, seed_data, settings, stored):  # noqa: F811
        settings.GEMINI_API_KEY = 'test'
        with patch('examinations.paper_scan_blocks.requests.post', return_value=_gemini(_reply(page=2, crop=[330, 230, 550, 530]))):
            response = self._post(api, seed_data, data=_pdf(), name='Paper.PDF', ai='1')
        assert response.status_code == 201, response.content
        upload = PaperUpload.objects.get(id=response.json()['id'])
        assert upload.status == 'EXTRACTED' and upload.ai_extracted_json['source'] == 'pdf'

    def test_a_locked_file_is_refused_at_once(self, api, seed_data):
        response = self._post(api, seed_data, data=_pdf(password='x'), name='a.pdf')
        assert response.status_code == 400 and response.json()['detail'] == reader.MSG_LOCKED

    def test_a_word_file_holding_a_pdf_is_read_as_word(self, api, seed_data):
        buffer = io.BytesIO()
        from examinations.test_paper_docx import _docx
        source = zipfile.ZipFile(io.BytesIO(_docx()))
        with zipfile.ZipFile(buffer, 'w') as out:
            out.writestr('word/embeddings/a.bin', b'%PDF-1.7')
            for name in source.namelist():
                out.writestr(name, source.read(name))
        with patch('examinations.paper_docx_rules.scan_docx_rules', side_effect=RuntimeError) as docx, \
                patch('examinations.paper_scan_pdf.scan_pdf') as pdf:
            self._post(api, seed_data, data=buffer.getvalue())
        assert docx.called and not pdf.called

    def test_the_class_is_guessed_from_a_pdf(self, api, seed_data):
        data = _pdf([[f"Class: {seed_data['classes'][0].name}"]])
        with patch('examinations.paper_docx_guess.heading_of', return_value='') as heading:
            response = api.post_multipart('/api/examinations/paper-uploads/inspect-docx/', {'file': SimpleUploadedFile('x.pdf', data)},
                                          seed_data['tokens']['admin'], seed_data['SID_A'])
        assert response.status_code == 200 and heading.call_args[0][0] == [f"Class: {seed_data['classes'][0].name}"]

    def _status(self, api, seed_data, response):
        return api.get(f"/api/examinations/paper-uploads/group-status/?group_id={response.json()['group_id']}&total_pages=1",
                       seed_data['tokens']['admin'], seed_data['SID_A']).json()

    def test_english_is_read_without_ai(self, api, seed_data, stored):  # noqa: F811
        with patch('examinations.paper_scan_blocks.requests.post') as post:
            status = self._status(api, seed_data, self._post(api, seed_data, data=_paper(), name='a.pdf'))
        assert not post.called and status['pages'][0]['free'] is True
        assert [b['label'] for b in status['result']['blocks'] if b['type'] == 'custom'] == ['1', '2', '3', '4']

    def test_the_ai_is_never_used_on_its_own_after_a_free_reading(self, api, seed_data):
        data = _pdf([['A letter to the parents with no question in it, only words and more words.']])
        with patch('examinations.paper_scan_blocks.requests.post') as post:
            page = self._status(api, seed_data, self._post(api, seed_data, data=data, name='a.pdf'))['pages'][0]
        assert not post.called and page['status'] == 'FAILED' and page['free'] is True

    @pytest.mark.parametrize('extra, free', [({}, False), ({'ai': '1'}, True)])
    def test_the_ai_reads_the_rest(self, api, seed_data, settings, extra, free):
        settings.GEMINI_API_KEY = 'test'
        with patch('examinations.paper_pdf_rules.is_free', return_value=free), \
                patch('examinations.paper_pdf_rules.scan_pdf_rules') as rules, \
                patch('examinations.paper_scan_pdf.scan_pdf', side_effect=ScanError('No credit.')) as ai:
            page = self._status(api, seed_data, self._post(api, seed_data, data=_pdf(), name='a.pdf', **extra))['pages'][0]
        assert ai.called and not rules.called and page['free'] is False and page['error_message'] == 'No credit.'


@pytest.mark.django_db
class TestNoCredit:
    _post, _subject, URL = _Word._post, staticmethod(_Word._subject), _Word.URL
    STATUS = '/api/examinations/paper-uploads/ai-status/'

    @pytest.fixture(autouse=True)
    def _clean(self, settings):
        settings.GEMINI_API_KEY = 'test'
        cache.delete(ai_status.KEY)
        yield
        cache.delete(ai_status.KEY)

    @pytest.mark.parametrize('code, available', [(401, False), (402, False), (403, False), (429, True), (500, True)])
    def test_only_a_refusal_turns_it_off(self, code, available):
        answer = MagicMock(ok=False, status_code=code, text='{}')
        answer.json.return_value = {'error': {'message': 'no'}}
        with patch('examinations.paper_scan_blocks.requests.post', return_value=answer), \
                patch('examinations.paper_scan_blocks.time.sleep'), pytest.raises(ScanError):
            ask_gemini([{'text': 'x'}])
        assert ai_status.is_available() is available

    def test_a_success_turns_it_on(self):
        ai_status.note(402)
        with patch('examinations.paper_scan_blocks.requests.post', return_value=_gemini({})):
            ask_gemini([{'text': 'x'}])
        assert ai_status.is_available()

    def test_no_key_is_off(self, settings):
        settings.GEMINI_API_KEY = ''
        assert not ai_status.is_available()

    @pytest.mark.parametrize('extra, free, message', [
        ({'ai': '1'}, True, ai_status.MSG_OFF), ({}, False, ai_status.MSG_OFF_NEEDED)])
    def test_a_file_that_needs_ai_is_refused(self, api, seed_data, extra, free, message):
        ai_status.note(402)
        before = PaperUpload.objects.count()
        with patch('examinations.paper_pdf_rules.is_free', return_value=free):
            response = self._post(api, seed_data, data=_pdf(), name='a.pdf', **extra)
        assert response.status_code == 400 and response.json()['detail'] == message and PaperUpload.objects.count() == before

    def test_free_files_still_work(self, api, seed_data, stored):  # noqa: F811
        ai_status.note(402)
        for name, data in (('a.pdf', _paper()), ('a.docx', None)):
            assert self._post(api, seed_data, data=data, name=name).status_code == 201

    def test_check_now_is_for_the_super_admin(self, api, seed_data):
        ai_status.note(402)
        admin, school = seed_data['tokens']['admin'], seed_data['SID_A']
        assert api.get(self.STATUS, admin, school).json()['available'] is False
        with patch('examinations.paper_ai_status.requests.post') as post:
            assert api.post(self.STATUS, {}, admin, school).status_code == 403 and not post.called
            from users.models import User
            User.objects.filter(id=seed_data['users']['admin'].id).update(role='SUPER_ADMIN', is_superuser=True)
            post.return_value.status_code = 402
            assert api.post(self.STATUS, {}, admin, school).json()['available'] is False
            post.return_value.status_code = 200
            assert api.post(self.STATUS, {}, admin, school).json() == {'available': True, 'detail': 'AI reading is working.'}


def _paper() -> bytes:
    """An English paper as teachers make them: blanks and boxes are drawn, marks stand alone at the right edge."""
    pdf = FPDF(unit='pt', format=(595, 842))
    pdf.set_font('helvetica', size=12)

    def page(*lines):
        pdf.add_page()
        for x, y, text in lines:
            pdf.text(x, y, text)
        pdf.text(250, 825, f'Test School Page {pdf.page_no()} of 2')

    page((200, 40, 'TEST SCHOOL'), (40, 60, 'Name:'),
         (40, 100, 'Q1. Fill in the blanks.'), (545, 100, '5'),
         (50, 120, '1. The sun rises in the'), (270, 120, 'every day.'), (50, 140, '2. Grass is'),
         (40, 180, 'Q2. Choose the correct answer.'), (535, 180, '(5)'),
         (50, 200, '1. It shines at night.'), (60, 220, '(1) Moon'), (160, 220, '(2) Wind'),
         (50, 240, '2. It blows.'), (60, 260, '(1) Moon'), (160, 260, '(2) Wind'),
         (40, 300, 'Q3. Write true or false.   (2)'), (50, 320, '1. Fire is cold.'), (50, 345, '2. Ice is cold.'))
    for x0, x1, y in ((80, 230, 60), (176, 265, 121), (120, 260, 141), (40, 172, 103)):
        pdf.line(x0, y, x1, y)
    for y in (308, 333):
        pdf.rect(500, y, 30, 15)
    page((40, 60, 'Q4. Match the words.'), (535, 60, '(8)'), (60, 92, 'cat'), (200, 92, 'kitten'), (60, 122, 'dog'), (200, 122, 'puppy'))
    for x in (40, 180, 320):
        pdf.line(x, 75, x, 135)
    for y in (75, 105, 135):
        pdf.line(40, y, 320, y)
    return bytes(pdf.output())


class TestWithoutAI:
    def test_what_is_free(self):
        assert rules.is_free(_paper())
        for facts in ([('', 0.9)], [('a' * 200, 0.0), ('خالی جگہ', 0.0)], [('a' * 200, 0.0), ('Q2', 0.8)], [('(cid:3)' * 30, 0.0)], []):
            with patch.object(rules, 'page_facts', return_value=facts):
                assert not rules.is_free(b'')

    def test_lines(self):
        lines = rules.read_pdf_lines(_paper()).lines
        assert 'Q1. Fill in the blanks.   (5)' in lines
        assert '1. The sun rises in the ____ every day.' in lines and '2. Grass is ____' in lines
        assert '1. Fire is cold.   (   )' in lines
        assert lines[-4:] == ['<table>', '| cat | kitten |', '| dog | puppy |', '</table>']
        assert not any('Page' in line for line in lines)

    def test_questions(self, stored):  # noqa: F811
        result = rules.scan_pdf_rules(_paper(), {'school_id': 7})
        questions = [b for b in result['blocks'] if b['type'] == 'custom']
        assert [(b['label'], b['marks']) for b in questions] == [('1', 5), ('2', 5), ('3', 2), ('4', 8)]
        assert (result['source'], result['provider'], result['notes'][0]) == ('pdf', 'rules', rules.NOTE_FREE)
        kinds = [p['kind'] for p in questions[1]['data']['parts'][0]['template']]
        assert kinds == ['text', 'options'] and len(questions[1]['data']['parts'][0]['items']) == 2

    def test_a_title_repeated_on_two_pages_is_not_a_footer(self):
        pdf = FPDF(unit='pt', format=(595, 842))
        pdf.set_font('helvetica', size=12)
        for n in (1, 2):
            pdf.add_page()
            pdf.text(40, 30, f'Q{n}. Solve the following. (2)')
            pdf.text(50, 60, 'a. Add five and six and seven and eight')
        assert [line for line in rules.read_pdf_lines(bytes(pdf.output())).lines if line.startswith('Q')] == [
            'Q1. Solve the following. (2)', 'Q2. Solve the following. (2)']

    def test_a_picture_is_cut_from_the_page(self):
        from PIL import Image
        pdf = FPDF(unit='pt', format=(595, 842))
        pdf.set_font('helvetica', size=12)
        pdf.add_page()
        pdf.text(40, 60, 'Q1. Name this picture. (2)')
        pdf.image(Image.new('RGB', (50, 50), (200, 30, 30)), 200, 100, 100, 100)
        paper = rules.read_pdf_lines(bytes(pdf.output()))
        assert paper.lines[-1] == '[pic 1]'
        picture = Image.open(io.BytesIO(paper.pictures[1])).convert('RGB')
        assert picture.getpixel((picture.width // 2, picture.height // 2))[0] > 180

    def test_a_file_that_breaks_the_reader_gets_a_message(self):
        with patch('pdfplumber.open', side_effect=ValueError), pytest.raises(ScanError):
            rules.read_pdf_lines(_paper())


def test_j1_is_junior_1():
    assert plain('Class: J1') == plain('Junior 1')
