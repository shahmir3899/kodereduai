import { StrictMode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, renderHook, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useBatchedMonthlyGeneration } from '../useBatchedMonthlyGeneration'
import GenerationProgress from '../GenerationProgress'
import { financeApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({
  financeApi: { generateMonthly: vi.fn(), issueKuickpayBills: vi.fn() },
}))

let client
const wrapper = ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>
const payload = { month: 12, year: 2026, monthly_category_ids: [1], class_id: 3 }

describe('useBatchedMonthlyGeneration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  })

  it('runs fee batches, then Kuickpay batches, and sums the results', async () => {
    financeApi.generateMonthly
      .mockResolvedValueOnce({ data: { total: 30, done: 25, next_offset: 25, result: { created: 25 } } })
      .mockResolvedValueOnce({ data: { total: 30, done: 30, next_offset: null, result: { created: 4, skipped: 1 } } })
    financeApi.issueKuickpayBills
      .mockResolvedValueOnce({ data: { enabled: true, total: 29, done: 25, next_offset: 25, counts: { created: 25 } } })
      .mockResolvedValueOnce({ data: { enabled: true, total: 29, done: 29, next_offset: null, counts: { created: 3, unchanged: 1 } } })

    const invalidate = vi.spyOn(client, 'invalidateQueries')
    const { result } = renderHook(() => useBatchedMonthlyGeneration(), { wrapper })
    act(() => result.current.trigger(payload))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))

    const p = result.current.progress
    expect(p.result).toEqual({ created: 29, skipped: 1 })
    expect(p.billCounts).toEqual({ created: 28, unchanged: 1 })
    expect(p.bills).toEqual({ done: 29, total: 29, enabled: true })
    expect(financeApi.generateMonthly).toHaveBeenNthCalledWith(2, expect.objectContaining({ batch_offset: 25, changed_before: true }))
    expect(financeApi.issueKuickpayBills).toHaveBeenCalledWith(expect.objectContaining({ year: 2026, month: 12, class_id: 3, batch_offset: 0 }))
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['feePayments'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['generate-preview'] })
  })

  it('also runs under React StrictMode, as on the dev server', async () => {
    financeApi.generateMonthly.mockResolvedValue({ data: { total: 4, done: 4, next_offset: null, result: { created: 4 } } })
    financeApi.issueKuickpayBills.mockResolvedValue({ data: { enabled: false, total: 0, done: 0, next_offset: null, counts: {} } })
    const strict = ({ children }) => <StrictMode>{wrapper({ children })}</StrictMode>
    const { result } = renderHook(() => useBatchedMonthlyGeneration(), { wrapper: strict })
    act(() => result.current.trigger(payload))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(financeApi.generateMonthly).toHaveBeenCalledTimes(1)
  })

  it('stops on an error and retries from the failed batch', async () => {
    financeApi.generateMonthly
      .mockResolvedValueOnce({ data: { total: 50, done: 25, next_offset: 25, result: { created: 25 } } })
      .mockRejectedValueOnce({ response: { status: 400, data: { detail: 'Period closed' } } })
      .mockResolvedValueOnce({ data: { total: 50, done: 50, next_offset: null, result: { created: 25 } } })
    financeApi.issueKuickpayBills.mockResolvedValue({ data: { enabled: false, total: 0, done: 0, next_offset: null, counts: {} } })

    const { result } = renderHook(() => useBatchedMonthlyGeneration(), { wrapper })
    act(() => result.current.trigger(payload))
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.progress.failedStep).toBe('fees')

    act(() => result.current.retry())
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(financeApi.generateMonthly).toHaveBeenLastCalledWith(expect.objectContaining({ batch_offset: 25 }))
    expect(result.current.progress.result.created).toBe(50)
  })
})

describe('useBatchedMonthlyGeneration retries', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  })
  const offline = { message: 'Network Error' } // axios: no response at all
  const fees = { data: { total: 16, done: 16, next_offset: null, result: { created: 16 } } }
  const bills = { data: { enabled: true, total: 16, done: 16, next_offset: null, counts: { created: 16 } } }

  it('rides out a dropped connection without asking the user', async () => {
    financeApi.generateMonthly.mockResolvedValueOnce(fees)
    financeApi.issueKuickpayBills.mockRejectedValueOnce(offline).mockRejectedValueOnce({ response: { status: 502 } }).mockResolvedValueOnce(bills)

    const { result } = renderHook(() => useBatchedMonthlyGeneration({ retryDelays: [0, 0, 0] }), { wrapper })
    act(() => result.current.trigger(payload))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(financeApi.issueKuickpayBills).toHaveBeenCalledTimes(3)
    expect(result.current.progress.billCounts.created).toBe(16)
  })

  it('does not retry when the server refuses (4xx)', async () => {
    financeApi.generateMonthly.mockRejectedValue({ response: { status: 400, data: { detail: 'Period closed' } } })
    const { result } = renderHook(() => useBatchedMonthlyGeneration({ retryDelays: [0, 0, 0] }), { wrapper })
    act(() => result.current.trigger(payload))
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(financeApi.generateMonthly).toHaveBeenCalledTimes(1)
  })

  it('continues by itself when the user comes back to the page', async () => {
    financeApi.generateMonthly.mockResolvedValueOnce(fees)
    financeApi.issueKuickpayBills.mockRejectedValueOnce(offline).mockRejectedValueOnce(offline).mockResolvedValueOnce(bills)
    const { result } = renderHook(() => useBatchedMonthlyGeneration({ retryDelays: [0] }), { wrapper })
    act(() => result.current.trigger(payload))
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.progress.failedStep).toBe('bills')

    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(financeApi.issueKuickpayBills).toHaveBeenLastCalledWith(expect.objectContaining({ batch_offset: 0 }))
  })
})

describe('useBatchedMonthlyGeneration issue-only', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  })

  it('issues missing numbers without running a fee batch', async () => {
    financeApi.issueKuickpayBills.mockResolvedValueOnce({ data: { enabled: true, total: 16, done: 16, next_offset: null, counts: { created: 16 } } })
    const { result } = renderHook(() => useBatchedMonthlyGeneration({ retryDelays: [0] }), { wrapper })
    act(() => result.current.issueOnly({ month: 12, year: 2026, class_id: 8 }))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(financeApi.generateMonthly).not.toHaveBeenCalled()
    expect(result.current.progress.issueOnly).toBe(true)
    expect(result.current.progress.billCounts.created).toBe(16)
  })
})

describe('GenerationProgress', () => {
  const base = { fees: { done: 0, total: 0 }, bills: { done: 0, total: 0, enabled: null }, result: {}, billCounts: {}, error: null }

  it('shows both steps with counts while issuing numbers', () => {
    render(<GenerationProgress progress={{ ...base, phase: 'bills', fees: { done: 30, total: 30 }, bills: { done: 10, total: 30, enabled: true } }} />)
    expect(screen.getByText('Creating fee records')).toBeInTheDocument()
    expect(screen.getByText('Issuing Kuickpay numbers')).toBeInTheDocument()
    expect(screen.getByText(/Keep this page open/)).toBeInTheDocument()
    expect(screen.getAllByRole('progressbar')[1]).toHaveAttribute('aria-valuenow', '33')
  })

  it('hides the Kuickpay step for a school without Kuickpay and shows the summary', () => {
    render(<GenerationProgress progress={{ ...base, phase: 'done', fees: { done: 5, total: 5 }, bills: { done: 0, total: 0, enabled: false }, result: { created: 5 } }} onClose={() => {}} />)
    expect(screen.queryByText('Issuing Kuickpay numbers')).toBeNull()
    expect(screen.getByText('All done')).toBeInTheDocument()
    expect(screen.getByText('fee records created')).toBeInTheDocument()
  })

  it('shows only the numbers step for an issue-only run', () => {
    render(<GenerationProgress progress={{ ...base, phase: 'bills', issueOnly: true, bills: { done: 5, total: 16, enabled: true } }} />)
    expect(screen.queryByText('Creating fee records')).toBeNull()
    expect(screen.getByText('Issuing Kuickpay numbers')).toBeInTheDocument()
  })

  it('offers a retry when a batch fails', () => {
    const onRetry = vi.fn()
    render(<GenerationProgress progress={{ ...base, phase: 'error', failedStep: 'bills', error: { response: { data: { detail: 'Boom' } } } }} onRetry={onRetry} />)
    expect(screen.getByText(/Stopped at Kuickpay numbers/)).toBeInTheDocument()
    screen.getByRole('button', { name: 'Retry from here' }).click()
    expect(onRetry).toHaveBeenCalled()
  })
})
