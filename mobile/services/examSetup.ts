// Exam types and the grade scale: port of the web ExamTypesPage and GradeScalePage. Pure logic, no
// React Native imports, so Jest can load it.

// Missing from a server without the usage update: the screen then looks as it did before.
export interface ExamTypeUsage {
  exam_count: number; year_count: number; latest_date: string | null;
  removed_count: number; question_count: number; can_delete: boolean;
}
export interface ExamTypeRow { id: number; name: string; weight: string | number; is_final?: boolean; is_test?: boolean; usage?: ExamTypeUsage }
export interface ExamTypeExam {
  name: string; academic_year_name: string; start_date: string | null; end_date: string | null;
  class_count: number; is_group: boolean; removed: boolean;
}
export interface ExamTypeForm { name: string; weight: string; isFinal: boolean; isTest: boolean }

export const emptyExamTypeForm = (): ExamTypeForm => ({ name: '', weight: '100', isFinal: false, isTest: false });
export const examTypeToForm = (t: ExamTypeRow): ExamTypeForm => ({ name: t.name, weight: String(t.weight ?? '100'), isFinal: !!t.is_final, isTest: !!t.is_test });

export function validateExamType(f: ExamTypeForm): string | null {
  if (!f.name.trim()) return 'Enter a name, for example Mid-Term.';
  const w = Number(f.weight);
  if (f.weight.trim() === '' || !Number.isFinite(w) || w < 0 || w > 100) return 'Weight must be between 0 and 100.';
  return null;
}

export const buildExamTypePayload = (f: ExamTypeForm) => ({ name: f.name.trim(), weight: Number(f.weight), is_final: f.isFinal && !f.isTest, is_test: f.isTest });

// ── Where an exam type is used. Same wording as the web's examTypeUsage.js. ──

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
// 'YYYY-MM-DD' is split by hand: new Date() would shift it a day in some timezones.
const monthYear = (iso: string) => `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;
const day = (iso: string) => `${Number(iso.slice(8, 10))} ${monthYear(iso)}`;

export const hasAnyExam = (u?: ExamTypeUsage) => !!u && u.exam_count + u.removed_count > 0;

export function usageLine(u?: ExamTypeUsage): string {
  if (!u) return '';
  if (!hasAnyExam(u)) return 'Not used yet';
  if (!u.exam_count) return `Only used by ${count(u.removed_count, 'removed exam')}`;
  return [
    `Used by ${count(u.exam_count, 'exam')} in ${count(u.year_count, 'year')}`,
    u.latest_date ? `latest ${monthYear(u.latest_date)}` : '',
    u.removed_count ? `${u.removed_count} removed` : '',
  ].filter(Boolean).join(' · ');
}

// '' = it can be deleted.
export function deleteBlockedText(u?: ExamTypeUsage): string {
  if (!u || u.can_delete) return '';
  return u.exam_count ? "In use, can't be deleted" : "Used by removed exams, can't be deleted";
}

export function deleteTypeMessage(t: ExamTypeRow): string {
  const n = t.usage?.question_count;
  return `${t.name} will be removed.${n ? ` ${count(n, 'question')} in the question bank will lose this label.` : ''}`;
}

/** What saving this form would change on existing exams. */
export function editWarnings(saved: ExamTypeRow, f: ExamTypeForm): string[] {
  const n = saved.usage?.exam_count;
  if (!n) return [];
  const out: string[] = [];
  if (f.weight.trim() !== '' && Number(f.weight) !== Number(saved.weight)) {
    out.push(`${count(n, 'exam')} ${n === 1 ? 'uses' : 'use'} this type. Report cards that use Weighted Average will change, including past years.`);
  }
  if (f.isTest !== !!saved.is_test) {
    out.push(`${count(n, 'exam')} ${n === 1 ? 'uses' : 'use'} this type. ${n === 1 ? 'It' : 'They'} will move to the ${f.isTest ? 'Tests' : 'Exams'} tab.`);
  }
  if (f.isFinal !== !!saved.is_final) {
    out.push(f.isFinal
      ? 'Report cards whose main exam is this type will show the promotion status.'
      : 'Report cards whose main exam is this type will stop showing the promotion status.');
  }
  const name = f.name.trim();
  if (name && name !== saved.name) {
    out.push(n === 1 ? 'The new name will show on the exam that uses it.' : `The new name will show on all ${n} exams.`);
  }
  return out;
}

export function examDetail(e: ExamTypeExam): string {
  const first = e.start_date || e.end_date;
  const last = e.end_date || e.start_date;
  const dates = !first || !last ? 'No dates' : first === last ? day(first) : `${day(first)} to ${day(last)}`;
  return `${dates} · ${e.class_count ? count(e.class_count, 'class', 'classes') : 'no classes left'}`;
}

/** Grouped by year in the order the server sent them (newest year first). */
export function examsByYear(rows: ExamTypeExam[]): { year: string; rows: ExamTypeExam[] }[] {
  const groups: { year: string; rows: ExamTypeExam[] }[] = [];
  rows.forEach((row) => {
    const last = groups[groups.length - 1];
    if (last?.year === row.academic_year_name) last.rows.push(row);
    else groups.push({ year: row.academic_year_name, rows: [row] });
  });
  return groups;
}

export interface GradeRow { id: number; grade_label: string; min_percentage: string | number; max_percentage: string | number; gpa_points?: string | number | null; order?: number | null }
export interface GradeForm { label: string; min: string; max: string; gpa: string; order: string }

export const emptyGradeForm = (): GradeForm => ({ label: '', min: '', max: '', gpa: '', order: '' });
export const gradeToForm = (g: GradeRow): GradeForm => ({
  label: g.grade_label, min: String(g.min_percentage), max: String(g.max_percentage),
  gpa: g.gpa_points == null ? '' : String(g.gpa_points), order: g.order == null ? '' : String(g.order),
});

const inRange = (n: number) => Number.isFinite(n) && n >= 0 && n <= 100;

export function validateGrade(f: GradeForm): string | null {
  if (!f.label.trim()) return 'Enter the grade label, for example A+.';
  const min = Number(f.min), max = Number(f.max);
  if (f.min.trim() === '' || !inRange(min)) return 'Minimum % must be between 0 and 100.';
  if (f.max.trim() === '' || !inRange(max)) return 'Maximum % must be between 0 and 100.';
  if (min > max) return 'Minimum % cannot be higher than maximum %.';
  if (f.gpa.trim() !== '' && !Number.isFinite(Number(f.gpa))) return 'GPA points must be a number.';
  return null;
}

// A blank order or GPA goes to the API as 0: parseInt('') is NaN, which serialises to null and the
// API answers 400 with no message the user can act on (same fix as the web page).
export const buildGradePayload = (f: GradeForm) => ({
  grade_label: f.label.trim(),
  min_percentage: Number(f.min),
  max_percentage: Number(f.max),
  order: parseInt(f.order, 10) || 0,
  gpa_points: f.gpa.trim() === '' ? 0 : Number(f.gpa),
});

// Warnings about the whole scale, not blockers (the server decides what it accepts): two grades that
// cover the same marks, or marks that no grade covers, so a result could get no grade or two.
// Percentages are compared on whole-mark steps; a fractional boundary like 89.5 counts as covered.
export function scaleWarnings(grades: Array<Pick<GradeRow, 'grade_label' | 'min_percentage' | 'max_percentage'>>): string[] {
  const rows = grades
    .map((g) => ({ label: g.grade_label, min: Number(g.min_percentage), max: Number(g.max_percentage) }))
    .filter((g) => Number.isFinite(g.min) && Number.isFinite(g.max))
    .sort((a, b) => a.min - b.min || a.max - b.max);
  const out: string[] = [];
  if (rows.length === 0) return out;
  for (let i = 1; i < rows.length; i++) {
    if (rows[i].min < rows[i - 1].max) {
      out.push(`${rows[i - 1].label} and ${rows[i].label} overlap.`);
    }
  }
  let covered = rows[0].max;
  if (rows[0].min > 0) out.push(`No grade covers 0 to ${rows[0].min}%.`);
  for (let i = 1; i < rows.length; i++) {
    if (rows[i].min - covered > 1) out.push(`No grade covers ${covered}% to ${rows[i].min}%.`);
    covered = Math.max(covered, rows[i].max);
  }
  if (covered < 100) out.push(`No grade covers ${covered}% to 100%.`);
  return out;
}

export type GradeTone = 'success' | 'info' | 'warning' | 'error' | 'neutral';
export function gradeTone(label: string): GradeTone {
  const l = label.trim().toUpperCase();
  if (l.startsWith('A')) return 'success';
  if (l.startsWith('B')) return 'info';
  if (l.startsWith('C')) return 'warning';
  if (l.startsWith('D')) return 'warning';
  if (l === 'F') return 'error';
  return 'neutral';
}
