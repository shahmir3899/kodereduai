// Pure logic for creating and editing exams; port of the rules in backend/examinations/serializers.py
// (ExamCreateSerializer) and the Exams page. Admin and principal only. A one-class exam is for
// the chosen section when its class is split into several, else for the whole class.

export const EXAM_STATUSES = [
  { value: 'SCHEDULED', label: 'Scheduled' }, { value: 'IN_PROGRESS', label: 'In progress' }, { value: 'MARKS_ENTRY', label: 'Marks entry' },
  { value: 'COMPLETED', label: 'Completed' }, { value: 'PUBLISHED', label: 'Published' },
] as const;

export function statusTone(status: string): 'neutral' | 'info' | 'warning' | 'success' {
  return status === 'SCHEDULED' ? 'neutral' : status === 'IN_PROGRESS' ? 'info' : status === 'MARKS_ENTRY' ? 'warning' : 'success';
}

// The Edit sheet's choices. PUBLISHED (results announced) is reached only with Announce results, which
// checks the marks and notifies parents; the server refuses it through an edit.
export const EDITABLE_STATUSES = EXAM_STATUSES.filter((s) => s.value !== 'PUBLISHED');

// Two separate switches, named the way the web names them: the date sheet being visible
// (schedule_published_at) and the results being announced (status PUBLISHED). The phone used to show
// only `status` as "Scheduled"/"Published", which read as the opposite of the web's "Schedule: Published".
type PillTone = 'neutral' | 'info' | 'warning' | 'success';
export function resultsPill(e: Pick<ExamRow, 'status'>): { label: string; tone: PillTone } {
  return e.status === 'PUBLISHED' ? { label: 'Results announced', tone: 'success' } : { label: 'Results pending', tone: 'neutral' };
}
export function datesPill(e: Pick<ExamRow, 'schedule_published_at'>): { label: string; tone: PillTone } {
  return e.schedule_published_at ? { label: 'Dates published', tone: 'info' } : { label: 'Dates hidden', tone: 'neutral' };
}
// The in-between working statuses, shown as small text (Scheduled and Published are covered by the pills).
export function workingStatusText(e: Pick<ExamRow, 'status'>): string | null {
  return e.status === 'IN_PROGRESS' ? 'In progress' : e.status === 'MARKS_ENTRY' ? 'Marks entry' : e.status === 'COMPLETED' ? 'Completed' : null;
}

export interface ExamRow {
  id: number;
  name: string;
  academic_year: number;
  term?: number | null;
  term_name?: string | null;
  exam_type: number;
  exam_type_name?: string;
  is_test?: boolean;
  class_obj: number;
  session_class?: number | null;
  class_name?: string;
  exam_group_name?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  status: string;
  schedule_published_at?: string | null;
  exam_group?: number | null;
  subjects_count?: number;
  marks_entered_count?: number;
  marks_expected_count?: number;
  marks_entry_complete?: boolean;
  fail_threshold_subjects: number;
  // False for an exam that was deleted (the server only switches it off).
  is_active?: boolean;
}

export interface ExamForm {
  name: string;
  examType: number | null;
  classObj: number | null;
  // The section, when the class is split into several; null = the whole class.
  sessionClass: number | null;
  term: number | null;
  start: string;
  end: string;
  status: string;
  failThreshold: string;
}

export const emptyExamForm = (): ExamForm => ({ name: '', examType: null, classObj: null, sessionClass: null, term: null, start: '', end: '', status: 'SCHEDULED', failThreshold: '3' });

export const examToForm = (e: ExamRow): ExamForm => ({
  name: e.name, examType: e.exam_type, classObj: e.class_obj, sessionClass: e.session_class ?? null, term: e.term ?? null, start: e.start_date ?? '', end: e.end_date ?? '',
  status: e.status, failThreshold: String(e.fail_threshold_subjects),
});

// Marks progress as a short phrase, for example "12 of 40 marks entered".
export function marksProgress(e: Pick<ExamRow, 'marks_entered_count' | 'marks_expected_count' | 'subjects_count'>): string {
  const expected = e.marks_expected_count ?? 0;
  if (expected <= 0) return e.subjects_count ? `${e.subjects_count} subjects` : 'No subjects yet';
  return `${e.marks_entered_count ?? 0} of ${expected} marks entered`;
}

export function validateExam(f: ExamForm): string | null {
  if (!f.name.trim()) return 'Enter the exam name.';
  if (!f.examType) return 'Choose the exam type.';
  if (!f.classObj) return 'Choose the class.';
  if (f.start && f.end && f.end < f.start) return 'The end date must be on or after the start date.';
  if (!/^\d+$/.test(f.failThreshold.trim()) || Number(f.failThreshold) < 1) return 'Enter how many failed subjects fail the exam (1 or more).';
  return null;
}

export function buildExamPayload(f: ExamForm, academicYearId: number, creating: boolean) {
  return {
    name: f.name.trim(),
    exam_type: f.examType,
    term: f.term,
    start_date: f.start || null,
    end_date: f.end || null,
    status: f.status,
    fail_threshold_subjects: Number(f.failThreshold),
    // Class and year are fixed once an exam exists (marks hang off them).
    ...(creating ? { class_obj: f.classObj, session_class: f.sessionClass, academic_year: academicYearId } : {}),
  };
}

export function populateText(r: { added_count?: number; total_count?: number } | undefined): string {
  const added = r?.added_count ?? 0;
  const total = r?.total_count ?? 0;
  if (total === 0) return 'No subjects are assigned to this class yet, so the exam has none. Assign subjects to the class on the web, then use Sync subjects.';
  return added > 0 ? `${added} subject${added === 1 ? '' : 's'} added (${total} in total).` : `Subjects are up to date (${total}).`;
}

// ─── Removed exams and shortcuts ────────────────────────────────────────────────────────────

// The list filter: a status, or Removed (an exam that was deleted; the server only switches it off).
export const EXAM_FILTERS = [
  { value: '', label: 'All' }, { value: 'SCHEDULED', label: 'Upcoming' }, { value: 'MARKS_ENTRY', label: 'Marks' },
  { value: 'DATES', label: 'Dates published' }, { value: 'PUBLISHED', label: 'Results out' }, { value: 'REMOVED', label: 'Removed' },
];

export function examListParams(filter: string): Record<string, unknown> {
  if (filter === 'REMOVED') return { is_active: false };
  if (filter === 'DATES') return { schedule_published: true };
  // A finished exam stays SCHEDULED until its results are announced, so Upcoming also asks for the date.
  if (filter === 'SCHEDULED') return { status: filter, upcoming: true };
  return filter ? { status: filter } : {};
}

// ─── Tests (exams outside any group) ────────────────────────────────────────────────────────

// What a test card offers, mirroring the web's Tests tab. Announcing needs every mark in (the server
// refuses otherwise), so the button says why it is off instead of failing after the tap.
export function testActions(e: Pick<ExamRow, 'status' | 'schedule_published_at' | 'marks_entry_complete' | 'subjects_count' | 'is_active'>) {
  const removed = e.is_active === false;
  const announced = e.status === 'PUBLISHED';
  return {
    schedule: removed ? null : (e.schedule_published_at ? 'hide' as const : 'publish' as const),
    results: removed ? null : (announced ? 'withdraw' as const : 'announce' as const),
    canAnnounce: !removed && !announced && !!e.marks_entry_complete,
    noSubjects: !removed && (e.subjects_count ?? 0) === 0,
  };
}

// A test's period follows its subject dates, as on the web's test edit: first to last dated subject.
export function testPeriod(rows: Array<{ exam_date?: string | null }>): { start_date: string; end_date: string } | null {
  const dates = rows.map((r) => r.exam_date).filter((d): d is string => !!d).sort();
  return dates.length ? { start_date: dates[0], end_date: dates[dates.length - 1] } : null;
}

export const reactivatePayload = () => ({ is_active: true });

export const isRemoved = (e: Pick<ExamRow, 'is_active'>) => e.is_active === false;

// Marks entry and Results open with the class, type and exam already chosen. A whole-class exam spans
// every section, so the first section of its class is picked; with no sections, the class itself.
export function examShortcutParams(
  e: Pick<ExamRow, 'id' | 'class_obj' | 'exam_type' | 'session_class'>,
  options: Array<{ id: number; classObj: number | null; isSession: boolean }>,
): { class: string; exam: string; type: string } | null {
  const mine = options.filter((o) => (o.isSession ? o.classObj : o.id) === e.class_obj);
  const target = (e.session_class != null ? mine.find((o) => o.id === e.session_class) : null) ?? mine.find((o) => o.isSession) ?? mine[0];
  return target ? { class: String(target.id), exam: String(e.id), type: String(e.exam_type) } : null;
}

// Reads the shortcut parameters back, ignoring anything that is not a number.
export function parseShortcut(p: { class?: string; exam?: string; type?: string }) {
  const n = (v?: string) => (v && /^\d+$/.test(v) ? Number(v) : null);
  return { classId: n(p.class), examId: n(p.exam), typeId: n(p.type) };
}

// ─── Bulk delete ────────────────────────────────────────────────────────────────────────────

// Deleting several exams or groups removes their subjects and every mark entered, so the phone asks
// for this word to be typed rather than a single tap.
export const BULK_DELETE_WORD = 'DELETE';

export const toggleId = (ids: number[], id: number): number[] => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]);

export const bulkDeleteTyped = (typed: string) => typed.trim().toUpperCase() === BULK_DELETE_WORD;

export function bulkDeleteText(kind: 'exam' | 'group', n: number): string {
  if (kind === 'group') {
    return `${n} exam group${n === 1 ? '' : 's'} will be deleted with every class exam in ${n === 1 ? 'it' : 'them'}, their subjects, dates and all marks entered. This cannot be undone.`;
  }
  return `${n} exam${n === 1 ? '' : 's'} will be deleted with their subjects, dates and all marks entered. This cannot be undone.`;
}

export function bulkDeleteDone(kind: 'exam' | 'group', data: { requested_count?: number; deleted_count?: number } | undefined, asked: number): string {
  const done = data?.deleted_count ?? asked;
  const noun = kind === 'group' ? 'exam group' : 'exam';
  const base = `${done} ${noun}${done === 1 ? '' : 's'} deleted.`;
  return done < asked ? `${base} ${asked - done} could not be found.` : base;
}

// ─── Subjects of one exam ───────────────────────────────────────────────────────────────────

export interface ExamSubjectRow {
  id: number; exam?: number; subject: number; subject_name: string;
  exam_date?: string | null; start_time?: string | null; end_time?: string | null;
  total_marks?: number | string | null; passing_marks?: number | string | null;
}

export interface SubjectMarksForm { total: string; passing: string; date?: string; start?: string; end?: string }

export const DEFAULT_TOTAL_MARKS = '100';
export const DEFAULT_PASSING_MARKS = '33';

export const subjectToForm = (s: Pick<ExamSubjectRow, 'total_marks' | 'passing_marks'> & Partial<Pick<ExamSubjectRow, 'exam_date' | 'start_time' | 'end_time'>>): SubjectMarksForm => ({
  total: s.total_marks != null ? String(Number(s.total_marks)) : DEFAULT_TOTAL_MARKS,
  passing: s.passing_marks != null ? String(Number(s.passing_marks)) : DEFAULT_PASSING_MARKS,
  date: s.exam_date ?? '', start: (s.start_time ?? '').slice(0, 5), end: (s.end_time ?? '').slice(0, 5),
});

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;

// For a test (no date sheet): the subject's date and times are edited with its marks.
export function validateSubjectSchedule(f: SubjectMarksForm): string | null {
  const start = (f.start ?? '').trim(); const end = (f.end ?? '').trim();
  if (start && !TIME.test(start)) return 'Enter the start time as HH:MM, for example 09:00.';
  if (end && !TIME.test(end)) return 'Enter the end time as HH:MM, for example 11:00.';
  if (start && end && end < start) return 'The end time must be after the start time.';
  if ((start || end) && !f.date) return 'Pick the date first.';
  return null;
}

export const subjectSchedulePayload = (f: SubjectMarksForm) => ({
  exam_date: f.date || null, start_time: (f.start ?? '').trim() || null, end_time: (f.end ?? '').trim() || null,
});

const NUMBER = /^\d+(\.\d+)?$/;

export function validateSubjectMarks(f: SubjectMarksForm): string | null {
  if (!NUMBER.test(f.total.trim()) || Number(f.total) <= 0) return 'Enter the total marks (more than 0).';
  if (!NUMBER.test(f.passing.trim())) return 'Enter the passing marks.';
  if (Number(f.passing) > Number(f.total)) return 'The passing marks cannot be more than the total marks.';
  return null;
}

export const subjectMarksPayload = (f: SubjectMarksForm) => ({ total_marks: Number(f.total), passing_marks: Number(f.passing) });

export const newSubjectPayload = (examId: number, subjectId: number, f: SubjectMarksForm) => ({
  exam: examId, subject: subjectId, ...subjectMarksPayload(f),
});

// Class subjects the exam does not have yet (each subject once).
export function missingSubjects<T extends { subject: number }>(classSubjects: T[], have: Array<{ subject: number }>): T[] {
  const taken = new Set(have.map((h) => h.subject));
  const seen = new Set<number>();
  return classSubjects.filter((c) => { if (taken.has(c.subject) || seen.has(c.subject)) return false; seen.add(c.subject); return true; });
}

export const removeSubjectText = (name: string) => `Remove "${name}" from this exam? Any marks already entered for it are deleted too.`;
