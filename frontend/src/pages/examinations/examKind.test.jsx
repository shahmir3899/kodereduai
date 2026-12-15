import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import { KindOptions, normalizeExamIds, sortForReportCard } from './examKind'

const exam = (id, end_date, is_test = false) => ({ id, name: `E${id}`, end_date, is_test })

describe('exam or test', () => {
  it('puts exams after tests so an exam stays the main one', () => {
    const list = [exam(1, '2025-12-01', true), exam(2, '2025-10-01'), exam(3, '2025-06-01'), exam(4, '2025-05-01', true)]
    expect(sortForReportCard(list).map(e => e.id)).toEqual([4, 1, 3, 2])
  })

  it('starts on the newest exam, never on a test', () => {
    const list = sortForReportCard([exam(1, '2025-12-01', true), exam(2, '2025-10-01')])
    expect(normalizeExamIds([], list)).toEqual(['2'])
    expect(normalizeExamIds(['1', '9'], list)).toEqual(['1'])
    expect(normalizeExamIds([], [exam(1, '2025-12-01', true)])).toEqual([])
  })

  it('shows headings only when both kinds are listed', () => {
    const labels = (items) => [...render(<select><KindOptions items={items} /></select>).container
      .querySelectorAll('optgroup')].map(g => g.label)
    expect(labels([exam(1), exam(2, '', true)])).toEqual(['Exams', 'Tests'])
    expect(labels([exam(1), exam(2)])).toEqual([])
  })
})
