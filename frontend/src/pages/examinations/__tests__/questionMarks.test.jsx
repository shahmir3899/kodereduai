import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import QuestionMarksGrid from '../QuestionMarksGrid'
import { markError, parseMarksSheet, questionPayload, rowState, rowsLosingQuestionMarks } from '../questionMarks'

let wide = true
vi.mock('../../../hooks/useMediaQuery', () => ({ useMediaQuery: () => wide }))

const scheme = [{ key: 'a', label: '1', title: 'Blanks', max: 5 }, { key: 'b', label: '2(a)', title: 'Sums', max: 10 }]
const row = (id, extra = {}) => ({
  student_id: id, student_name: `Student ${id}`, student_roll: String(id), question_marks: {}, has_question_marks: false,
  marks_obtained: '', saved_total: '', is_absent: false, remarks: '', dirty: false, ...extra,
})

describe('question marks rules', () => {
  it('adds up, and counts 0 as a mark', () => {
    expect(rowState({ a: '0', b: '7.5' }, scheme)).toEqual({ sum: 7.5, left: 0, complete: true, invalid: false })
    expect(rowState({ a: '2' }, scheme)).toMatchObject({ left: 1, complete: false })
    expect(rowState({ a: '6', b: '1' }, scheme)).toMatchObject({ invalid: true, complete: false })
    expect(markError('x', 5) && markError('-1', 5) && markError('5.1', 5)).toBeTruthy()
    expect(markError('', 5)).toBe('')
    for (const ok of ['2.1', '2.25', '2.7', '.5', '2.']) expect(markError(ok, 5)).toBe('')
    expect(markError('2.125', 5)).toBe('Use at most 2 decimals')
  })

  it('sends only changed rows, without blanks', () => {
    const rows = [
      row(1), row(2, { dirty: true, question_marks: { a: '0', b: '' }, remarks: 'ok' }), row(3, { dirty: true, is_absent: true }),
      row(4, { question_marks: { a: '1', b: '1' }, saved_total: '2.00' }), row(5, { question_marks: { a: '0', b: '0' } }),
    ]
    expect(questionPayload(rows, scheme)).toEqual([
      { student_id: 2, is_absent: false, remarks: 'ok', question_marks: { a: 0 } },
      { student_id: 3, is_absent: true, remarks: '', marks_obtained: null },
      { student_id: 5, is_absent: false, remarks: '', question_marks: { a: 0, b: 0 } },
    ])
  })

  it('knows whose question marks a total would remove', () => {
    const saved = { has_question_marks: true, saved_total: '12.00' }
    const rows = [row(1, { ...saved, marks_obtained: '12' }), row(2, { ...saved, marks_obtained: '13' }), row(3, { ...saved, is_absent: true }), row(4, { marks_obtained: '9' })]
    expect(rowsLosingQuestionMarks(rows).map((r) => r.student_id)).toEqual([2, 3])
  })

  it('reads the Excel template by position', () => {
    const head = [['Marks'], ['Info']]
    const byQuestion = parseMarksSheet([...head, ['exam_subject_id', '9', '', 'question:a', 'question:b'], [],
      [7, 1, 'Ali', '', '', '', '', ''], [8, 2, 'Sara', 3, 0, 3, '', 'Good'], [9, 3, 'Zed', 1, 1, 2, 'y', ''], ['', '', '']])
    expect(byQuestion).toMatchObject({ examSubjectId: '9', keys: ['a', 'b'] })
    expect(byQuestion.students.map((s) => [s.student_id, s.question_marks, s.is_absent, s.remarks])).toEqual([
      [7, { a: '', b: '' }, false, ''], [8, { a: '3', b: '0' }, false, 'Good'], [9, {}, true, '']])
    const totals = parseMarksSheet([...head, ['exam_subject_id', '9'], [], [7, 1, 'Ali', '', '', ''], [8, 2, 'Sara', 44, 'N', 'Hi']])
    expect(totals.keys).toEqual([])
    expect(totals.students.map((s) => [s.marks_obtained, s.remarks])).toEqual([['', ''], ['44', 'Hi']])
  })
})

describe('QuestionMarksGrid', () => {
  const show = (props = {}) => {
    const onMark = vi.fn()
    const onAbsent = vi.fn()
    render(<QuestionMarksGrid scheme={scheme} total={15} passing={5} onMark={onMark} onAbsent={onAbsent} {...props} />)
    return { onMark, onAbsent }
  }

  it('on a computer: types, moves and shows what is left', () => {
    wide = true
    const { onMark } = show({ rows: [row(1, { question_marks: { a: '4' }, saved_total: '9.00' }), row(2, { is_absent: true }), row(3)] })
    expect(screen.getByText('1 left; saved total 9')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Student 3, question 1/), { target: { value: '5' } })
    expect(onMark).toHaveBeenCalledWith(3, 'a', '5')
    const last = screen.getByLabelText(/Student 1, question 2\(a\)/)
    last.focus()
    fireEvent.keyDown(last, { key: 'Enter' }) // the absent student is skipped
    expect(screen.getByLabelText(/Student 3, question 1/)).toHaveFocus()
    fireEvent.keyDown(document.activeElement, { key: 'ArrowUp' })
    expect(screen.getByLabelText(/Student 1, question 1/)).toHaveFocus()
  })

  it('on a phone: one student at a time', () => {
    wide = false
    const { onAbsent } = show({ rows: [row(1), row(2)] })
    expect(screen.getByLabelText(/Student 1, question 1/)).toBeInTheDocument()
    expect(screen.queryByLabelText(/Student 2, question 1/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByLabelText(/Student 2, question 1/)).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Absent'))
    expect(onAbsent).toHaveBeenCalledWith(2, true)
  })
})
