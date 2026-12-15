import {
  buildExamTypePayload, buildGradePayload, deleteBlockedText, deleteTypeMessage, editWarnings, emptyExamTypeForm, examDetail, examsByYear, usageLine, emptyGradeForm, examTypeToForm, gradeToForm, gradeTone,
  scaleWarnings, validateExamType, validateGrade,
} from '../services/examSetup';

describe('exam types', () => {
  it('needs a name and a weight from 0 to 100', () => {
    expect(validateExamType(emptyExamTypeForm())).toMatch(/name/i);
    expect(validateExamType({ name: 'Mid', weight: '', isFinal: false, isTest: false })).toMatch(/weight/i);
    expect(validateExamType({ name: 'Mid', weight: '101', isFinal: false, isTest: false })).toMatch(/weight/i);
    expect(validateExamType({ name: 'Mid', weight: 'x', isFinal: false, isTest: false })).toMatch(/weight/i);
    expect(validateExamType({ name: 'Mid', weight: '40.5', isFinal: true, isTest: false })).toBeNull();
  });

  it('builds the payload and round-trips the form', () => {
    expect(buildExamTypePayload({ name: ' Final ', weight: '60', isFinal: true, isTest: false })).toEqual({ name: 'Final', weight: 60, is_final: true, is_test: false });
    expect(examTypeToForm({ id: 1, name: 'Final', weight: '60.00', is_final: true })).toEqual({ name: 'Final', weight: '60.00', isFinal: true, isTest: false });
  });
});

describe('exam type usage', () => {
  const usage = { exam_count: 14, year_count: 2, latest_date: '2026-10-05', removed_count: 0, question_count: 0, can_delete: false };
  const unused = { ...usage, exam_count: 0, year_count: 0, latest_date: null, can_delete: true };
  const row = (u?: typeof usage | typeof unused) => ({ id: 1, name: 'Mid-Term', weight: '30.00', is_final: false, usage: u });

  it('says where a type is used, and nothing for an older server', () => {
    expect(usageLine(usage)).toBe('Used by 14 exams in 2 years · latest Oct 2026');
    expect(usageLine({ ...usage, exam_count: 0, removed_count: 2 })).toBe('Only used by 2 removed exams');
    expect(usageLine(unused)).toBe('Not used yet');
    expect(usageLine(undefined)).toBe('');
  });

  it('blocks delete only when the server would', () => {
    expect(deleteBlockedText(usage)).toBe("In use, can't be deleted");
    expect(deleteBlockedText({ ...usage, exam_count: 0, removed_count: 1 })).toBe("Used by removed exams, can't be deleted");
    expect(deleteBlockedText(unused)).toBe('');
    expect(deleteBlockedText(undefined)).toBe('');
    expect(deleteTypeMessage(row({ ...unused, question_count: 1 }))).toContain('1 question in the question bank will lose this label.');
  });

  it('warns only about fields that really change on a used type', () => {
    expect(editWarnings(row(usage), { name: 'Mid-Term', weight: '30', isFinal: false, isTest: false })).toEqual([]);
    expect(editWarnings(row(usage), { name: 'Mid', weight: '40', isFinal: true, isTest: false })).toHaveLength(3);
    expect(editWarnings(row(unused), { name: 'Mid', weight: '40', isFinal: true, isTest: false })).toEqual([]);
    expect(editWarnings(row(undefined), { name: 'Mid', weight: '40', isFinal: true, isTest: false })).toEqual([]);
  });

  it('describes and groups the exams', () => {
    const exam = { name: 'A', academic_year_name: '2026-27', start_date: '2026-10-05', end_date: '2026-10-09', class_count: 3, is_group: true, removed: false };
    expect(examDetail(exam)).toBe('5 Oct 2026 to 9 Oct 2026 · 3 classes');
    expect(examDetail({ ...exam, start_date: null, end_date: null, class_count: 1 })).toBe('No dates · 1 class');
    expect(examsByYear([exam, exam, { ...exam, academic_year_name: '2025-26' }]).map((g) => g.rows.length)).toEqual([2, 1]);
  });
});

describe('grade form', () => {
  const ok = { label: 'A', min: '80', max: '100', gpa: '4', order: '1' };

  it('validates label and the 0 to 100 range', () => {
    expect(validateGrade(emptyGradeForm())).toMatch(/label/i);
    expect(validateGrade({ ...ok, min: '' })).toMatch(/minimum/i);
    expect(validateGrade({ ...ok, max: '120' })).toMatch(/maximum/i);
    expect(validateGrade({ ...ok, min: '90', max: '80' })).toMatch(/higher/i);
    expect(validateGrade({ ...ok, gpa: 'abc' })).toMatch(/gpa/i);
    expect(validateGrade(ok)).toBeNull();
  });

  it('sends 0 for a blank order or GPA, never NaN', () => {
    expect(buildGradePayload({ ...ok, gpa: '', order: '' })).toEqual({ grade_label: 'A', min_percentage: 80, max_percentage: 100, order: 0, gpa_points: 0 });
  });

  it('fills the form from a saved grade', () => {
    expect(gradeToForm({ id: 1, grade_label: 'B', min_percentage: '70.00', max_percentage: '79.99', gpa_points: null, order: 2 }))
      .toEqual({ label: 'B', min: '70.00', max: '79.99', gpa: '', order: '2' });
  });
});

describe('scale warnings', () => {
  const g = (grade_label: string, min: number, max: number) => ({ grade_label, min_percentage: min, max_percentage: max });

  it('is quiet for a scale that covers 0 to 100', () => {
    expect(scaleWarnings([g('A', 80, 100), g('B', 60, 79), g('F', 0, 59)])).toEqual([]);
  });

  it('flags an overlap', () => {
    expect(scaleWarnings([g('A', 75, 100), g('B', 60, 80), g('F', 0, 59)])).toEqual(['B and A overlap.']);
  });

  it('flags gaps at the bottom, middle and top', () => {
    const w = scaleWarnings([g('A', 90, 95), g('C', 50, 60)]);
    expect(w).toContain('No grade covers 0 to 50%.');
    expect(w).toContain('No grade covers 60% to 90%.');
    expect(w).toContain('No grade covers 95% to 100%.');
  });

  it('has nothing to say about an empty scale', () => {
    expect(scaleWarnings([])).toEqual([]);
  });
});

describe('grade tone', () => {
  it('colours by the first letter', () => {
    expect(gradeTone('A+')).toBe('success');
    expect(gradeTone('b')).toBe('info');
    expect(gradeTone('C')).toBe('warning');
    expect(gradeTone('F')).toBe('error');
    expect(gradeTone('Pass')).toBe('neutral');
  });
});
