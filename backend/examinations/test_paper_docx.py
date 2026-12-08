"""Word paper upload (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md, batch 1). Files are made here; every AI and storage call is
mocked."""
import io
import json
import zipfile
from unittest.mock import MagicMock, patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image

from examinations import paper_docx_reader as reader
from examinations import paper_scan_docx as word
from examinations.models import PaperUpload
from examinations.paper_document import check_document, normalize_document
from examinations.paper_scan_blocks import ScanError
from examinations.paper_scan_parts import build_parts_prompt
from examinations.test_paper_scan_blocks import stored  # noqa: F401


def _png(size=(300, 200)):
    buffer = io.BytesIO()
    Image.new('RGBA', size, (200, 30, 30, 128)).save(buffer, format='PNG')
    buffer.seek(0)
    return buffer


def _docx(build=None) -> bytes:
    document = Document()
    document.add_paragraph('Test School')
    document.add_paragraph('Q1. Fill in the blanks.          (5)')
    document.add_paragraph('The sun rises in the ___________________.', style='List Number')
    document.add_paragraph('The sky is ______________.', style='List Number')
    document.add_paragraph('Q2: Choose the correct answer.\t(5 x 2 = 10)')
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = 'a. red', 'b. blue'
    document.add_paragraph('Q2. Name this picture.   [4 marks]')
    document.add_paragraph().add_run().add_picture(_png())
    if build:
        build(document)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _question(number, title, marks, text='The sun rises in the ___.'):
    return {'number': number, 'title': title, 'marks': marks, 'parts': [
        {'id': 'l', 'kind': 'list', 'template': [{'id': 'q', 'kind': 'blanks'}], 'items': [{'q': {'text': text}}]}]}


REPLY = {'header': {'school_name': 'Test School'}, 'questions': [
    _question('1', 'Q1. Fill in the blanks.', None),
    _question('2', 'Choose the correct answer.', 5),
    {'number': '2', 'title': 'Name this picture.', 'marks': 4,
     'parts': [{'id': 'p', 'kind': 'picture', 'picture': {'pic': 1, 'label': 'a thing'}}]},
]}


def _gemini(payload):
    response = MagicMock(ok=True, status_code=200, text='')
    response.json.return_value = {'candidates': [{'content': {'parts': [{'text': json.dumps(payload)}]}}], 'usageMetadata': {}}
    return response


class TestReader:
    def test_text_numbers_tables_and_pictures(self):
        paper = reader.read_docx(_docx())
        assert '1. The sun rises in the ____.' in paper.lines and '2. The sky is ____.' in paper.lines
        at = paper.lines.index('<table>')
        assert paper.lines[at + 1] == '| a. red | b. blue |'
        assert paper.lines[-1] == '[pic 1]' and len(paper.pictures) == 1
        assert reader.picture_jpeg(paper.pictures[1], 100)[:2] == b'\xff\xd8'

    def test_deleted_and_hidden_text_is_left_out_and_equations_become_latex(self):
        def build(document):
            p = document.add_paragraph('Shown ')
            p.add_run('hidden').font.hidden = True
            deleted = OxmlElement('w:del')
            run = OxmlElement('w:r')
            text = OxmlElement('w:delText')
            text.text = 'gone'
            run.append(text)
            deleted.append(run)
            p._p.append(deleted)
            m = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
            p._p.append(parse_xml(f'<m:oMath {m}><m:f><m:num><m:r><m:t>3</m:t></m:r></m:num>'
                                  '<m:den><m:r><m:t>4</m:t></m:r></m:den></m:f></m:oMath>'))
        assert reader.read_docx(_docx(build)).lines[-1] == r'Shown $\frac{3}{4}$'

    def test_text_boxes_and_nested_tables(self):
        def build(document):
            cell = document.add_table(rows=1, cols=1).cell(0, 0)
            cell.text = 'Outer'
            cell.add_table(rows=1, cols=2).cell(0, 0).text = 'inner'
            p = document.add_paragraph('Look')
            p.add_run()._r.append(parse_xml(
                f'<w:pict {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml"><v:shape><v:textbox><w:txbxContent>'
                '<w:p><w:r><w:t>In a box</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict>'))
        lines = reader.read_docx(_docx(build)).lines
        assert any('Outer' in line and 'inner' in line for line in lines)
        assert lines[-2:] == ['Look', '[box: In a box]']

    @pytest.mark.parametrize('data, message', [
        (b'not a zip', reader.MSG_NOT_DOCX),
        (b'\xd0\xcf\x11\xe0old .doc file', reader.MSG_NOT_DOCX),
        (b'x' * (reader.MAX_FILE_BYTES + 1), reader.MSG_TOO_BIG),
    ], ids=['junk', 'old doc', 'too big'])
    def test_files_that_are_refused(self, data, message):
        with pytest.raises(reader.DocxError) as error:
            reader.read_docx(data)
        assert str(error.value) == message

    def _zip(self, xml):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('word/document.xml', xml)
        return buffer.getvalue()

    def test_a_zip_bomb_is_refused_before_it_is_unpacked(self):
        with pytest.raises(reader.DocxError) as error:
            reader.read_docx(self._zip(b' ' * (reader.MAX_UNPACKED_BYTES + 1)))
        assert str(error.value) == reader.MSG_TOO_BIG

    def test_xml_entities_never_read_a_file(self, tmp_path):
        secret = tmp_path / 'secret.txt'
        secret.write_text('TOPSECRET')
        xml = (f'<!DOCTYPE w [<!ENTITY x SYSTEM "{secret.as_uri()}">]><w:document {nsdecls("w")}><w:body><w:p><w:r>'
               '<w:t>A paper with enough words in it &x;</w:t></w:r></w:p></w:body></w:document>')
        try:
            assert 'TOPSECRET' not in reader.read_docx(self._zip(xml)).text
        except reader.DocxError:
            pass

    def test_a_file_with_no_text(self):
        document = Document()
        document.add_paragraph().add_run().add_picture(_png())
        buffer = io.BytesIO()
        document.save(buffer)
        with pytest.raises(reader.DocxError) as error:
            reader.read_docx(buffer.getvalue())
        assert str(error.value) == reader.MSG_EMPTY


class TestPrintedMarks:
    @pytest.mark.parametrize('line, marks', [
        ('Q1. Fill in the blanks.    (5)', 5), ('Q2 Solve (  7 )', 7), ('Q3 Write [4 marks]', 4), ('Q4 (5x2=10)', 10),
        ('Q5 Do these (5 x 2)', 10), ('Q6 Answer   /15', 15), ('سوال نمبر 2: خالی جگہ پر کریں۔   (۵)', 5),
        ('Q7 What is 4 + 5?', None), ('Q8 Work out 24 / 6', 6), ('Q9 Tick (a, an)', None), ('Q10 Solve 2.5 marks', 2.5),
    ])
    def test_marks_at_the_end_of_a_line(self, line, marks):
        assert reader.printed_marks(line) == marks

    def test_question_lines(self):
        found = reader.printed_questions(['Q1: One (5)', 'a. part', 'سوال نمبر 2: دو (3)', 'Question No. 3(a) Three', 'Quick test 4'])
        assert [(q['label'], q['marks']) for q in found] == [('1', 5), ('2', 3), ('3(a)', None)]


class TestScan:
    def _scan(self, settings, reply=REPLY, data=None):
        settings.GEMINI_API_KEY = 'test'
        with patch('examinations.paper_scan_blocks.requests.post', return_value=_gemini(reply)) as post:
            return word.scan_docx(data or _docx(), {'school_id': 7, 'class_name': 'Class 4'}), post

    def test_blocks_marks_numbers_and_flags(self, settings, stored):  # noqa: F811
        result, post = self._scan(settings)
        one, two, three = result['blocks']
        assert one['title'] == 'Fill in the blanks.' and one['marks'] == 5 and 'flag' not in one
        assert two['marks'] == 5 and 'ends with 10' in two['flag']
        # The paper prints Q2 twice: both keep the number on the child's sheet.
        assert [b['label'] for b in result['blocks']] == ['1', '2', '2']
        assert three['data']['parts'][0]['picture']['url'] in stored
        assert result['source'] == 'docx' and result['notes'] == []
        content = post.call_args.kwargs['json']['contents'][0]['parts']
        assert 'Class: Class 4' in content[0]['text'] and 'Q2. Name this picture.' in content[0]['text']
        assert content[1]['text'] == '[pic 1]:' and 'inline_data' in content[2]

    def test_a_question_the_ai_missed_is_named(self, settings, stored):  # noqa: F811
        result, _ = self._scan(settings, {'questions': REPLY['questions'][:2]})
        assert len(result['notes']) == 1 and 'Name this picture' in result['notes'][0]

    def test_a_question_not_read_keeps_its_place_and_marks(self):
        """A heading with marks, and a question the AI left out, both stay in the paper as questions to finish."""
        blocks = [{'type': 'custom', 'title': 'One', 'label': '1', 'marks': 5}, {'type': 'section_heading', 'title': 'Table : Oral'}]
        printed = reader.printed_questions(['Q1. One (5)', r'Q2. Write $\frac{1}{2}$ in words [pic 3] (3)', 'Q3. Table : Oral (2)'])
        assert word.check_marks(blocks, printed) == []
        assert [(b['type'], b['label'], b['marks']) for b in blocks] == [('custom', '1', 5), ('custom', '2', 3), ('custom', '3', 2)]
        assert blocks[1]['title'] == 'Write 1/2 in words' and 'add the rest' in blocks[1]['flag']
        assert check_document({'blocks': normalize_document({'blocks': blocks[1:]})['blocks']}) == []

    def test_a_plain_heading_stays_a_heading(self):
        blocks = [{'type': 'section_heading', 'title': 'Section A'}]
        word.check_marks(blocks, reader.printed_questions(['Q1. Fill in the blanks (5)']))
        assert 'section_heading' in [b['type'] for b in blocks]

    def test_no_marks_printed_is_flagged(self):
        blocks = [{'type': 'custom', 'title': 'Draw a house'}]
        assert word.check_marks(blocks, []) == [] and 'No marks' in blocks[0]['flag']

    def test_a_reply_with_no_questions(self, settings, stored):  # noqa: F811
        with pytest.raises(ScanError, match='No questions'):
            self._scan(settings, {'questions': []})

    def test_a_raw_tab_in_the_reply_is_read(self, settings, stored):  # noqa: F811
        """Gemini copied a Word tab into its JSON as it was, and the whole paper was refused (2026-12-07)."""
        answer = MagicMock(ok=True, status_code=200)
        text = json.dumps({'questions': [{**REPLY['questions'][0], 'title': 'Fill in the~blanks.'}]}).replace('~', '	')
        answer.json.return_value = {'candidates': [{'content': {'parts': [{'text': text}]}}]}
        settings.GEMINI_API_KEY = 'test'
        with patch('examinations.paper_scan_blocks.requests.post', return_value=answer):
            result = word.scan_docx(_docx(), {'school_id': 7})
        assert result['blocks'][0]['title'].split() == ['Fill', 'in', 'the', 'blanks.']

    def test_the_photo_prompt_does_not_mention_word(self):
        photo, file = build_parts_prompt({}), build_parts_prompt({}, word_text='Q1 Hello')
        assert '"crop": [ymin' in photo and '{"title", "marks"' in photo and 'Word file' not in photo
        pictures = file.split('Pictures. Wherever')[1].split('- a picture the app draws')[0]
        assert 'printed on the photo' not in pictures and 'inside that picture' in pictures
        assert '{"number", "title"' in file and file.endswith('Q1 Hello')

    def test_saving_keeps_the_printed_number_and_drops_the_flag(self):
        block = {'id': 'a', 'type': 'custom', 'title': 'T', 'marks': 2, 'label': ' 3(a) ', 'flag': 'x', 'data': {'parts': []}}
        saved = normalize_document({'blocks': [block]})['blocks'][0]
        assert saved['label'] == '3(a)' and 'flag' not in saved


def _two_colours():
    """Left half red, right half blue."""
    image = Image.new('RGB', (400, 200), 'red')
    image.paste('blue', (200, 0, 400, 200))
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    buffer.seek(0)
    return buffer


def _centre(data):
    image = Image.open(io.BytesIO(data)).convert('RGB')
    return image.size, image.getpixel((image.width // 2, image.height // 2))


class TestCroppedPictures:
    """Branch 1 papers, 2026-12-08: a screenshot cropped in Word was imported whole."""

    @staticmethod
    def _add(document, **edges):
        run = document.add_paragraph().add_run()
        run.add_picture(_two_colours())
        blip = next(e for e in run._r.iter() if str(e.tag).endswith('}blip'))
        if edges:
            rect = parse_xml('<a:srcRect xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                             + ' '.join(f'{k}="{v}"' for k, v in edges.items()) + '/>')
            blip.addnext(rect)

    def test_the_crop_is_applied_and_two_crops_are_two_pictures(self):
        def build(document):
            self._add(document, l=50000)
            self._add(document, r=50000)
            self._add(document, l=50000)
        paper = reader.read_docx(_docx(build))
        assert paper.lines[-3:] == ['[pic 2]', '[pic 3]', '[pic 2]']
        assert _centre(paper.pictures[2]) == ((200, 200), (0, 0, 255))
        assert _centre(paper.pictures[3]) == ((200, 200), (255, 0, 0))

    @pytest.mark.parametrize('edges', [{'l': -5000}, {'l': 60000, 'r': 60000}, {'l': 'junk'}])
    def test_an_odd_crop_leaves_the_picture_whole(self, edges):
        paper = reader.read_docx(_docx(lambda document: self._add(document, **edges)))
        assert _centre(paper.pictures[2])[0] == (400, 200)

    def test_one_drawing_of_a_sheet(self, stored):  # noqa: F811
        pictures = word._WordPictures({1: _two_colours().getvalue()}, 7)
        right = pictures.resolve({'pic': 1, 'crop': [0, 500, 1000, 1000]})
        whole = pictures.resolve({'pic': 1})
        assert right != whole and right == pictures.resolve({'pic': 1, 'crop': [0, 500, 1000, 1000]})
        (width, _height), (red, _g, blue) = _centre(stored[right['url']])
        assert width == 200 and blue > 200 and red < 60

    @pytest.mark.parametrize('box', [[0, 0, 0, 0], ['a', 0, 1, 1], [1, 2], 'x'])
    def test_a_bad_box_gives_the_whole_picture(self, stored, box):  # noqa: F811
        pictures = word._WordPictures({1: _two_colours().getvalue()}, 7)
        assert pictures.resolve({'pic': 1, 'crop': box}) == pictures.resolve({'pic': 1})


class TestOralAndEmpty:
    def test_an_oral_line_is_a_question_with_its_marks_and_nothing_to_write_on(self):
        blocks = [{'id': 'h', 'type': 'section_heading', 'title': 'ناظرہ: زبانی'}]
        word.oral_questions(blocks, ['سوال نمبر 1: کچھ (5)', 'ناظرہ: زبانی   (5)'])
        assert blocks[0]['type'] == 'custom' and blocks[0]['marks'] == 5 and 'flag' not in blocks[0]
        assert [p['kind'] for p in blocks[0]['data']['parts']] == ['frame']
        assert check_document({'blocks': normalize_document({'blocks': blocks})['blocks']}) == [] and word.fill_notes(blocks) == []

    def test_one_in_a_text_box_keeps_its_number(self):
        blocks = [{'id': 'h', 'type': 'section_heading', 'title': 'Book Reading + Poem'}]
        word.oral_questions(blocks, ['[box: Q10. Book Reading + Poem]'])
        assert blocks[0]['label'] == '10' and 'No marks' in blocks[0]['flag']

    def test_dictation_keeps_its_lines(self):
        assert word._unwritten('املاء لکھیں')['data']['parts'][0]['kind'] == 'writing'

    @pytest.mark.parametrize('blocks', [
        [{'type': 'section_heading', 'title': 'Reading'}, {'type': 'custom', 'title': 'Read and answer'}],
        [{'type': 'section_heading', 'title': 'Part B: Oral'}],
        [{'type': 'section_heading', 'title': 'PART B'}],
    ], ids=['questions under it', 'a part of the paper', 'not oral'])
    def test_a_real_heading_stays(self, blocks):
        word.oral_questions(blocks, ['Reading (20)'])
        assert blocks[0]['type'] == 'section_heading'

    def test_an_empty_part_is_named(self):
        block = {'id': 'a', 'type': 'custom', 'title': 'Pick one', 'label': '4', 'marks': 2, 'data': {'parts': [
            {'id': 'l', 'kind': 'list', 'template': [{'id': 'q', 'kind': 'text'}], 'items': [{'q': {'text': 'Yes'}}, {}]}]}}
        notes = word.fill_notes([{'type': 'section_heading', 'title': 'PART A'}, block])
        assert len(notes) == 1 and notes[0].startswith('Question 4 (Pick one)')


@pytest.mark.django_db
class TestEndpoint:
    URL = '/api/examinations/paper-uploads/upload-docx/'

    def _post(self, api, seed_data, data=None, name='paper.docx', token='admin', **extra):
        payload = {'file': SimpleUploadedFile(name, data if data is not None else _docx()),
                   'class_obj': seed_data['classes'][0].id, 'subject': extra.pop('subject', None) or self._subject(seed_data).id, **extra}
        return api.post_multipart(self.URL, payload, seed_data['tokens'][token], seed_data['SID_A'])

    @staticmethod
    def _subject(seed_data):
        from academics.models import Subject
        return Subject.objects.get_or_create(school_id=seed_data['SID_A'], code='WORDT', defaults={'name': 'Word Test'})[0]

    def test_upload_then_group_status(self, api, seed_data, settings, stored):  # noqa: F811
        settings.GEMINI_API_KEY = 'test'
        with patch('examinations.paper_scan_blocks.requests.post', return_value=_gemini(REPLY)):
            response = self._post(api, seed_data, ai='1')
        assert response.status_code == 201, response.content
        body = response.json()
        status = api.get(f"/api/examinations/paper-uploads/group-status/?group_id={body['group_id']}&total_pages=1",
                         seed_data['tokens']['admin'], seed_data['SID_A']).json()
        assert status['complete'] and [b['label'] for b in status['result']['blocks']] == ['1', '2', '2']
        assert status['result']['blocks'][1]['flag']

    @pytest.mark.parametrize('ai', [None, '0'])
    def test_without_asking_for_it_the_ai_is_not_used(self, api, seed_data, stored, ai):  # noqa: F811
        with patch('examinations.paper_scan_blocks.requests.post', side_effect=AssertionError('the AI was called')):
            response = self._post(api, seed_data, **({'ai': ai} if ai else {}))
        status = api.get(f"/api/examinations/paper-uploads/group-status/?group_id={response.json()['group_id']}&total_pages=1",
                         seed_data['tokens']['admin'], seed_data['SID_A']).json()
        assert status['complete'] and [b['label'] for b in status['result']['blocks']] == ['1', '2', '2']

    def test_a_failed_read_is_marked_failed(self, api, seed_data):
        with patch('examinations.paper_docx_rules.scan_docx_rules', side_effect=RuntimeError('secret detail')):
            response = self._post(api, seed_data)
        upload = PaperUpload.objects.get(id=response.json()['id'])
        assert upload.status == 'FAILED' and upload.error_message == word.MSG_FAILED

    @pytest.mark.parametrize('name, data', [('paper.doc', None), ('paper.docx', b'junk')])
    def test_wrong_files_are_refused_at_once(self, api, seed_data, name, data):
        response = self._post(api, seed_data, data=data, name=name)
        assert response.status_code == 400 and '.docx' in response.json()['detail']

    def test_another_schools_subject_is_refused(self, api, seed_data):
        from academics.models import Subject
        other = Subject.objects.create(school_id=seed_data['SID_B'], code='WORDB', name='Other school')
        assert self._post(api, seed_data, subject=other.id).status_code == 400
        other.delete()

    def test_a_teacher_without_the_class_is_refused(self, api, seed_data):
        with patch('examinations.views._can_manage_exam_scope', return_value=False):
            assert self._post(api, seed_data, token='teacher').status_code == 403
