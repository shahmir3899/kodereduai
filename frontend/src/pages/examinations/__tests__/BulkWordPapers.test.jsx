import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import BulkWordPapers from '../BulkWordPapers'
import { examinationsApi, questionPaperApi } from '../../../services/api'

vi.mock('../../../contexts/AcademicYearContext', () => ({ useAcademicYear: () => ({ activeAcademicYear: { id: 1 } }) }))
vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ isTeacher: false, activeSchool: { id: 1 } }) }))
const oneSection = [{ id: 11, class_obj: 4, class_obj_name: 'Class 4', display_name: 'Class 4', label: 'Class 4' }]
let mockSections = oneSection
vi.mock('../../../hooks/useSessionClasses', () => ({ useSessionClasses: () => ({ sessionClasses: mockSections }) }))
vi.mock('../../../hooks/useClassSubjects', () => ({ useClassSubjects: (id) => ({ subjects: id ? [{ id: 7, name: 'English' }, { id: 8, name: 'Urdu' }] : [], isLoading: false }) }))
vi.mock('../../../components/Toast', () => ({ useToast: () => ({ showError: vi.fn(), showSuccess: vi.fn() }) }))
vi.mock('../blocks/BlockScanReview', () => ({ default: ({ result, onAccept, onReadWithAI }) => (
  <>
    <button type="button" onClick={() => onAccept(result.blocks)}>Save it</button>
    {onReadWithAI && <button type="button" onClick={onReadWithAI}>AI please</button>}
  </>
) }))
vi.mock('../../../services/api', () => ({
  examinationsApi: { getExamSubjects: vi.fn() },
  lmsApi: { getMyLessonPlanClasses: vi.fn() },
  attendanceApi: {}, sessionsApi: {},
  questionPaperApi: {
    getPaperAiStatus: vi.fn(), inspectWordPaper: vi.fn(), uploadWordPaper: vi.fn(), getPaperGroupStatus: vi.fn(), getExamPaperStatus: vi.fn(), ensureDraft: vi.fn(),
    saveDocument: vi.fn(), confirmPaperUpload: vi.fn(), getPaperMarking: vi.fn(), savePaperMarking: vi.fn(),
  },
}))

const files = [new File(['a'], 'a.docx'), new File(['b'], 'b.docx')]
const show = () => render(<QueryClientProvider client={new QueryClient()}><BulkWordPapers files={files} onDone={vi.fn()} /></QueryClientProvider>)

describe('BulkWordPapers', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockSections = oneSection
    examinationsApi.getExamSubjects.mockResolvedValue({ data: { results: [
      { id: 70, exam: 5, exam_name: '2nd Term', exam_group: 76, exam_group_name: '2nd Term', class_obj: 4, subject: 7, total_marks: '50.00' },
    ] } })
    questionPaperApi.getPaperAiStatus.mockResolvedValue({ data: { available: true } })
    questionPaperApi.getExamPaperStatus.mockResolvedValue({ data: [] })
    questionPaperApi.inspectWordPaper.mockImplementation(async (f) => ({ data: f.name === 'a.docx' ? { class_obj: 4, subject: 7 } : { class_obj: 4, subject: null } }))
    questionPaperApi.uploadWordPaper.mockImplementation(async (f) => {
      if (f.name === 'b.docx') throw { response: { data: { detail: 'Broken file.' } } }
      return { data: { group_id: 'g' } }
    })
    questionPaperApi.getPaperGroupStatus.mockResolvedValue({ data: { pages: [{ status: 'EXTRACTED', upload_id: 9, free: true }], result: { blocks: [], header: {} } } })
    questionPaperApi.ensureDraft.mockResolvedValue({ data: { id: 33 } })
    questionPaperApi.saveDocument.mockResolvedValue({})
    questionPaperApi.confirmPaperUpload.mockResolvedValue({})
    questionPaperApi.getPaperMarking.mockResolvedValue({ data: { rows: [] } })
    questionPaperApi.savePaperMarking.mockResolvedValue({})
  })

  it('guesses, reads one by one past a bad file, and saves a checked paper linked to its exam', async () => {
    show()
    await waitFor(() => expect(screen.getByLabelText('Subject of a.docx')).toHaveValue('7'))
    expect(await screen.findByText('Choose the class and subject.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Read 2 papers' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Subject of b.docx'), { target: { value: '8' } })
    fireEvent.change(screen.getByRole('combobox', { name: /Exam/ }), { target: { value: '76' } })
    expect(await screen.findByText(/does not have this subject/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Read 2 papers' }))

    expect(await screen.findByText('Broken file.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Read 1 paper' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Check and save' }))
    fireEvent.click(screen.getByText('Save it'))
    expect(await screen.findByRole('link', { name: 'Open paper' })).toHaveAttribute('href', '/examinations/papers/33')
    expect(questionPaperApi.ensureDraft).toHaveBeenCalledWith(expect.objectContaining({
      class_obj: '4', subject: '7', exam: 5, exam_subject: 70, paper_title: '2nd Term - Class 4 - English',
    }))
    expect(questionPaperApi.savePaperMarking).toHaveBeenCalledWith(33, { rows: [], exam_subjects: [70] })
  })

  const sectionOf = (id, section, display) => ({ id, class_obj: 4, class_obj_name: 'Old Class 4', display_name: display, section, label: display })
  it.each([
    ['the class as the list shows it', [sectionOf(11, 'A', 'Class 4')], '2nd Term - Class 4 - English'],
    ['no section names when the class has several', [sectionOf(11, 'A', 'Class 4'), sectionOf(12, 'B', 'Class 4')], '2nd Term - Old Class 4 - English'],
  ])('puts in the paper title %s', async (_, sections, title) => {
    mockSections = sections
    show()
    await waitFor(() => expect(screen.getByLabelText('Subject of a.docx')).toHaveValue('7'))
    fireEvent.change(await screen.findByLabelText('Subject of b.docx'), { target: { value: '8' } })
    fireEvent.change(screen.getByRole('combobox', { name: /Exam/ }), { target: { value: '76' } })
    fireEvent.click(screen.getByRole('button', { name: 'Read 2 papers' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Check and save' }))
    expect(screen.getByText(title)).toBeInTheDocument()
  })

  it('reads a Word file without AI first, and with it when asked', async () => {
    questionPaperApi.inspectWordPaper.mockResolvedValue({ data: { class_obj: 4, subject: 7 } })
    render(<QueryClientProvider client={new QueryClient()}><BulkWordPapers files={[files[0]]} onDone={vi.fn()} /></QueryClientProvider>)
    const read = await screen.findByRole('button', { name: 'Read 1 paper' })
    await waitFor(() => expect(read).toBeEnabled())
    fireEvent.click(read)
    fireEvent.click(await screen.findByRole('button', { name: 'Check and save' }))
    expect(questionPaperApi.uploadWordPaper).toHaveBeenLastCalledWith(files[0], '4', '7', false)
    fireEvent.click(screen.getByText('AI please'))
    questionPaperApi.getPaperGroupStatus.mockResolvedValue({ data: { pages: [{ status: 'EXTRACTED', upload_id: 9, free: false }], result: { blocks: [], header: {} } } })
    fireEvent.click(await screen.findByRole('button', { name: 'Read with AI' }))
    await waitFor(() => expect(questionPaperApi.uploadWordPaper).toHaveBeenLastCalledWith(files[0], '4', '7', true))
    fireEvent.click(await screen.findByRole('button', { name: 'Check and save' }))
    expect(screen.queryByText('AI please')).not.toBeInTheDocument()
  })

  it('offers AI, and never uses it alone, when a file cannot be read without it', async () => {
    questionPaperApi.inspectWordPaper.mockResolvedValue({ data: { class_obj: 4, subject: 7 } })
    questionPaperApi.uploadWordPaper.mockResolvedValue({ data: { group_id: 'g' } })
    questionPaperApi.getPaperGroupStatus.mockResolvedValue({ data: { pages: [{ status: 'FAILED', error_message: 'No questions.', free: true }] } })
    const pdf = new File(['a'], 'a.pdf')
    render(<QueryClientProvider client={new QueryClient()}><BulkWordPapers files={[pdf]} onDone={vi.fn()} /></QueryClientProvider>)
    const read = await screen.findByRole('button', { name: 'Read 1 paper' })
    await waitFor(() => expect(read).toBeEnabled())
    fireEvent.click(read)
    const ai = await screen.findByRole('button', { name: 'Read with AI' })
    expect(questionPaperApi.uploadWordPaper).toHaveBeenCalledTimes(1)
    fireEvent.click(ai)
    await waitFor(() => expect(questionPaperApi.uploadWordPaper).toHaveBeenLastCalledWith(pdf, '4', '7', true))
  })

  it('greys out "Read with AI" when there is no credit', async () => {
    questionPaperApi.inspectWordPaper.mockResolvedValue({ data: { class_obj: 4, subject: 7 } })
    questionPaperApi.uploadWordPaper.mockResolvedValue({ data: { group_id: 'g' } })
    questionPaperApi.getPaperGroupStatus.mockResolvedValue({ data: { pages: [{ status: 'FAILED', error_message: 'No questions.', free: true }] } })
    questionPaperApi.getPaperAiStatus.mockResolvedValue({ data: { available: false } })
    render(<QueryClientProvider client={new QueryClient()}><BulkWordPapers files={[files[0]]} onDone={vi.fn()} /></QueryClientProvider>)
    const read = await screen.findByRole('button', { name: 'Read 1 paper' })
    await waitFor(() => expect(read).toBeEnabled())
    fireEvent.click(read)
    expect(await screen.findByText('AI reading is not available right now.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Read with AI' })).toBeDisabled()
  })

  it('warns about two files for the same paper', async () => {
    questionPaperApi.inspectWordPaper.mockResolvedValue({ data: { class_obj: 4, subject: 7 } })
    show()
    await waitFor(() => expect(screen.getAllByText(/same class and subject/)).toHaveLength(2))
  })
})
