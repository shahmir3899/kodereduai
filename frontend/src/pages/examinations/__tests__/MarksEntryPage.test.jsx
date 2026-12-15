import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Link, MemoryRouter, Route, Routes } from 'react-router-dom'

const h = vi.hoisted(() => ({ marks: {}, exam: {}, bulk: null, announce: null, admin: true, showError: null }))
const mark = (student, marks_obtained) => ({ student, marks_obtained, is_absent: false, remarks: '' })

vi.mock('../../../services/api', () => ({
  examinationsApi: {
    getExamTypes: async () => ({ data: [{ id: 1, name: 'Term' }] }),
    getExam: async (id) => ({ data: { ...h.exam, id: Number(id), exam_type: 1 } }),
    // As on the server: the counts come only when asked for.
    getExams: async (params) => ({ data: [params.include_marks_status ? h.exam : { ...h.exam, marks_entered_count: 0, marks_entry_complete: false }, { ...h.exam, id: 6, name: 'Section B exam', session_class: 92 }] }),
    getExamSubjects: async () => ({ data: [
      { id: 11, subject: 1, subject_name: 'English', total_marks: 50, passing_marks: 20 },
      { id: 12, subject: 2, subject_name: 'Maths', total_marks: 50, passing_marks: 20 },
    ] }),
    getMarks: async ({ exam_subject }) => ({ data: await h.marks[exam_subject]() }),
    bulkEntryMarks: (data) => h.bulk(data),
    announceExamResults: (id) => h.announce(id),
  },
  studentsApi: { getStudents: async () => ({ data: [{ id: 1, name: 'Ali', roll_number: '1' }, { id: 2, name: 'Sara', roll_number: '2' }] }) },
}))
vi.mock('../../../contexts/AcademicYearContext', () => ({ useAcademicYear: () => ({ activeAcademicYear: { id: 3 } }) }))
vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ isSchoolAdmin: h.admin }) }))
vi.mock('../../../components/Toast', () => ({ useToast: () => ({ showSuccess: vi.fn(), showError: h.showError }) }))
vi.mock('../../../components/ClassSelector', () => ({ default: ({ value }) => <p>class:{value}</p> }))
vi.mock('../../../components/teacher/TeacherScopeSummary', () => ({ default: () => null }))
vi.mock('../../../components/teacher/TeacherScopeBadge', () => ({
  default: () => null, TeacherScopeHint: () => null,
  useTeacherScopeLookup: () => ({ classifyScope: () => null, isTeacherEnabled: false }),
}))
const sections = [{ id: 91, class_obj: 9 }, { id: 92, class_obj: 9 }]
vi.mock('../../../hooks/useSessionClasses', () => ({ useSessionClasses: () => ({ sessionClasses: sections }) }))
vi.mock('../../../hooks/useTeacherScopedClasses', () => ({ default: () => ({ isTeacher: false, showAllOption: true }) }))

import MarksEntryPage from '../MarksEntryPage'

const box = (name) => screen.findAllByLabelText(`Marks for ${name}`).then((all) => all[0])
const type = async (name, value) => fireEvent.change(await box(name), { target: { value } })
const saveButton = () => screen.getAllByRole('button', { name: /Save All Marks|to save/ })[0]
const subject = () => screen.getAllByRole('combobox')[2]
const pickSubject = async (id) => {
  await waitFor(() => expect(within(subject()).queryAllByRole('option').length).toBe(3))
  fireEvent.change(subject(), { target: { value: String(id) } })
}
const open = () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/marks?exam=5']}>
        <Link to="/other">Other page</Link>
        <Routes><Route path="/marks" element={<MarksEntryPage />} /><Route path="/other" element={<p>The other page</p>} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  h.exam = { id: 5, name: 'Mid', class_obj: 9, class_name: 'Class 1', session_class: null, academic_year: 3, status: 'SCHEDULED',
    marks_entered_count: 3, marks_expected_count: 4, marks_entry_complete: false }
  h.marks = { 11: async () => [mark(1, 40), mark(2, 41)], 12: async () => [] }
  h.bulk = vi.fn(async () => ({ data: { errors: [] } }))
  h.announce = vi.fn(async () => ({ data: {} }))
  h.showError = vi.fn()
  h.admin = true
})

describe('opening', () => {
  it('opens the exam in the address, and hides another section\'s exam', async () => {
    open()
    await waitFor(() => expect(screen.getAllByRole('combobox')[1].value).toBe('5'))
    expect(screen.getByText('class:91')).toBeInTheDocument()
    expect(screen.queryByText('Section B exam')).toBeNull()
  })
})

describe('never the wrong marks', () => {
  it('does not show the last subject\'s marks while the next one loads', async () => {
    h.marks[12] = () => new Promise(() => {})
    open()
    await pickSubject(11)
    expect((await box('Ali')).value).toBe('40')
    await pickSubject(12)
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByLabelText('Marks for Ali')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Save All Marks' })).toBeNull()
  })

  it('a failed load offers Retry, not blank boxes to save', async () => {
    let ok = false
    h.marks[11] = async () => { if (!ok) throw new Error('offline'); return [mark(1, 40)] }
    open()
    await pickSubject(11)
    const retry = await screen.findByRole('button', { name: 'Retry' })
    expect(screen.queryByLabelText('Marks for Ali')).toBeNull()
    ok = true
    fireEvent.click(retry)
    expect((await box('Ali')).value).toBe('40')
  })

  it('sends only the student that changed, and nothing until something has', async () => {
    open()
    await pickSubject(11)
    await box('Ali')
    expect(saveButton()).toBeDisabled()
    await type('Sara', '45')
    fireEvent.click(saveButton())
    await waitFor(() => expect(h.bulk).toHaveBeenCalled())
    expect(h.bulk.mock.calls[0][0]).toEqual({ exam_subject_id: 11, marks: [{ student_id: 2, marks_obtained: 45, is_absent: false, remarks: '' }] })
  })

  it('a mark above the maximum stops Save and says why', async () => {
    open()
    await pickSubject(11)
    await type('Ali', '60')
    expect(screen.getAllByText('Max 50').length).toBeGreaterThan(0)
    expect(saveButton()).toBeDisabled()
  })

  it('a refused row keeps its typing and can be saved again; the others show what the server has', async () => {
    let reads = 0
    h.marks[11] = async () => (reads++ ? [mark(1, 40), mark(2, 45)] : [mark(1, 40), mark(2, 41)])
    h.bulk = vi.fn(async () => ({ data: { errors: [{ student_id: 1, error: 'Refused.' }] } }))
    open()
    await pickSubject(11)
    await type('Ali', '30')
    await type('Sara', '45')
    fireEvent.click(saveButton())
    await waitFor(() => expect(h.showError).toHaveBeenCalledWith(expect.stringContaining('Ali: Refused.')))
    await waitFor(() => expect(reads).toBe(2))
    expect((await box('Ali')).value).toBe('30')
    fireEvent.click(saveButton())
    await waitFor(() => expect(h.bulk).toHaveBeenCalledTimes(2))
    expect(h.bulk.mock.calls[1][0].marks.map((m) => m.student_id)).toEqual([1])
  })
})

describe('decimals and question marks', () => {
  it('saves any decimal as typed, with a comma too, and refuses a third one', async () => {
    open()
    await pickSubject(11)
    await type('Ali', '2,7')
    await type('Sara', '.5')
    fireEvent.click(saveButton())
    await waitFor(() => expect(h.bulk).toHaveBeenCalled())
    expect(h.bulk.mock.calls[0][0].marks.map((m) => m.marks_obtained)).toEqual([2.7, 0.5])
    await type('Ali', '2.125')
    expect(screen.getAllByText('Use at most 2 decimals').length).toBeGreaterThan(0)
  })

  it('keeping the question marks puts the old total back and saves nothing', async () => {
    h.marks[11] = async () => [{ ...mark(1, 48.5), question_marks: { a: 48.5 } }, mark(2, 41)]
    open()
    await pickSubject(11)
    expect((await screen.findAllByText('By question: 48.5')).length).toBeGreaterThan(0)
    await type('Ali', '49')
    await type('Sara', '42')
    fireEvent.click(saveButton())
    expect(await screen.findByText(/Ali: 48.5 → 49/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Keep question marks' }))
    await waitFor(async () => expect((await box('Ali')).value).toBe('48.5'))
    expect((await box('Sara')).value).toBe('42')
    expect(h.bulk).not.toHaveBeenCalled()
  })
})

describe('leaving with unsaved marks', () => {
  it('asks before another subject or another page', async () => {
    open()
    await pickSubject(11)
    await type('Ali', '30')
    await pickSubject(12)
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect((await box('Ali')).value).toBe('30')
    fireEvent.click(screen.getByText('Other page'))
    fireEvent.click(await screen.findByRole('button', { name: 'Leave' }))
    expect(await screen.findByText('The other page')).toBeInTheDocument()
  })
})

describe('announce results', () => {
  it('is off until every mark is in', async () => {
    open()
    expect(await screen.findByRole('button', { name: 'Announce Results' })).toBeDisabled()
    expect(screen.getByText('3 of 4')).toBeInTheDocument()
  })

  it('announces this exam after asking, but not over unsaved marks', async () => {
    h.exam.marks_entry_complete = true
    open()
    await pickSubject(11)
    await type('Ali', '30')
    expect(screen.getByRole('button', { name: 'Announce Results' })).toBeDisabled()
    await type('Ali', '40')
    fireEvent.click(saveButton())
    await waitFor(() => expect(screen.getByRole('button', { name: 'Announce Results' })).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'Announce Results' }))
    const dialog = await screen.findByRole('dialog')
    expect(h.announce).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Announce Results' }))
    await waitFor(() => expect(h.announce).toHaveBeenCalledWith(5))
  })

  it('teachers see the count but no button', async () => {
    h.admin = false
    open()
    expect(await screen.findByText('3 of 4')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Announce Results' })).toBeNull()
  })

  it('says so once announced', async () => {
    h.exam.status = 'PUBLISHED'
    open()
    expect(await screen.findByText('Results announced')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Announce Results' })).toBeNull()
  })
})
