// Marks per question (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md), as on the web's questionMarks.js. The server checks the
// same rules (backend/examinations/marking.py). A row's `questions` is {question key: text being typed}.
import { rowChanged, validateMark, type MarkRow } from './marksEntry';

export interface MarkingQuestion { key: string; label: string; title: string; max: number }
export interface MarkingScheme { rows: MarkingQuestion[]; total_marks: number; ready: boolean }

/** Q1, Q2(a), but a row such as "Oral" by its own name. */
export const questionName = ({ label }: { label: string }): string => (/^\p{N}/u.test(label) ? `Q${label}` : label);

const tidy = (n: number) => Math.round(n * 100) / 100;
const textOf = (row: MarkRow, key: string) => (row.questions?.[key] ?? '').trim();

export function questionState(row: MarkRow, scheme: MarkingQuestion[]) {
  let sum = 0;
  let left = 0;
  let invalid = false;
  for (const q of scheme) {
    const text = textOf(row, q.key);
    if (text === '') left += 1;
    else if (validateMark(text, q.max)) invalid = true;
    else sum += Number(text);
  }
  return { sum: tidy(sum), left, complete: scheme.length > 0 && left === 0 && !invalid, invalid };
}

export function setQuestionMark(rows: MarkRow[], studentId: number, key: string, text: string): MarkRow[] {
  return rows.map((r) => (r.studentId === studentId ? { ...r, questions: { ...r.questions, [key]: text } } : r));
}

/** Rows to send: changed ones, and filled ones whose saved total no longer matches. A row with a wrong mark waits. */
export function unsavedQuestionRows(rows: MarkRow[], baseline: MarkRow[], scheme: MarkingQuestion[]): MarkRow[] {
  const was = new Map(baseline.map((r) => [r.studentId, r]));
  return rows.filter((r) => {
    const state = questionState(r, scheme);
    if (!r.isAbsent && state.invalid) return false;
    const base = was.get(r.studentId);
    if (!base || rowChanged(r, base)) return true;
    return !r.isAbsent && state.complete && (base.marks === '' || Number(base.marks) !== state.sum);
  });
}

export function questionMarksPayload(examSubjectId: number, rows: MarkRow[], scheme: MarkingQuestion[]) {
  return {
    exam_subject_id: examSubjectId,
    marks: rows.map((r) => ({
      student_id: r.studentId,
      is_absent: r.isAbsent,
      remarks: r.remarks,
      ...(r.isAbsent ? { marks_obtained: null } : {
        question_marks: Object.fromEntries(scheme.filter((q) => textOf(r, q.key) !== '').map((q) => [q.key, Number(textOf(r, q.key))])),
      }),
    })),
  };
}

/** The row as it stands after its question marks were saved (server total_after): a half-filled row keeps its old total. */
export function savedByQuestion(row: MarkRow, base: MarkRow, scheme: MarkingQuestion[]): MarkRow {
  if (row.isAbsent) return { ...row, marks: '', questions: undefined };
  const state = questionState(row, scheme);
  if (state.complete) return { ...row, marks: String(state.sum) };
  const before = Object.values(base.questions ?? {}).filter((t) => t.trim() !== '');
  const cameFromQuestions = before.length > 0 && base.marks !== '' && tidy(before.reduce((s, t) => s + Number(t), 0)) === Number(base.marks);
  return { ...row, marks: state.left === scheme.length && cameFromQuestions ? '' : base.marks };
}

const sameTotal = (a: string, b: string) => (a.trim() === '') === (b.trim() === '') && Number(a) === Number(b);

/** The row after a Total only save: the server drops its question marks when the total changed. */
export function savedByTotal(row: MarkRow, base: MarkRow): MarkRow {
  return !row.isAbsent && sameTotal(row.marks, base.marks) ? row : { ...row, questions: undefined };
}

/** Students whose question marks a Total only save would remove. */
export function rowsLosingQuestionMarks(rows: MarkRow[], baseline: MarkRow[]): MarkRow[] {
  const was = new Map(baseline.map((r) => [r.studentId, r]));
  return rows.filter((r) => {
    const base = was.get(r.studentId);
    return !!base?.questions && Object.keys(base.questions).length > 0 && (r.isAbsent || !sameTotal(r.marks, base.marks));
  });
}

const short = (text: string) => (text.trim() === '' ? 'no mark' : String(Number(text)));

/** Under a student's Total only box: their marks were given by question. `base` is the row as saved. */
export function questionHint(base: MarkRow | undefined): string {
  if (!base?.questions || Object.keys(base.questions).length === 0) return '';
  return base.marks.trim() === '' ? 'Some questions marked' : `By question: ${short(base.marks)}`;
}

/** What a Total only save is about to delete, with each old and new total. */
export function losingMessage(losing: MarkRow[], baseline: MarkRow[]): string {
  const was = new Map(baseline.map((r) => [r.studentId, r.marks]));
  const old = (r: MarkRow) => was.get(r.studentId) ?? '';
  const list = losing.slice(0, 5).map((r) => `${r.name}: ${short(old(r))} → ${r.isAbsent ? 'absent' : short(r.marks)}`);
  if (losing.length > 5) list.push(`and ${losing.length - 5} more`);
  const decimal = losing.find((r) => old(r).trim() !== '' && !Number.isInteger(Number(old(r))));
  return [
    ...list, '',
    'Their marks for each question will be deleted and cannot be brought back.',
    ...(decimal ? [`You don't need to round: ${short(old(decimal))} is fine as a total.`] : []),
  ].join('\n');
}

/** "Keep question marks": those students as they are saved, though a remark just typed stays. */
export function keepQuestionMarks(rows: MarkRow[], losing: MarkRow[], baseline: MarkRow[]): MarkRow[] {
  const ids = new Set(losing.map((r) => r.studentId));
  const was = new Map(baseline.map((r) => [r.studentId, r]));
  return rows.map((r) => {
    const base = ids.has(r.studentId) ? was.get(r.studentId) : undefined;
    return base ? { ...base, remarks: r.remarks } : r;
  });
}
