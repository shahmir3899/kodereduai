import { assessmentErrorMessage, canAssessStudents, formFromSingle, singleAssessmentParams, singleAssessmentPayload } from '../services/studentAssessment';
import { emptyForm } from '../services/assessments';

describe('one student assessment', () => {
  it('asks the server for one student, year and month', () => {
    expect(singleAssessmentParams(9, 7, 12)).toEqual({ student_id: 9, academic_year: 7, month: 12 });
  });
  it('fills the form from a saved row or the blank shape', () => {
    const f = formFromSingle({ listening: 4, discipline: 2, teacher_remark: 'Good', principal_remark: null } as never);
    expect(f.listening).toBe(4);
    expect(f.discipline).toBe(2);
    expect(f.speaking).toBeNull();
    expect(f.teacher_remark).toBe('Good');
    expect(f.principal_remark).toBe('');
    expect(formFromSingle(null)).toEqual(emptyForm());
  });
  it('sends the web shape; a teacher never sends the principal remark', () => {
    const form = { ...emptyForm(), reading: 5, teacher_remark: 'Reads well', principal_remark: 'Keep it up' };
    const admin = singleAssessmentPayload(9, 7, 12, form, true);
    expect(admin).toMatchObject({ student: 9, academic_year: 7, month: 12, reading: 5, writing: null, teacher_remark: 'Reads well', principal_remark: 'Keep it up' });
    expect(singleAssessmentPayload(9, 7, 12, form, false).principal_remark).toBe('');
  });
  it('who can assess', () => {
    expect(canAssessStudents('TEACHER', false)).toBe(true);
    expect(canAssessStudents('PRINCIPAL', false)).toBe(true);
    expect(canAssessStudents('SCHOOL_ADMIN', false)).toBe(true);
    expect(canAssessStudents('MANAGER', false)).toBe(false);
    expect(canAssessStudents('STUDENT', false)).toBe(false);
    expect(canAssessStudents(undefined, true)).toBe(true);
  });
  it('explains a refusal', () => {
    expect(assessmentErrorMessage({ response: { status: 403, data: {} } }, 'x')).toMatch(/own classes/);
    expect(assessmentErrorMessage({ response: { status: 400, data: { error: 'month required' } } }, 'x')).toBe('month required');
    expect(assessmentErrorMessage(new Error('net'), 'Could not save.')).toBe('Could not save.');
  });
});
