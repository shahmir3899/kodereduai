// Exam groups, the date sheet and publishing: port of the web Exams page (DateSheetModal and the
// publish buttons). Pure logic, no React Native imports, so Jest can load it.

export interface GroupExam {
  id: number;
  class_name?: string | null;
  status: string;
  schedule_published_at?: string | null;
  marks_entered_count?: number;
  marks_expected_count?: number;
  marks_entry_complete?: boolean;
}

export interface ExamGroupRow {
  id: number;
  name: string;
  exam_type_name?: string;
  term_name?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  classes_count?: number;
  exam_type_weight?: string | number | null;
  exams?: GroupExam[];
}

export interface Progress { done: number; total: number }

// "Schedule: published for 3 of 8 classes" style progress, as on the web's PublishBadge.
export function groupProgress(exams: GroupExam[] = []): { schedule: Progress; results: Progress } {
  return {
    schedule: { done: exams.filter((e) => !!e.schedule_published_at).length, total: exams.length },
    results: { done: exams.filter((e) => e.status === 'PUBLISHED').length, total: exams.length },
  };
}

export function progressText(label: string, p: Progress, on: string, off: string): string {
  if (p.total === 0) return `${label}: no classes`;
  if (p.done === 0) return `${label}: ${off}`;
  if (p.done === p.total) return `${label}: ${on}`;
  return `${label}: ${on} for ${p.done} of ${p.total} classes`;
}

export type ProgressTone = 'neutral' | 'warning' | 'success';
export const progressTone = (p: Progress): ProgressTone => (p.total === 0 || p.done === 0 ? 'neutral' : p.done === p.total ? 'success' : 'warning');

// Result text for the group-wide actions. Announcing skips classes whose marks are not all entered,
// so the message names them (the server reports them in `skipped`).
export interface PublishReply { published_count?: number; unpublished_count?: number; skipped?: Array<{ class_name?: string | null }> }

export function scheduleReplyText(r: PublishReply, publishing: boolean): string {
  const n = publishing ? r.published_count : r.unpublished_count;
  return `${publishing ? 'Published' : 'Unpublished'} the exam schedule for ${n ?? 'all'} exam(s).`;
}

export function resultsReplyText(r: PublishReply, announcing: boolean): { text: string; partial: boolean } {
  if (!announcing) return { text: `Withdrew results for ${r.unpublished_count ?? 'all'} exam(s).`, partial: false };
  const done = r.published_count ?? 0;
  const skipped = r.skipped ?? [];
  if (skipped.length === 0) return { text: `Announced results for ${done} class(es).`, partial: false };
  const names = skipped.map((s) => s.class_name).filter(Boolean).join(', ');
  return { text: `Announced results for ${done} class(es). Not announced: ${skipped.length} with marks not fully entered${names ? ` (${names})` : ''}.`, partial: true };
}

// A single exam can only be announced once every mark is in (the server refuses otherwise); say so
// before the call instead of after.
export function canAnnounce(e: GroupExam): boolean {
  return e.status !== 'PUBLISHED' && !!e.marks_entry_complete;
}

// ─── Group card lines (same rules as the web Exams page, ExamsPage.jsx group header) ─────────

const classLabel = (e: GroupExam) => e.class_name ?? 'Class';

// "10%" for the exam type's weight; nothing when the type has none.
export function weightText(w: string | number | null | undefined): string | null {
  if (w == null || w === '') return null;
  const n = Number(w);
  return Number.isFinite(n) ? `${n}%` : null;
}

// "Marks complete: 3/9 classes, ready classes can be announced now". Hidden once every class is announced.
export function marksCompleteLine(exams: GroupExam[] = []): { text: string; tone: 'warning' | 'success' } | null {
  if (exams.length === 0 || exams.every((e) => e.status === 'PUBLISHED')) return null;
  const pending = exams.filter((e) => e.status !== 'PUBLISHED' && !e.marks_entry_complete);
  const ready = exams.filter((e) => e.status !== 'PUBLISHED' && e.marks_entry_complete);
  const head = `Marks complete: ${exams.length - pending.length}/${exams.length} classes`;
  if (pending.length === 0) return { text: `${head}, ready to announce`, tone: 'success' };
  return { text: `${head}, ${ready.length > 0 ? 'ready classes can be announced now' : 'enter marks to announce results'}`, tone: 'warning' };
}

// Results out for some classes only: name the ones still pending.
export function partialResultsText(exams: GroupExam[] = []): string | null {
  const announced = exams.filter((e) => e.status === 'PUBLISHED');
  if (announced.length === 0 || announced.length === exams.length) return null;
  const pending = exams.filter((e) => e.status !== 'PUBLISHED').map(classLabel).join(', ');
  return `Results announced for ${announced.length} of ${exams.length} classes. Pending: ${pending}.`;
}

export function announceLabel(exams: GroupExam[] = []): string {
  const notAnnounced = exams.filter((e) => e.status !== 'PUBLISHED');
  const ready = notAnnounced.filter((e) => e.marks_entry_complete);
  return ready.length > 0 && ready.length < notAnnounced.length ? `Announce ready classes (${ready.length} of ${notAnnounced.length})` : 'Announce results';
}

// ─── Papers (which subjects have a paper) ──────────────────────────────────────────────────

export type PaperState = 'ready' | 'draft' | 'empty' | 'missing';
export interface PaperStatusRow {
  exam_subject: number; exam: number; class_name?: string | null; subject_name: string;
  total_marks?: number | string | null; state: PaperState;
  papers: Array<{ id: number; title?: string; state: PaperState; total_marks?: number | string | null }>;
}

export const PAPER_STATES: Record<PaperState, { label: string; tone: 'success' | 'info' | 'warning' | 'error' }> = {
  ready: { label: 'Ready', tone: 'success' }, draft: { label: 'Draft', tone: 'info' },
  empty: { label: 'Empty draft', tone: 'warning' }, missing: { label: 'No paper', tone: 'error' },
};

export function paperSummary(rows: PaperStatusRow[]): string {
  if (rows.length === 0) return 'This exam has no subjects yet.';
  const missing = rows.filter((r) => r.state === 'missing' || r.state === 'empty').length;
  return missing ? `${missing} of ${rows.length} subjects still need a paper.` : 'Every subject has a paper.';
}

// Rows grouped by class exam, in the server's order.
export function papersByClass(rows: PaperStatusRow[]): Array<{ exam: number; className: string; rows: PaperStatusRow[] }> {
  const out: Array<{ exam: number; className: string; rows: PaperStatusRow[] }> = [];
  for (const r of rows) {
    let g = out.find((x) => x.exam === r.exam);
    if (!g) { g = { exam: r.exam, className: r.class_name ?? 'Class', rows: [] }; out.push(g); }
    g.rows.push(r);
  }
  return out;
}

// The paper's marks differ from the exam subject's total: worth a note next to the badge.
export function paperMarksNote(r: PaperStatusRow): string | null {
  const p = r.papers[0];
  if (!p || r.state === 'empty' || p.total_marks == null || r.total_marks == null) return null;
  return Number(p.total_marks) !== Number(r.total_marks) ? `${Number(p.total_marks)} marks, exam is out of ${Number(r.total_marks)}` : null;
}

// ─── Date sheet ────────────────────────────────────────────────────────────────────────────

export interface DateSheetSubjectDto {
  subject_id: number;
  subject_name: string;
  subject_code?: string;
  classes: Array<{
    exam_subject_id: number; exam_id: number; class_name: string;
    exam_date: string | null; start_time: string | null; end_time: string | null;
  }>;
}

export interface DateSheetRow {
  examSubjectId: number;
  subject: string;
  className: string;
  date: string;
  start: string;
  end: string;
}

// 'HH:MM:SS' from the server, 'HH:MM' on screen and in the form.
export const shortTime = (t: string | null | undefined): string => (t ? t.slice(0, 5) : '');

export function toRows(subjects: DateSheetSubjectDto[]): DateSheetRow[] {
  return subjects.flatMap((s) => s.classes.map((c) => ({
    examSubjectId: c.exam_subject_id, subject: s.subject_name, className: c.class_name,
    date: c.exam_date ?? '', start: shortTime(c.start_time), end: shortTime(c.end_time),
  })));
}

// Rows by date for reading the sheet: undated rows last, then by class and subject.
export function sortRows(rows: DateSheetRow[]): DateSheetRow[] {
  return [...rows].sort((a, b) => {
    if (!a.date !== !b.date) return a.date ? -1 : 1;
    return a.date.localeCompare(b.date) || a.className.localeCompare(b.className) || a.subject.localeCompare(b.subject);
  });
}

export const unscheduledCount = (rows: DateSheetRow[]) => rows.filter((r) => !r.date).length;

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;

export interface DateSheetEdit { date: string; start: string; end: string }

// Dates outside the group's exam period are allowed: the web accepts them too and the server does not
// refuse them (the period is shown on the screen instead).
export function validateDateSheetEdit(e: DateSheetEdit): string | null {
  if (e.start && !TIME.test(e.start)) return 'Start time must look like 09:00 (24-hour).';
  if (e.end && !TIME.test(e.end)) return 'End time must look like 11:30 (24-hour).';
  if (e.start && e.end && e.end <= e.start) return 'The end time must be after the start time.';
  if ((e.start || e.end) && !e.date) return 'Choose the exam date before setting a time.';
  return null;
}

// PATCH body for one row. An empty value sends null so a date or time can be cleared.
export const buildDateSheetEntry = (examSubjectId: number, e: DateSheetEdit) => ({
  exam_subject_id: examSubjectId,
  exam_date: e.date || null,
  start_time: e.start || null,
  end_time: e.end || null,
});

export function subjectsInSheet(rows: DateSheetRow[], subjects: DateSheetSubjectDto[]): Array<{ id: number; name: string }> {
  const have = new Set(rows.map((r) => r.subject));
  return subjects.filter((s) => have.has(s.subject_name)).map((s) => ({ id: s.subject_id, name: s.subject_name }));
}

const addDays = (iso: string, n: number): string => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};

// The exam period can lose its first or last day only when nothing is scheduled on that day and the
// period is longer than one day, as on the web date sheet (a day in the middle cannot be removed: the
// group stores only a start and an end date). Returns the PATCH body for each edge, or null.
// The web's "+ Add Date": one more day at either end of the exam period, saved straight away
// (the phone has no unsaved rows). Nothing when the group has no period yet.
export function periodExtensions(start: string | null | undefined, end: string | null | undefined):
  { before: { start_date: string } | null; after: { end_date: string } | null } {
  if (!start || !end) return { before: null, after: null };
  return { before: { start_date: addDays(start, -1) }, after: { end_date: addDays(end, 1) } };
}

export function periodEdgeTrims(start: string | null | undefined, end: string | null | undefined, rows: DateSheetRow[]):
  { first: { start_date: string } | null; last: { end_date: string } | null } {
  if (!start || !end || start >= end) return { first: null, last: null };
  const used = new Set(rows.map((r) => r.date).filter(Boolean));
  return {
    first: used.has(start) ? null : { start_date: addDays(start, 1) },
    last: used.has(end) ? null : { end_date: addDays(end, -1) },
  };
}
