import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen } from '@testing-library/react'
import { renderWithProviders } from '../../../test/utils'
import FeeGenerationSurface from '../FeeGenerationSurface'
import { financeApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({ financeApi: { previewGeneration: vi.fn() } }))
vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ activeSchool: { id: 1 } }) }))
vi.mock('../../../hooks/useSessionClasses', () => ({ useSessionClasses: () => ({ sessionClasses: [] }) }))

const preview = (missing) => ({
  data: { will_create: 0, already_exist: 16, total_amount: 0, no_fee_structure: 0, not_enrolled: 0, categories: [], missing_kuickpay_numbers: missing },
})

function renderSurface(mutation) {
  renderWithProviders(
    <FeeGenerationSurface
      mode="inline" month={12} year={2026} classList={[]}
      monthlyMutation={mutation} annualMutation={{}}
      monthlyCategories={[{ id: 1, name: 'Tuition', is_active: true }]}
    />,
  )
  fireEvent.click(screen.getByRole('checkbox', { name: /Tuition/ }))
}

describe('Generate Fee Records: missing Kuickpay numbers', () => {
  let mutation
  beforeEach(() => {
    vi.clearAllMocks()
    mutation = { trigger: vi.fn(), issueOnly: vi.fn(), retry: vi.fn(), reset: vi.fn(), isRunning: false, progress: { phase: 'idle' } }
  })

  it('offers to issue numbers for existing records that have none', async () => {
    financeApi.previewGeneration.mockResolvedValue(preview(16))
    renderSurface(mutation)
    expect(await screen.findByText(/16 students have December 2026 records but no Kuickpay number/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Issue missing numbers' }))
    expect(mutation.issueOnly).toHaveBeenCalledWith(expect.objectContaining({ month: 12, year: 2026 }))
    expect(mutation.trigger).not.toHaveBeenCalled()
  })

  it('shows nothing when every record has a number', async () => {
    financeApi.previewGeneration.mockResolvedValue(preview(0))
    renderSurface(mutation)
    expect(await screen.findByText(/16 already exist/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Issue missing numbers' })).toBeNull()
  })

  it('after a run, moves the page to the generated month and offers its vouchers', async () => {
    financeApi.previewGeneration.mockResolvedValue(preview(0))
    const onMonthlyDone = vi.fn()
    const onPrintVouchers = vi.fn()
    mutation.progress = { phase: 'done', fees: { done: 16, total: 16 }, bills: { done: 0, total: 0, enabled: false }, result: { created: 16 }, billCounts: {} }
    renderWithProviders(
      <FeeGenerationSurface
        mode="inline" month={12} year={2026} classList={[]}
        monthlyMutation={mutation} annualMutation={{}} monthlyCategories={[]}
        onMonthlyDone={onMonthlyDone} onPrintVouchers={onPrintVouchers}
      />,
    )
    expect(onMonthlyDone).toHaveBeenCalledWith({ month: 12, year: 2026 })
    fireEvent.click(screen.getByRole('button', { name: 'Print vouchers for December 2026' }))
    expect(onPrintVouchers).toHaveBeenCalledWith({ month: 12, year: 2026 })
  })
})
