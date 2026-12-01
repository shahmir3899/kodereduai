// One student's monthly skills and behaviour assessment, from their profile; port of the web's
// AssessmentTab (frontend/src/pages/students/profile/ProfileTabs.jsx). Same server view as the web
// (GET/POST examinations/student-term-assessment/); the ratings, labels and principal-remark rule are
// shared with the class Assessments screen (services/assessments.ts).

import { buildAssessmentPayload, formFromRow, type AssessmentForm, type RosterRow } from './assessments';

export const singleAssessmentParams = (studentId: number, academicYearId: number, month: number) =>
  ({ student_id: studentId, academic_year: academicYearId, month });

// The server answers with the saved row, or a blank shape when nothing was saved for that month.
export const formFromSingle = (data: Partial<RosterRow> | null | undefined): AssessmentForm =>
  formFromRow({ student: 0, student_name: '', ...(data ?? {}) } as RosterRow);

// A teacher's save never changes the principal's remark: the payload leaves it empty and the server
// keeps the saved one for a teacher (StudentTermAssessmentView).
export function singleAssessmentPayload(studentId: number, academicYearId: number, month: number, form: AssessmentForm, canEditPrincipal: boolean): Record<string, unknown> {
  return { ...buildAssessmentPayload(studentId, form, canEditPrincipal), academic_year: academicYearId, month };
}

// Admin, principal and teacher (the server's CanManageStudentAssessments); a teacher only for their own students.
export const canAssessStudents = (role: string | undefined, isSuperAdmin: boolean) =>
  isSuperAdmin || role === 'SCHOOL_ADMIN' || role === 'PRINCIPAL' || role === 'TEACHER';

export function assessmentErrorMessage(e: unknown, fallback: string): string {
  const r = (e as { response?: { status?: number; data?: { detail?: string; error?: string } } })?.response;
  if (r?.status === 403) return r.data?.detail || 'You can only assess students of your own classes.';
  return r?.data?.detail || r?.data?.error || fallback;
}
