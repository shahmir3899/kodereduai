import { describe, it, expect, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import QuestionPaperBuilderPage from '../QuestionPaperBuilderPage'
import { renderWithProviders } from '../../../test/utils'

// Findings S1 and W3: a saved paper that fails to load, and a refused Ready.
const api = vi.hoisted(() => ({
  getExamPaper: vi.fn(), updateExamPaper: vi.fn(), ensureDraft: vi.fn(), autosaveDraft: vi.fn(),
  getCoverageStats: vi.fn().mockResolvedValue({ data: {} }),
}))
vi.mock('react-router-dom', async (importOriginal) => ({
  ...(await importOriginal()), useNavigate: () => vi.fn(), useLocation: () => ({ state: {} }), useParams: () => ({ paperId: '1' }),
}))
vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ activeSchool: { id: 1 }, user: { id: 1 } }) }))
vi.mock('../../../components/Toast', () => ({ useToast: () => ({ showError: vi.fn(), showSuccess: vi.fn() }) }))
vi.mock('../../../contexts/AcademicYearContext', () => ({ useAcademicYear: () => ({ activeAcademicYear: { id: 1 } }) }))
vi.mock('../../../hooks/useSessionClasses', () => ({ useSessionClasses: () => ({ sessionClasses: [] }) }))
vi.mock('../../../hooks/useClassSubjects', () => ({ useClassSubjects: () => ({ subjects: [{ id: 1, name: 'Science' }], isLoading: false }) }))
vi.mock('../../../hooks/useTeacherScopedClasses', () => ({ default: () => ({ showAllOption: false, classOptions: [] }) }))
vi.mock('../../../components/ClassSelector', () => ({ default: () => <select aria-label="Class" /> }))
vi.mock('../ImageCapturePaperTab', () => ({ default: () => null }))
vi.mock('../blocks/BlockPaperEditor', () => ({ default: ({ mode }) => <div data-testid="editor">{mode}</div> }))
vi.mock('../../../services/api', () => ({
  questionPaperApi: api, lmsApi: {}, examinationsApi: { getExams: vi.fn().mockResolvedValue({ data: { results: [] } }) },
}))

const paper = { data: { id: 1, status: 'DRAFT', class_obj: 1, subject: 1, paper_title: 'Term Paper', paper_questions: [] } }

describe('opening a saved paper', () => {
  it('shows an error and Try again instead of an empty form, saves nothing, then opens on Fill questions', async () => {
    api.getExamPaper.mockRejectedValue(new Error('away'))
    renderWithProviders(<QuestionPaperBuilderPage />)
    await screen.findByText(/The paper could not be opened/, {}, { timeout: 5000 })
    expect(screen.queryByText('Paper Setup')).toBeNull()
    expect(screen.queryByLabelText('Status')).toBeNull()
    expect(Object.keys(localStorage).filter((key) => key.startsWith('paper_builder'))).toEqual([])
    api.getExamPaper.mockResolvedValue(paper)
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect((await screen.findByTestId('editor')).textContent).toBe('fill')
    expect(api.ensureDraft).not.toHaveBeenCalled()
    expect(api.autosaveDraft).not.toHaveBeenCalled()
  })

  it('lists which questions are still to fill when Ready is refused', async () => {
    api.getExamPaper.mockResolvedValue(paper)
    api.updateExamPaper.mockRejectedValue({ response: { data: { status: ['Some questions are still to fill.', 'Still to fill: Question 1: Text'] } } })
    renderWithProviders(<QuestionPaperBuilderPage />)
    await userEvent.selectOptions(await screen.findByLabelText('Status'), 'READY')
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Question 1: Text'))
  })
})
