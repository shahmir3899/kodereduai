import { screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderWithProviders } from '../../../test/utils'
import ResultsPage from '../ResultsPage'
import ReportCardPage from '../ReportCardPage'

// A manager reads results and downloads report cards, and changes nothing.
const role = vi.hoisted(() => ({ current: 'MANAGER' }))
const api = vi.hoisted(() => ({ getCommentJob: vi.fn() }))

vi.mock('../../../contexts/AuthContext', () => ({
  useAuth: () => ({
    isManager: role.current === 'MANAGER', isSchoolAdmin: role.current === 'SCHOOL_ADMIN', isTeacher: false,
    activeSchool: { id: 1 }, effectiveRole: role.current,
  }),
}))
vi.mock('../../../components/Toast', () => ({ useToast: () => ({ showSuccess: vi.fn(), showError: vi.fn() }) }))
vi.mock('../../../contexts/AcademicYearContext', () => ({ useAcademicYear: () => ({ activeAcademicYear: { id: 1 } }) }))
vi.mock('../../../hooks/useSessionClasses', () => ({
  useSessionClasses: () => ({ sessionClasses: [{ id: 5, class_obj: 2, display_name: 'Class 2', section: 'A' }], isLoading: false }),
}))
vi.mock('../../../components/ClassSelector', () => ({
  default: ({ value, onChange }) => (
    <select aria-label="class" value={value || ''} onChange={onChange}><option value="">-</option><option value="5">Class 2 - A</option></select>
  ),
}))
const exam = { id: 9, name: 'Mid Term', exam_type: 1, start_date: '2025-09-01', end_date: '2025-09-05', is_test: false }
vi.mock('../../../services/api', () => ({
  examinationsApi: {
    getExams: () => Promise.resolve({ data: { results: [exam] } }),
    getExamResults: () => Promise.resolve({ data: [{
      student_id: 3, student_name: 'Ali', roll_number: '1', rank: 1, total_obtained: 80, total_possible: 100, percentage: 80,
      is_pass: true, grade: 'A', overall_comment: 'Keep it up',
      marks: [{ subject_id: 7, subject_name: 'Maths', marks_obtained: 80, total_marks: 100, is_absent: false, ai_comment: 'Strong work' }],
    }] }),
    getCommentJob: api.getCommentJob,
    getReportCard: () => new Promise(() => {}),
  },
  sessionsApi: {
    getAcademicYears: () => Promise.resolve({ data: { results: [{ id: 1, name: '2025-26' }] } }),
    getEnrollments: () => Promise.resolve({ data: { results: [{ id: 30, student: 3, student_name: 'Ali', roll_number: '1' }] } }),
  },
  schoolsApi: { getMySchool: () => Promise.resolve({ data: {} }) },
  attendanceApi: {},
}))

beforeEach(() => { api.getCommentJob.mockReset().mockResolvedValue({ data: {} }) })

async function openResults() {
  renderWithProviders(<ResultsPage />)
  fireEvent.change(screen.getByLabelText('class'), { target: { value: '5' } })
  const option = await screen.findByRole('option', { name: /Mid Term/ })
  fireEvent.change(option.closest('select'), { target: { value: '9' } })
  const names = await screen.findAllByText('Ali')
  fireEvent.click(names.find((n) => n.closest('tr'))) // not the topper line
}

describe('Results page', () => {
  it('shows a manager marks and comments with nothing to change', async () => {
    role.current = 'MANAGER'
    await openResults()
    expect(screen.getAllByText('Strong work').length).toBeGreaterThan(0)
    expect(screen.getAllByText('80 / 100').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Keep it up').length).toBeGreaterThan(0)
    for (const name of [/generate/i, /^edit$/i, /^write$/i]) expect(screen.queryByRole('button', { name })).toBeNull()
    expect(api.getCommentJob).not.toHaveBeenCalled()
  })

  it('keeps the comment tools for an admin', async () => {
    role.current = 'SCHOOL_ADMIN'
    await openResults()
    expect(screen.getByRole('button', { name: 'Generate Comments' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Edit' }).length).toBeGreaterThan(0)
  })
})

describe('Report Cards page', () => {
  const open = async () => {
    renderWithProviders(<ReportCardPage />)
    fireEvent.change(await screen.findByLabelText('class'), { target: { value: '5' } })
    return screen.findByRole('button', { name: /Download all \(1\)/ })
  }

  it('gives a manager the class download but no class edit', async () => {
    role.current = 'MANAGER'
    const download = await open()
    await waitFor(() => expect(download).toBeEnabled())
    expect(screen.queryByRole('button', { name: /Class bulk edit/ })).toBeNull()
  })

  it('keeps class edit for an admin', async () => {
    role.current = 'SCHOOL_ADMIN'
    await open()
    expect(screen.getByRole('button', { name: /Class bulk edit/ })).toBeInTheDocument()
  })
})
