// Exam or Test, set on the exam type; every exam says which it is. Same rules as the web's examKind.jsx.
// `is_test` is missing from an older server: everything then counts as an exam.

export type ExamKind = 'exam' | 'test';
export interface HasKind { is_test?: boolean }

export const ofKind = <T extends HasKind>(rows: T[], kind: ExamKind): T[] => rows.filter((r) => !!r.is_test === (kind === 'test'));

/** Picker options: exams, then tests, with headings only when the list holds both. */
export function kindOptions<T extends HasKind & { id: number; name: string }>(rows: T[]): { value: number; label: string; section?: string }[] {
  const both = rows.some((r) => r.is_test) && rows.some((r) => !r.is_test);
  return [...ofKind(rows, 'exam'), ...ofKind(rows, 'test')].map((r) => ({
    value: r.id, label: r.name, ...(both ? { section: r.is_test ? 'Tests' : 'Exams' } : {}),
  }));
}
