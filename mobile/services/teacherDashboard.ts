import type { ModuleKey } from '../constants/modules';
import type { TimetableEntry } from './teacher';
import { dayShort } from './dates';

// Pure helpers for the teacher dashboard; port of frontend/src/pages/teacher/teacherDashboardUtils.js.

export interface Assignment {
  id: number;
  class_obj: number;
  session_class?: number | null;
  class_name?: string;
  class_section?: string;
}

const toMinutes = (t?: string | null): number | null => {
  if (!t) return null;
  const [h, m] = String(t).slice(0, 5).split(':').map(Number);
  return Number.isNaN(h) || Number.isNaN(m) ? null : h * 60 + m;
};

export interface PeriodState {
  index: number;
  state: 'now' | 'next' | null;
  minutes: number;
}

// Where "now" sits in today's timetable (entries ordered by slot). Slots with no start/end time
// are skipped rather than treated as 00:00.
export function findPeriod(timetable: TimetableEntry[], now: Date): PeriodState {
  const cur = now.getHours() * 60 + now.getMinutes();
  for (let i = 0; i < timetable.length; i++) {
    const start = toMinutes(timetable[i].slot_start_time);
    const end = toMinutes(timetable[i].slot_end_time);
    if (start != null && end != null && cur >= start && cur < end) return { index: i, state: 'now', minutes: end - cur };
  }
  for (let i = 0; i < timetable.length; i++) {
    const start = toMinutes(timetable[i].slot_start_time);
    if (start != null && cur < start) return { index: i, state: 'next', minutes: start - cur };
  }
  return { index: -1, state: null, minutes: 0 };
}

// Which class-teacher assignment covers a timetable entry. An entry with a session class only
// matches that exact section; a shared entry matches on the master class.
export function matchAssignment(entry: TimetableEntry | null | undefined, assignments: Assignment[]): Assignment | null {
  if (!entry) return null;
  return (
    assignments.find((a) =>
      entry.session_class ? Number(a.session_class) === Number(entry.session_class) : Number(a.class_obj) === Number(entry.class_obj),
    ) || null
  );
}

// Lookup params that stay inside ONE section. The master class is only used for legacy
// assignments with no session class: using it for a sectioned class would mix its sections.
export function sectionParams(a: Assignment, academicYearId: number | null): Record<string, unknown> {
  const ay = academicYearId ? { academic_year: academicYearId } : {};
  return a.session_class ? { session_class_id: a.session_class, ...ay } : { class_id: a.class_obj, ...ay };
}

// The id the attendance screen selects: the session class when there is one.
export function attendanceClassId(a: Assignment): number {
  return a.session_class || a.class_obj;
}

export function assignmentLabel(a: Assignment): string {
  return `${a.class_name ?? 'Class'}${a.class_section ? ` - ${a.class_section}` : ''}`;
}

export function isAssignmentOff(a: Pick<Assignment, 'class_obj' | 'session_class'>, day: { off_class_ids?: number[]; off_session_class_ids?: number[] } | null | undefined): boolean {
  return !!day?.off_class_ids?.includes(a.class_obj) || (!!a.session_class && !!day?.off_session_class_ids?.includes(a.session_class));
}

// Total from a paginated list (works with page_size=1) or a plain array.
export function countOf(data: unknown): number | null {
  if (data == null) return null;
  const d = data as { count?: unknown; results?: unknown };
  if (typeof d.count === 'number') return d.count;
  const list = d.results ?? data;
  return Array.isArray(list) ? list.length : null;
}

export interface SectionProgress {
  assignment: Assignment;
  total: number | null;
  marked: number | null;
  failed: boolean;
}

// A section still needs attendance when it has students and fewer records than students.
export function isPending(row: SectionProgress): boolean {
  return !row.failed && (row.total || 0) > 0 && (row.marked || 0) < (row.total as number);
}

export interface ExamLite { id: number; name: string; status: string; class_name?: string; start_date?: string | null; marks_entry_complete?: boolean }

// Still has marks to enter: started, not announced, and not every mark in. An exam used to count only once its results
// were announced, which is exactly when there is nothing left to enter. Same rule as the web's needsMarks.
export const needsMarks = (e: ExamLite, today: string): boolean =>
  e.status !== 'PUBLISHED' && !!e.start_date && e.start_date <= today && !e.marks_entry_complete;

// Exams needing marks first, then the ones still to come, soonest first.
export function upcomingExams(exams: ExamLite[], today: string, limit = 5): ExamLite[] {
  const byStart = (a: ExamLite, b: ExamLite) => (a.start_date || '9999').localeCompare(b.start_date || '9999');
  const waiting = exams.filter((e) => needsMarks(e, today)).sort(byStart);
  const coming = exams.filter((e) => e.status === 'SCHEDULED' && !(e.start_date && e.start_date <= today)).sort(byStart);
  return [...waiting, ...coming].slice(0, limit);
}

export const examsAwaitingMarks = (exams: ExamLite[], today: string): number => exams.filter((e) => needsMarks(e, today)).length;

export function studentsAtRiskCount(risk?: { attendance?: { at_risk_count?: number }; academic?: { at_risk_count?: number } } | null): number {
  return (risk?.attendance?.at_risk_count || 0) + (risk?.academic?.at_risk_count || 0);
}

export type Tone = 'red' | 'amber';
export interface AttentionItem { key: string; count: number; label: string; tone: Tone; href?: string }

export function buildTeacherAttention(input: {
  isModuleEnabled: (key: ModuleKey) => boolean;
  isOffDay: boolean;
  pendingAttendanceClasses: number;
  submissionsToGrade: number | null;
  examsAwaitingMarks: number;
  studentsAtRisk: number;
  routes: Partial<Record<'attendance' | 'marks' | 'assignments', string>>;
}): AttentionItem[] {
  const { isModuleEnabled: on } = input;
  const items: AttentionItem[] = [];
  const add = (key: string, count: unknown, label: string, tone: Tone, href?: string) => {
    if (Number(count) > 0) items.push({ key, count: Number(count), label, tone, href });
  };
  if (on('attendance') && !input.isOffDay) {
    add('att', input.pendingAttendanceClasses, 'classes still need attendance', 'red', input.routes.attendance);
  }
  if (on('examinations')) add('marks', input.examsAwaitingMarks, 'exams awaiting marks entry', 'amber', input.routes.marks);
  if (on('academics')) add('grade', input.submissionsToGrade, 'submissions to grade', 'amber', input.routes.assignments);
  add('risk', input.studentsAtRisk, 'students at risk in your classes', 'amber');
  return items;
}

export function minutesLabel(minutes: number): string {
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes} min`;
}

// Sunday to Saturday around `now`, as 'yyyy-MM-dd' (the same week the web dashboard uses).
export function weekRange(now: Date): { from: string; to: string } {
  const fmt = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - now.getDay());
  const end = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 6);
  return { from: fmt(start), to: fmt(end) };
}

export interface WeekPlan { id: number; title?: string; topic?: string; status?: string; is_completed?: boolean; subject_name?: string; class_name?: string }

export const planIsDone = (p: WeekPlan) => p.status === 'COMPLETED' || !!p.is_completed;

// Done, published (not done) and draft counts for the week's lesson plans.
export function weekPlanStats(plans: WeekPlan[]) {
  const done = plans.filter(planIsDone).length;
  const published = plans.filter((p) => !planIsDone(p) && p.status === 'PUBLISHED').length;
  return { total: plans.length, done, published, draft: plans.length - done - published };
}

// Count shown on a quick-action tile: nothing at zero, capped so it fits the corner.
export function badgeLabel(n: number | null | undefined): string {
  const v = Number(n) || 0;
  return v <= 0 ? '' : v > 99 ? '99+' : String(v);
}

// 'Room 4' under the class, as the web writes it; both parts are optional.
export function periodSubtitle(entry: { class_name?: string; room?: string | null }): string {
  return [entry.class_name, entry.room ? `Room ${entry.room}` : ''].filter(Boolean).join('  ·  ');
}

// A submission's date as '5 Mar'; '' when it has none or it cannot be read.
export function shortDate(iso?: string | null): string {
  return dayShort(iso);
}
