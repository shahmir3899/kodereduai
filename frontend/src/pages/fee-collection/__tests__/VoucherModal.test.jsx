import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, fireEvent } from '@testing-library/react'
import { renderWithProviders } from '../../../test/utils'
import VoucherModal from '../VoucherModal'
import { financeApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({
  financeApi: {
    getVoucherSettings: vi.fn(),
    updateVoucherSettings: vi.fn(),
    downloadFeeVouchers: vi.fn(),
    previewFeeVouchers: vi.fn(),
    issueVoucherNumbers: vi.fn(),
  },
}))

const previewData = (missing = 0) => ({ data: { count: 2, vouchers: [], school_name: 'S', kuickpay: { enabled: true, missing_numbers: missing, not_payable: [] } } })

const settings = {
  due_day: 10, voucher_bank_account_id: null, voucher_note: '', kuickpay_enabled: false,
  bank_accounts: [{ id: 3, name: 'HBL', account_number: '1234' }],
}

describe('VoucherModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    financeApi.getVoucherSettings.mockResolvedValue({ data: settings })
    financeApi.previewFeeVouchers.mockResolvedValue(previewData(0))
    global.URL.createObjectURL = vi.fn(() => 'blob:x')
    global.URL.revokeObjectURL = vi.fn()
  })

  it('downloads vouchers for the selected students of the month', async () => {
    financeApi.downloadFeeVouchers.mockResolvedValue({ data: new Blob(['%PDF']), headers: { 'x-voucher-count': '2' } })
    const onClose = vi.fn()
    renderWithProviders(
      <VoucherModal open onClose={onClose} month={11} year={2026} studentIds={[5, 7]} scopeParams={{ academic_year: 1 }} scopeLabel="Class 1" canEditSettings />,
    )
    expect(screen.getByText('2 selected')).toBeInTheDocument()
    await waitFor(() => expect(financeApi.getVoucherSettings).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: 'Download PDF' }))
    await waitFor(() => expect(onClose).toHaveBeenCalled())
    // due_date is added too (school due day, or a week from today once it has passed).
    expect(financeApi.downloadFeeVouchers).toHaveBeenCalledWith(expect.objectContaining({
      month: 11, year: 2026, only_unpaid: 1, academic_year: 1, student_ids: '5,7',
    }))
  })

  it('can print another month than the page shows (e.g. next month after generating it)', async () => {
    financeApi.downloadFeeVouchers.mockResolvedValue({ data: new Blob(['%PDF']), headers: { 'x-voucher-count': '2' } })
    const onClose = vi.fn()
    renderWithProviders(
      <VoucherModal open onClose={onClose} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings />,
    )
    await waitFor(() => expect(financeApi.getVoucherSettings).toHaveBeenCalled())
    fireEvent.change(screen.getByLabelText('Voucher month'), { target: { value: '12' } })
    fireEvent.click(screen.getByRole('button', { name: 'Download PDF' }))
    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(financeApi.previewFeeVouchers).toHaveBeenCalledWith(expect.objectContaining({ month: 12, year: 2026 }))
    expect(financeApi.downloadFeeVouchers).toHaveBeenCalledWith(expect.objectContaining({ month: 12, year: 2026 }))
  })

  it('student copies only asks for the half-paper layout', async () => {
    financeApi.downloadFeeVouchers.mockResolvedValue({ data: new Blob(['%PDF']), headers: { 'x-voucher-count': '2' } })
    const onClose = vi.fn()
    renderWithProviders(
      <VoucherModal open onClose={onClose} month={12} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings />,
    )
    await waitFor(() => expect(financeApi.getVoucherSettings).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('button', { name: 'Student copies only' }))
    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(financeApi.downloadFeeVouchers).toHaveBeenCalledWith(expect.objectContaining({ month: 12, copies: 'student' }))
  })

  it('issues missing Kuickpay numbers before downloading, so no slip goes out without one', async () => {
    financeApi.previewFeeVouchers.mockResolvedValueOnce(previewData(30))
    financeApi.issueVoucherNumbers
      .mockResolvedValueOnce({ data: { enabled: true, remaining: 5 } })
      .mockResolvedValueOnce({ data: { enabled: true, remaining: 0 } })
    financeApi.downloadFeeVouchers.mockResolvedValue({ data: new Blob(['%PDF']), headers: { 'x-voucher-count': '30' } })
    const onClose = vi.fn()
    renderWithProviders(
      <VoucherModal open onClose={onClose} month={12} year={2026} studentIds={null} scopeParams={{ class_id: 8 }} scopeLabel="Class 5" canEditSettings />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Download PDF' }))
    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(financeApi.issueVoucherNumbers).toHaveBeenCalledTimes(2)
    expect(financeApi.issueVoucherNumbers).toHaveBeenCalledWith(expect.objectContaining({ month: 12, year: 2026, class_id: 8 }))
    expect(financeApi.issueVoucherNumbers.mock.invocationCallOrder[1]).toBeLessThan(financeApi.downloadFeeVouchers.mock.invocationCallOrder[0])
  })

  it('preview issues missing numbers and shows paused bills', async () => {
    financeApi.previewFeeVouchers
      .mockResolvedValueOnce(previewData(2))
      .mockResolvedValueOnce({ data: { ...previewData(0).data, kuickpay: { enabled: true, missing_numbers: 0, not_payable: [{ student_id: 9, reason: 'manual_partial_payment' }] } } })
    financeApi.issueVoucherNumbers.mockResolvedValueOnce({ data: { enabled: true, remaining: 0 } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={12} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Preview' }))
    expect(await screen.findByText(/bill is paused/)).toBeInTheDocument()
    expect(screen.getByText(/part of the fee was paid in cash/)).toBeInTheDocument()
    expect(financeApi.issueVoucherNumbers).toHaveBeenCalledTimes(1)
  })

  it('says so when nobody owes anything', async () => {
    financeApi.downloadFeeVouchers.mockResolvedValue({ data: new Blob(['%PDF']), headers: { 'x-voucher-count': '0' } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All Classes" canEditSettings />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Download PDF' }))
    expect(await screen.findByText(/nobody in this list owes anything/)).toBeInTheDocument()
  })

  it('saves a new due day before printing', async () => {
    financeApi.updateVoucherSettings.mockResolvedValue({ data: { ...settings, due_day: 15 } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings />,
    )
    const dueDay = await screen.findByLabelText('Due day of the month')
    await waitFor(() => expect(dueDay).toHaveValue('10'))
    fireEvent.change(dueDay, { target: { value: '15' } })
    expect(screen.getByRole('button', { name: 'Download PDF' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }))
    await waitFor(() => expect(financeApi.updateVoucherSettings).toHaveBeenCalledWith({
      due_day: 15, voucher_bank_account_id: null, voucher_note: '',
    }))
  })

  it('locks the bank account and says why while Kuickpay hides bank details', async () => {
    financeApi.getVoucherSettings.mockResolvedValue({ data: { ...settings, kuickpay_enabled: true, bank_details_locked: true } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings />,
    )
    expect(await screen.findByText(/Bank details are hidden while Kuickpay is on/)).toBeInTheDocument()
    expect(screen.getByLabelText('Bank account printed')).toBeDisabled()
    expect(screen.getByLabelText('Due day of the month')).not.toBeDisabled()
  })

  it('settings are read-only for non-admins', async () => {
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings={false} />,
    )
    expect(await screen.findByLabelText('Due day of the month')).toBeDisabled()
  })
})
