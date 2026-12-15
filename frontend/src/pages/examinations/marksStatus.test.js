import { expect, it } from 'vitest'
import { groupReadyText, marksStatus, missingText } from './marksStatus'

const exam = (over = {}) => ({ status: 'SCHEDULED', subjects_count: 5, marks_entered_count: 118, marks_expected_count: 130, marks_entry_complete: false, ...over })

it('says why results can or cannot be announced', () => {
  expect(marksStatus(exam())).toEqual({ text: '12 of 130 marks missing', tone: 'waiting', canList: true })
  expect(marksStatus(exam({ marks_entered_count: 130, marks_entry_complete: true })).text).toBe('Ready to announce')
  expect(marksStatus(exam({ marks_entered_count: 0 }))).toEqual({ text: 'No marks entered yet', tone: 'waiting', canList: false })
  expect(marksStatus(exam({ subjects_count: 0, marks_expected_count: 0 })).text).toBe('No subjects in this exam')
  expect(marksStatus(exam({ marks_entered_count: 0, marks_expected_count: 0 })).text).toBe('No students in this class')
  expect(marksStatus(exam({ status: 'PUBLISHED' })).tone).toBe('done')
})

it('names the ready and waiting classes, leaving out announced ones', () => {
  expect(groupReadyText([
    exam({ class_name: 'Class 1', marks_entry_complete: true }), exam({ class_name: 'Prep' }),
    exam({ class_name: 'Class 2', status: 'PUBLISHED' }),
  ], (e) => e.class_name)).toBe('Ready: Class 1. Not ready: Prep.')
})

it('lists the students left', () => {
  const s = (name, questions_blank = 0) => ({ id: 1, name, questions_blank })
  expect(missingText({ missing_count: 1, students: [s('Ali', 1)] })).toBe('1 student left: Ali (1 question blank)')
  expect(missingText({ missing_count: 6, students: [s('Ali', 2), s('Sara')] })).toBe('6 students left: Ali (2 questions blank), Sara and 4 more')
})
