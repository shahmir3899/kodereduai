import { describe, expect, it } from 'vitest'
import { classLabel, entryFormClassIds } from '../calendar/calendarUtils'

// Section ids and master class ids are unrelated numbers; here section 5 is not master class 5.
const sections = [
  { id: 10, class_obj: 1, display_name: 'Playgroup', section: '' },
  { id: 15, class_obj: 5, display_name: 'Class 2', section: 'A' },
  { id: 22, class_obj: 5, display_name: 'Class 2', section: 'B' },
]

describe('entryFormClassIds', () => {
  it('ticks the sections of a saved class', () => {
    expect(entryFormClassIds({ class_ids: [1, 5] }, sections)).toEqual(['10', '15', '22'])
  })
  it('ticks only the section an entry is narrowed to', () => {
    expect(entryFormClassIds({ class_ids: [1, 5], session_class_ids: [22] }, sections)).toEqual(['10', '22'])
  })
  it('keeps master ids when there is no academic year', () => {
    expect(entryFormClassIds({ class_ids: [5] }, null)).toEqual(['5'])
  })
  it('tells two sections of a class apart', () => {
    expect(sections.map(classLabel)).toEqual(['Playgroup', 'Class 2 - A', 'Class 2 - B'])
  })
})
