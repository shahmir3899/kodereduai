import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, within, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '../../../test/utils'
import ExamsPage from '../ExamsPage'

// Class names and their order come from the server (backend/examinations/class_names.py); the page shows
// them as sent, and an exam keeps the section it was made for.

const mockUpdateExam = vi.fn()
const empty = () => Promise.resolve({ data: [] })

vi.mock('../../../contexts/AuthContext', () => ({
  useAuth: () => ({ user: { id: 1 }, activeSchool: { id: 1 }, isSchoolAdmin: true, isPrincipal: false, effectiveRole: 'SCHOOL_ADMIN' }),
}))
vi.mock('../../../contexts/AcademicYearContext', () => ({
  useAcademicYear: () => ({ activeAcademicYear: { id: 1, name: '2026-27' }, currentTerm: null, hasAcademicYear: true }),
}))
vi.mock('../../../hooks/useSessionClasses', () => ({
  useSessionClasses: () => ({ sessionClasses: [{ id: 21, class_obj: 2, label: 'Class 2 - A' }, { id: 22, class_obj: 2, label: 'Class 2 - B' }] }),
}))

const exam = (id, class_obj, session_class, class_name) => ({
  id, class_obj, session_class, class_name, name: `Term 1 - ${class_name}`, academic_year: 1, exam_type: 5, exam_group: 9,
  status: 'SCHEDULED', is_active: true, subjects_count: 1, fail_threshold_subjects: 3,
})

vi.mock('../../../services/api', () => {
  const stub = (over) => new Proxy(over, { get: (t, k) => t[k] || empty })
  return {
    examinationsApi: stub({
      getExamGroups: () => Promise.resolve({ data: [{
        id: 9, name: 'Term 1', exam_type_name: 'Term', is_active: true, exam_type: 5, academic_year: 1,
        exams: [exam(1, 1, null, 'Junior 1'), exam(2, 2, 21, 'Class 2 - A'), exam(3, 2, 22, 'Class 2 - B')],
      }] }),
      getExamSubjects: () => Promise.resolve({ data: [{ id: 70, subject: 7, subject_name: 'Maths' }] }),
      updateExam: (...args) => mockUpdateExam(...args),
    }),
    academicsApi: stub({
      getClassSubjects: () => Promise.resolve({ data: [
        { id: 1, subject: 7, subject_name: 'Maths', session_class: 22 },
        { id: 2, subject: 8, subject_name: 'Arabic', session_class: 21 },
        { id: 3, subject: 9, subject_name: 'Urdu', session_class: 22 },
      ] }),
    }),
    sessionsApi: stub({}), classesApi: stub({}), questionPaperApi: stub({}),
  }
})

describe('ExamsPage classes', () => {
  beforeEach(() => mockUpdateExam.mockReset().mockResolvedValue({ data: {} }))

  it('lists the class exams as the server names and orders them', async () => {
    const user = userEvent.setup()
    renderWithProviders(<ExamsPage />)
    await user.click(await screen.findByText('Term 1'))
    const rows = within((await screen.findAllByRole('table'))[0]).getAllByRole('row').slice(1)
    expect(rows.map(r => within(r).getAllByRole('cell')[0].textContent)).toEqual(['Junior 1', 'Class 2 - A', 'Class 2 - B'])
  })

  it("edits a section's exam with that section's name and subjects", async () => {
    const user = userEvent.setup()
    renderWithProviders(<ExamsPage />)
    await user.click(await screen.findByText('Term 1'))
    const row = within((await screen.findAllByRole('table'))[0]).getAllByRole('row')[3]
    await user.click(within(row).getByRole('button', { name: 'Edit' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Class 2 - B')).toBeInTheDocument()
    expect(await within(dialog).findByText('Urdu')).toBeInTheDocument()
    expect(within(dialog).queryByText('Arabic')).not.toBeInTheDocument()

    within(dialog).getByRole('button', { name: 'Update' }).closest('form').noValidate = true
    await user.click(within(dialog).getByRole('button', { name: 'Update' }))
    await waitFor(() => expect(mockUpdateExam).toHaveBeenCalledWith(3, expect.objectContaining({ class_obj: '2' })))
  })
})
