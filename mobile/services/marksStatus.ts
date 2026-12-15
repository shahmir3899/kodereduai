// Why results can or cannot be announced yet. The website says the same: frontend/src/pages/examinations/marksStatus.js.
// Pure logic, no React Native imports, so Jest can load it.

export interface MarksStatusExam {
  status: string;
  subjects_count?: number;
  marks_entered_count?: number;
  marks_expected_count?: number;
  marks_entry_complete?: boolean;
}
export interface MissingSubject {
  exam_subject: number;
  subject_name: string;
  missing_count: number;
  students: Array<{ id: number; name: string; questions_blank: number }>;
}

const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`;

/** One class's line; `canList` when it helps to list what is missing. */
export function marksStatus(e: MarksStatusExam): { text: string; tone: 'done' | 'ready' | 'waiting'; canList: boolean } {
  const entered = e.marks_entered_count ?? 0;
  const expected = e.marks_expected_count ?? 0;
  if (e.status === 'PUBLISHED') return { text: 'Results announced', tone: 'done', canList: false };
  if (e.marks_entry_complete) return { text: 'Ready to announce', tone: 'ready', canList: false };
  if (!e.subjects_count) return { text: 'No subjects in this exam', tone: 'waiting', canList: false };
  if (!expected) return { text: 'No students in this class', tone: 'waiting', canList: false };
  if (!entered) return { text: 'No marks entered yet', tone: 'waiting', canList: false };
  return { text: `${expected - entered} of ${expected} marks missing`, tone: 'waiting', canList: true };
}

/** "Ready: Class 1. Not ready: Prep, Class 5." for the classes not announced yet; '' when all are. */
export function groupReadyText(exams: Array<MarksStatusExam & { class_name?: string | null }>): string {
  const left = exams.filter((e) => e.status !== 'PUBLISHED');
  const names = (list: typeof left) => list.map((e) => e.class_name ?? 'Class').join(', ');
  const ready = left.filter((e) => e.marks_entry_complete);
  const waiting = left.filter((e) => !e.marks_entry_complete);
  return [ready.length ? `Ready: ${names(ready)}.` : '', waiting.length ? `Not ready: ${names(waiting)}.` : ''].filter(Boolean).join(' ');
}

/** "3 students left: Ali (2 questions blank), Sara, Zain and 4 more" */
export function missingText({ missing_count: count, students }: Pick<MissingSubject, 'missing_count' | 'students'>): string {
  const names = students.map((s) => (s.questions_blank ? `${s.name} (${plural(s.questions_blank, 'question')} blank)` : s.name)).join(', ');
  const more = count - students.length;
  return `${plural(count, 'student')} left: ${names}${more > 0 ? ` and ${more} more` : ''}`;
}
