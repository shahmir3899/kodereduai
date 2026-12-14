import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { renderWithProviders } from '../../../test/utils'
import ClearMarksModal from '../ClearMarksModal'

const mockClear = vi.fn()
vi.mock('../../../services/api', () => ({
  examinationsApi: { clearExamMarks: (...args) => mockClear(...args) },
}))

const exam = { id: 9, name: 'Math Test', marks_entered_count: 34 }

describe('ClearMarksModal', () => {
  // Braces on purpose: mockReset() returns the mock, and a function returned from beforeEach runs as cleanup.
  beforeEach(() => { mockClear.mockReset() })

  it('stays locked until the exam name is typed exactly', async () => {
    renderWithProviders(<ClearMarksModal exam={exam} onClose={() => {}} onCleared={() => {}} />)
    const button = screen.getByRole('button', { name: 'Clear all marks' })
    expect(button).toBeDisabled()
    await userEvent.type(screen.getByPlaceholderText('Math Test'), 'Math')
    expect(button).toBeDisabled()
    await userEvent.type(screen.getByPlaceholderText('Math Test'), ' Test')
    expect(button).toBeEnabled()
  })

  it('clears and reports how many marks went', async () => {
    mockClear.mockResolvedValue({ data: { marks_removed: 34 } })
    const onCleared = vi.fn()
    renderWithProviders(<ClearMarksModal exam={exam} onClose={() => {}} onCleared={onCleared} />)
    await userEvent.type(screen.getByPlaceholderText('Math Test'), 'Math Test')
    await userEvent.click(screen.getByRole('button', { name: 'Clear all marks' }))
    await waitFor(() => expect(onCleared).toHaveBeenCalledWith(34))
    expect(mockClear).toHaveBeenCalledWith(9, 'Math Test')
  })

  it("shows the server's reason when it refuses", async () => {
    mockClear.mockImplementation(() => Promise.reject(Object.assign(new Error('403'), {
      response: { status: 403, data: { detail: 'Only School Admins can perform this action.' } },
    })))
    renderWithProviders(<ClearMarksModal exam={exam} onClose={() => {}} onCleared={() => {}} />)
    await userEvent.type(screen.getByPlaceholderText('Math Test'), 'Math Test')
    await userEvent.click(screen.getByRole('button', { name: 'Clear all marks' }))
    expect(await screen.findByText('Only School Admins can perform this action.')).toBeInTheDocument()
  })
})
