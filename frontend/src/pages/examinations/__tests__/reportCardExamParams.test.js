import { describe, it, expect } from 'vitest'
import { reportCardExamParams } from '../reportCardData'

describe('reportCardExamParams', () => {
  it('asks for the picked section so a sibling section\'s exam copy is not listed', () => {
    expect(reportCardExamParams({ masterClassId: '8', sessionClassId: '22', yearId: '5' })).toEqual({
      class_obj: '8', session_class_id: '22', academic_year: '5', page_size: 9999,
    })
  })

  it('leaves the section out when the class has none picked', () => {
    expect(reportCardExamParams({ masterClassId: '8', sessionClassId: '', yearId: '5' }).session_class_id).toBeUndefined()
  })
})
