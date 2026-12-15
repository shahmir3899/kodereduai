// Exams page parity with the web (docs/EXAMS_MOBILE_PARITY_PLAN.md): the two status pills, the filters,
// the status dropdown without Published, test actions and dates, group card lines, Papers, the date
// sheet's "+ Add day" and the wizard's new exam type.
import {
  EDITABLE_STATUSES, EXAM_FILTERS, announceHint, datesPill, examListParams, resultsPill, subjectSchedulePayload, subjectToForm,
  testActions, testPeriod, validateSubjectSchedule, workingStatusText,
} from '../services/examsAdmin';
import {
  announceLabel, marksCompleteLine, paperMarksNote, paperSummary, papersByClass, partialResultsText, periodExtensions, weightText,
  type GroupExam, type PaperStatusRow,
} from '../services/examGroups';
import { newTypePayload, validateNewType } from '../services/examWizard';

describe('status pills use the web words', () => {
  it('results come from status, dates from schedule_published_at', () => {
    expect(resultsPill({ status: 'PUBLISHED' })).toEqual({ label: 'Results announced', tone: 'success' });
    expect(resultsPill({ status: 'SCHEDULED' }).label).toBe('Results pending');
    expect(datesPill({ schedule_published_at: '2026-12-01T00:00:00Z' }).label).toBe('Dates published');
    expect(datesPill({ schedule_published_at: null }).label).toBe('Dates hidden');
  });
  it('shows only the in-between working statuses as text', () => {
    expect(workingStatusText({ status: 'MARKS_ENTRY' })).toBe('Marks entry');
    expect(workingStatusText({ status: 'SCHEDULED' })).toBeNull();
    expect(workingStatusText({ status: 'PUBLISHED' })).toBeNull();
  });
  it('never offers Published in the edit dropdown', () => {
    expect(EDITABLE_STATUSES.map((s) => s.value)).not.toContain('PUBLISHED');
    expect(EDITABLE_STATUSES).toHaveLength(4);
  });
  it('filters results out and published dates', () => {
    expect(EXAM_FILTERS.find((f) => f.value === 'PUBLISHED')?.label).toBe('Results out');
    expect(examListParams('DATES')).toEqual({ schedule_published: true });
  });
});

describe('tests (ungrouped exams)', () => {
  const base = { status: 'COMPLETED', schedule_published_at: null, marks_entry_complete: false, subjects_count: 3, is_active: true };
  it('offers publish dates and announce, announce only with every mark in', () => {
    expect(testActions(base)).toEqual({ schedule: 'publish', results: 'announce', canAnnounce: false, noSubjects: false });
    expect(testActions({ ...base, marks_entry_complete: true }).canAnnounce).toBe(true);
  });
  it('offers hide and withdraw once done, nothing when removed', () => {
    const t = testActions({ ...base, status: 'PUBLISHED', schedule_published_at: 'x' });
    expect(t.schedule).toBe('hide');
    expect(t.results).toBe('withdraw');
    expect(t.canAnnounce).toBe(false);
    expect(testActions({ ...base, is_active: false })).toMatchObject({ schedule: null, results: null });
  });
  it('warns when a test has no subjects', () => {
    expect(testActions({ ...base, subjects_count: 0 }).noSubjects).toBe(true);
  });
  it('explains why announce is off', () => {
    expect(announceHint({ status: 'COMPLETED', marks_entry_complete: false, marks_entered_count: 5, marks_expected_count: 9 })).toMatch(/5 of 9/);
    expect(announceHint({ status: 'PUBLISHED', marks_entry_complete: false })).toBeNull();
  });
  it('takes the period from the first and last dated subject', () => {
    expect(testPeriod([{ exam_date: '2026-12-09' }, { exam_date: null }, { exam_date: '2026-12-03' }])).toEqual({ start_date: '2026-12-03', end_date: '2026-12-09' });
    expect(testPeriod([{ exam_date: null }])).toBeNull();
  });
  it('reads and checks a subject date and times', () => {
    expect(subjectToForm({ total_marks: 20, passing_marks: 8, exam_date: '2026-12-03', start_time: '09:00:00', end_time: null }))
      .toMatchObject({ date: '2026-12-03', start: '09:00', end: '' });
    expect(validateSubjectSchedule({ total: '20', passing: '8', date: '2026-12-03', start: '9am', end: '' })).toMatch(/HH:MM/);
    expect(validateSubjectSchedule({ total: '20', passing: '8', date: '2026-12-03', start: '11:00', end: '09:00' })).toMatch(/after/);
    expect(validateSubjectSchedule({ total: '20', passing: '8', date: '', start: '09:00', end: '' })).toMatch(/date/);
    expect(validateSubjectSchedule({ total: '20', passing: '8', date: '', start: '', end: '' })).toBeNull();
    expect(subjectSchedulePayload({ total: '20', passing: '8', date: '', start: ' ', end: '' })).toEqual({ exam_date: null, start_time: null, end_time: null });
  });
});

describe('group card lines (same rules as the web)', () => {
  const ex = (status: string, complete: boolean, name = 'C'): GroupExam => ({ id: Math.random(), status, marks_entry_complete: complete, class_name: name });
  it('counts classes with marks complete and says what can happen', () => {
    expect(marksCompleteLine([ex('COMPLETED', true), ex('COMPLETED', false), ex('COMPLETED', false)]))
      .toEqual({ text: 'Marks complete: 1/3 classes, ready classes can be announced now', tone: 'warning' });
    expect(marksCompleteLine([ex('COMPLETED', false)])?.text).toMatch(/enter marks/);
    expect(marksCompleteLine([ex('COMPLETED', true)])).toEqual({ text: 'Marks complete: 1/1 classes, ready to announce', tone: 'success' });
    expect(marksCompleteLine([ex('PUBLISHED', true)])).toBeNull();
  });
  it('names pending classes when results are out for some', () => {
    expect(partialResultsText([ex('PUBLISHED', true, 'A'), ex('COMPLETED', false, 'B')])).toBe('Results announced for 1 of 2 classes. Pending: B.');
    expect(partialResultsText([ex('COMPLETED', false)])).toBeNull();
  });
  it('labels a partial announce', () => {
    expect(announceLabel([ex('COMPLETED', true), ex('COMPLETED', false), ex('PUBLISHED', true)])).toBe('Announce ready classes (1 of 2)');
    expect(announceLabel([ex('COMPLETED', true)])).toBe('Announce results');
  });
  it('shows the type weight', () => {
    expect(weightText('10.00')).toBe('10%');
    expect(weightText(null)).toBeNull();
  });
});

describe('papers of an exam group', () => {
  const row = (over: Partial<PaperStatusRow>): PaperStatusRow => ({ exam_subject: 1, exam: 1, class_name: 'Class 1', subject_name: 'Maths', total_marks: '50.00', state: 'ready', papers: [], ...over });
  it('summarises and groups by class', () => {
    const rows = [row({ exam_subject: 1 }), row({ exam_subject: 2, state: 'missing' }), row({ exam_subject: 3, exam: 2, class_name: 'Class 2', state: 'empty' })];
    expect(paperSummary(rows)).toBe('2 of 3 subjects still need a paper.');
    expect(paperSummary([row({})])).toBe('Every subject has a paper.');
    expect(papersByClass(rows).map((g) => [g.className, g.rows.length])).toEqual([['Class 1', 2], ['Class 2', 1]]);
  });
  it('notes a paper whose marks differ from the exam', () => {
    expect(paperMarksNote(row({ papers: [{ id: 9, state: 'ready', total_marks: 40 }] }))).toBe('40 marks, exam is out of 50');
    expect(paperMarksNote(row({ papers: [{ id: 9, state: 'ready', total_marks: 50 }] }))).toBeNull();
  });
});

describe('date sheet + add day', () => {
  it('adds a day before the start or after the end', () => {
    expect(periodExtensions('2026-12-04', '2026-12-12')).toEqual({ before: { start_date: '2026-12-03' }, after: { end_date: '2026-12-13' } });
    expect(periodExtensions(null, '2026-12-12')).toEqual({ before: null, after: null });
  });
});

describe('wizard new exam type', () => {
  it('needs a name and a sensible weight, 100 by default', () => {
    expect(validateNewType(' ', '100')).toMatch(/name/);
    expect(validateNewType('Mid', '0')).toMatch(/weight/);
    expect(validateNewType('Mid', '')).toBeNull();
    expect(newTypePayload(' Mid ', '', 'exam')).toEqual({ name: 'Mid', weight: 100, is_test: false });
    expect(newTypePayload('Mid', '30', 'exam')).toEqual({ name: 'Mid', weight: 30, is_test: false });
  });
});
