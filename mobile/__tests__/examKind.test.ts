import { kindOptions } from '../services/examKind';
import { buildExamTypePayload, editWarnings } from '../services/examSetup';
import { newTypePayload, suggestTestName } from '../services/examWizard';
import { normalizeExamSelection, sortExams } from '../services/reportCard';

describe('exam or test', () => {
  const rows = [{ id: 1, name: 'Quiz', is_test: true }, { id: 2, name: 'Final', is_test: false }];

  it('lists exams before tests, with headings only when both are there', () => {
    expect(kindOptions(rows)).toEqual([
      { value: 2, label: 'Final', section: 'Exams' }, { value: 1, label: 'Quiz', section: 'Tests' },
    ]);
    expect(kindOptions([{ id: 3, name: 'Mid' }])).toEqual([{ value: 3, label: 'Mid' }]);
  });

  it('keeps the newest exam as the main one and never picks a test by itself', () => {
    const sorted = sortExams([
      { id: 1, name: 'Quiz', end_date: '2026-12-01', is_test: true }, { id: 2, name: 'Mid', end_date: '2026-06-01' },
      { id: 3, name: 'Final', end_date: '2026-10-01' },
    ]);
    expect(sorted.map((e) => e.id)).toEqual([1, 2, 3]);
    expect(normalizeExamSelection([], sorted)).toEqual([3]);
    expect(normalizeExamSelection([1], sorted)).toEqual([1]);
    expect(normalizeExamSelection([], sorted.slice(0, 1))).toEqual([]);
  });

  it('sends the kind, and never a final test', () => {
    expect(buildExamTypePayload({ name: 'Quiz', weight: '10', isFinal: true, isTest: true }))
      .toEqual({ name: 'Quiz', weight: 10, is_final: false, is_test: true });
    expect(newTypePayload('Quiz', '10', 'test')).toEqual({ name: 'Quiz', weight: 10, is_test: true });
  });

  it('warns that exams will move to the other tab', () => {
    const usage = { exam_count: 14, year_count: 1, latest_date: null, removed_count: 0, question_count: 0, can_delete: false };
    expect(editWarnings({ id: 1, name: 'Quiz', weight: 10, usage }, { name: 'Quiz', weight: '10', isFinal: false, isTest: true }))
      .toEqual(['14 exams use this type. They will move to the Tests tab.']);
  });

  it('names a repeated test by its month', () => {
    expect(suggestTestName('Monthly Test', '2026-03-09')).toBe('Monthly Test March 2026');
    expect(suggestTestName('Monthly Test', '')).toBe('Monthly Test');
  });
});
