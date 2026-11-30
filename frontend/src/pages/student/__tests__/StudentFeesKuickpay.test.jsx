import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { describe, it, expect, vi, beforeEach } from 'vitest'

vi.mock('../../../services/api', () => ({ studentPortalApi: { getFees: vi.fn(), getKuickpayBill: vi.fn() } }))
import { studentPortalApi } from '../../../services/api'
import StudentFees from '../StudentFees'

// The fee screens follow the selected academic year; rows below belong to year 7.
vi.mock('../../../contexts/AcademicYearContext', () => ({
  useAcademicYear: () => ({ activeAcademicYear: { id: 7, name: '2026-27' }, loading: false }),
}))

const year = new Date().getFullYear()
const ROWS = [
  { id: 1, fee_type: 'MONTHLY', academic_year: 7, branch: null, month: 1, year, month_name: 'January', fee_type_name: 'Monthly', amount_due: '6500.00', amount_paid: '6500.00', status: 'PAID',
    payment_date: `${year}-01-12`, payment_method: 'ONLINE',
    kuickpay: { gateway: 'Kuickpay', received: '6500.00', coverage: 'FULL', label: 'PKR 6,500 received via Kuickpay (paid in full)',
      reference_text: 'Ref 550727', payments: [{ reference: '550727', receipt: '00000000000000000226', date: `${year}-01-12`, amount: '6500.00' }] } },
  { id: 2, fee_type: 'MONTHLY', academic_year: 7, branch: null, month: 2, year, month_name: 'February', fee_type_name: 'Monthly', amount_due: '6500.00', amount_paid: '0.00', status: 'UNPAID',
    payment_date: null, payment_method: 'CASH', kuickpay: null },
]

describe('Student fee screen: received via Kuickpay', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    studentPortalApi.getFees.mockResolvedValue({ data: ROWS })
    studentPortalApi.getKuickpayBill.mockResolvedValue({ data: { enabled: false, active_bill: null, history: [] } })
  })

  it('shows what was received through Kuickpay and its reference', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={qc}><MemoryRouter><StudentFees /></MemoryRouter></QueryClientProvider>)
    expect((await screen.findAllByText('PKR 6,500 received via Kuickpay (paid in full)')).length).toBeGreaterThan(0)
    expect(document.body.textContent).toContain('Ref 550727')
    expect(document.querySelectorAll('[data-testid="kuickpay-received"]').length).toBeGreaterThan(0)
  })
})

describe('Student fee screen: Kuickpay bill to pay', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    studentPortalApi.getFees.mockResolvedValue({ data: ROWS })
  })

  it("shows the student's own consumer number and amount", async () => {
    studentPortalApi.getKuickpayBill.mockResolvedValue({ data: { enabled: true, history: [], active_bill: {
      consumer_number: '015207935524', biller_name: 'Kuickpay', cycle: { year, month: 2 }, status: 'ACTIVE',
      payable: true, payable_amount: '6500.00', processing_amount: '0.00', scope_note: 'This bill covers monthly fees only.',
      message: '', breakdown: [], transactions: [],
    } } })
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={qc}><MemoryRouter><StudentFees /></MemoryRouter></QueryClientProvider>)
    expect(await screen.findByTestId('kuickpay-bill-card')).toBeTruthy()
    expect(document.body.textContent).toContain('015207935524')
    expect(document.body.textContent).toContain('PKR 6,500')
  })

  it('shows no card when the school has no Kuickpay', async () => {
    studentPortalApi.getKuickpayBill.mockResolvedValue({ data: { enabled: false, active_bill: null, history: [] } })
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={qc}><MemoryRouter><StudentFees /></MemoryRouter></QueryClientProvider>)
    await screen.findAllByText('PKR 6,500 received via Kuickpay (paid in full)')
    expect(screen.queryByTestId('kuickpay-bill-card')).toBeNull()
  })
})
