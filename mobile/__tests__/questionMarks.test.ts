import * as losing from '../services/questionMarks';
import { buildMarkRows, isDirty, setAbsent, type MarkRow } from '../services/marksEntry';
import {
  questionMarksPayload, questionName, questionState, rowsLosingQuestionMarks, savedByQuestion, savedByTotal, setQuestionMark,
  unsavedQuestionRows, type MarkingQuestion,
} from '../services/questionMarks';
import { marksCheck, scanMarkFromText, wordFileProblem } from '../services/blockPaper';

const scheme: MarkingQuestion[] = [{ key: 'a', label: '1', title: 'Blanks', max: 5 }, { key: 'b', label: '2(a)', title: '', max: 10 }];
const row = (studentId: number, extra: Partial<MarkRow> = {}): MarkRow => ({ studentId, name: `S${studentId}`, roll: '', marks: '', isAbsent: false, remarks: '', ...extra });

describe('marks by question', () => {
  it('adds up, counts 0 as a mark and refuses a mark over the maximum', () => {
    expect(questionState(row(1, { questions: { a: '0', b: '7.5' } }), scheme)).toEqual({ sum: 7.5, left: 0, complete: true, invalid: false });
    expect(questionState(row(1, { questions: { a: '2' } }), scheme)).toMatchObject({ left: 1, complete: false });
    expect(questionState(row(1, { questions: { a: '6', b: '1' } }), scheme)).toMatchObject({ invalid: true, complete: false });
    expect([questionName(scheme[1]), questionName({ label: 'Oral' })]).toEqual(['Q2(a)', 'Oral']);
  });

  it('loads saved question marks; typing and clearing a box is no change; absent clears them', () => {
    const rows = buildMarkRows([{ id: 1, name: 'Ali' }], [{ student: 1, marks_obtained: '9.00', question_marks: { a: 4, b: 5 }, is_absent: false }]);
    expect(rows[0].questions).toEqual({ a: '4', b: '5' });
    expect(isDirty(setQuestionMark([row(1)], 1, 'a', ''), [row(1)])).toBe(false);
    expect(isDirty(setQuestionMark(rows, 1, 'a', '3'), rows)).toBe(true);
    expect(setAbsent(rows, 1, true)[0]).toMatchObject({ marks: '', questions: undefined });
  });

  it('sends only changed rows without wrong marks, and leaves blanks out', () => {
    const base = [row(1), row(2), row(3), row(4, { questions: { a: '1', b: '1' } }), row(5)];
    const rows = [row(1), row(2, { questions: { a: '0', b: '' }, remarks: 'ok' }), row(3, { isAbsent: true }), base[3], row(5, { questions: { a: '99' } })];
    const sent = unsavedQuestionRows(rows, base, scheme);
    expect(questionMarksPayload(7, sent, scheme)).toEqual({ exam_subject_id: 7, marks: [
      { student_id: 2, is_absent: false, remarks: 'ok', question_marks: { a: 0 } },
      { student_id: 3, is_absent: true, remarks: '', marks_obtained: null },
      { student_id: 4, is_absent: false, remarks: '', question_marks: { a: 1, b: 1 } },
    ] });
  });

  it('knows the total after a save, as the server works it out', () => {
    const base = row(1, { marks: '9.00', questions: { a: '4', b: '5' } });
    expect(savedByQuestion({ ...base, questions: { a: '5', b: '5' } }, base, scheme).marks).toBe('10');
    expect(savedByQuestion({ ...base, questions: { a: '5', b: '' } }, base, scheme).marks).toBe('9.00');
    expect(savedByQuestion({ ...base, questions: { a: '', b: '' } }, base, scheme).marks).toBe('');
    expect(savedByQuestion(row(1, { marks: '9', questions: {} }), row(1, { marks: '9' }), scheme).marks).toBe('9');
  });

  it('knows whose question marks a total removes', () => {
    const base = [1, 2, 3].map((id) => row(id, { marks: '9.00', questions: { a: '4', b: '5' } }));
    const rows = [{ ...base[0], marks: '9' }, { ...base[1], marks: '8' }, { ...base[2], marks: '', isAbsent: true }];
    expect(rowsLosingQuestionMarks(rows, base).map((r) => r.studentId)).toEqual([2, 3]);
    expect(rows.map((r, i) => !!savedByTotal(r, base[i]).questions)).toEqual([true, false, false]);
  });
});

describe('Word paper review', () => {
  it('checks the file, the marks typed and the exam total', () => {
    expect(wordFileProblem('Maths.DOCX', 1000)).toBeNull();
    expect(wordFileProblem('Maths.pdf', 1000)).toBeNull();
    expect(wordFileProblem('Maths.doc', 1000)).toContain('.docx');
    expect(wordFileProblem('Maths.docx', 11 * 1024 * 1024)).toContain('too big');
    expect(['2.5', '', 'x', '-1'].map(scanMarkFromText)).toEqual([2.5, null, null, null]);
    expect(marksCheck(45, 50, true, 'exam')).toEqual({ ok: false, text: 'The questions add up to 45 marks; the exam says 50. Check the marks above.' });
    expect(marksCheck(50, 50, true, 'exam')?.ok).toBe(true);
  });
});

describe('changing a total that came from questions', () => {
  const r = (studentId: number, name: string, marks: string, extra: object = {}) =>
    ({ studentId, name, roll: '', marks, isAbsent: false, remarks: '', questions: { a: '1' }, ...extra });
  const was = [r(1, 'Ali', '48.50'), r(2, 'Sara', '46')];
  const now = [r(1, 'Ali', '49', { remarks: 'ok' }), r(2, 'Sara', '', { isAbsent: true, questions: undefined })];
  it('shows the old and new totals, and that a decimal is fine', () => {
    const text = losing.losingMessage(now, was);
    expect(text).toContain('Ali: 48.5 → 49\nSara: 46 → absent');
    expect(text).toContain('48.5 is fine as a total');
    expect(losing.losingMessage([now[1]], was)).not.toContain('round');
    expect(losing.questionHint(was[0])).toBe('By question: 48.5');
  });
  it('keeping the question marks brings back the saved row, with the remark just typed', () => {
    expect(losing.keepQuestionMarks([...now, r(3, 'Zed', '5')], now, was)).toEqual([{ ...was[0], remarks: 'ok' }, was[1], r(3, 'Zed', '5')]);
  });
});
