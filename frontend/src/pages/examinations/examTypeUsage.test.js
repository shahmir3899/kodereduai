import { describe, expect, it } from 'vitest'
import { deleteBlockedText, deleteMessage, editWarnings, examDetail, examsByYear, usageLine } from './examTypeUsage'

const usage = (over = {}) => ({ exam_count: 14, year_count: 2, latest_date: '2026-10-05', removed_count: 0, question_count: 0, can_delete: false, ...over })
const unused = usage({ exam_count: 0, year_count: 0, latest_date: null, can_delete: true })

describe('exam type usage wording', () => {
  it('says where a type is used', () => {
    expect(usageLine(usage())).toBe('Used by 14 exams in 2 years · latest Oct 2026')
    expect(usageLine(usage({ exam_count: 1, year_count: 1, latest_date: null, removed_count: 2 }))).toBe('Used by 1 exam in 1 year · 2 removed')
    expect(usageLine(usage({ exam_count: 0, removed_count: 2 }))).toBe('Only used by 2 removed exams')
    expect(usageLine(unused)).toBe('Not used yet')
  })

  it('blocks delete only when the server would, and stays quiet for an older server', () => {
    expect(deleteBlockedText(usage())).toBe("In use, can't be deleted")
    expect(deleteBlockedText(usage({ exam_count: 0, removed_count: 1 }))).toBe("Used by removed exams, can't be deleted")
    expect(deleteBlockedText(unused)).toBe('')
    expect([usageLine(undefined), deleteBlockedText(undefined)]).toEqual(['', ''])
    expect(deleteMessage('Quiz', undefined)).toBe('Delete "Quiz"?')
    expect(deleteMessage('Quiz', { ...unused, question_count: 12 })).toContain('12 questions in the question bank will lose this label.')
  })

  it('warns only about fields that really change on a used type', () => {
    const saved = { name: 'Mid-Term', weight: '30.00', is_final: false, usage: usage() }
    expect(editWarnings(saved, { name: 'Mid-Term', weight: '30', is_final: false })).toEqual([])
    const all = editWarnings(saved, { name: 'Mid', weight: '40', is_final: true })
    expect(all).toHaveLength(3)
    expect(all[0]).toContain('Weighted Average')
    expect(all[1]).toContain('will show the promotion status')
    expect(all[2]).toBe('The new name will show on all 14 exams.')
    expect(editWarnings({ ...saved, usage: unused }, { name: 'X', weight: '1', is_final: true })).toEqual([])
    expect(editWarnings(null, { name: 'X', weight: '1', is_final: true })).toEqual([])
  })

  it('describes and groups the exams', () => {
    const row = { academic_year_name: '2026-27', start_date: '2026-10-05', end_date: '2026-10-09', class_count: 3 }
    expect(examDetail(row)).toBe('5 Oct 2026 to 9 Oct 2026 · 3 classes')
    expect(examDetail({ ...row, start_date: null, end_date: null, class_count: 0 })).toBe('No dates · no classes left')
    expect(examsByYear([row, row, { ...row, academic_year_name: '2025-26' }]).map((g) => [g.year, g.rows.length])).toEqual([['2026-27', 2], ['2025-26', 1]])
  })
})
