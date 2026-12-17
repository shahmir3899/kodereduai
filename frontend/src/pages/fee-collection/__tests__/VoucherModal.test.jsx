import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, fireEvent } from '@testing-library/react'
import { renderWithProviders } from '../../../test/utils'
import VoucherModal from '../VoucherModal'
import { financeApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({
  financeApi: {
    getVoucherSettings: vi.fn(),
    downloadFeeVouchers: vi.fn(),
    previewFeeVouchers: vi.fn(),
    issueVoucherNumbers: vi.fn(),
  },
}))

const previewData = (missing = 0) => ({ data: { count: 2, vouchers: [], school_name: 'S', kuickpay: { enabled: true, missing_numbers: missing, not_payable: [] } } })

const settings = {
  due_day: 10, voucher_bank_account_ids: [], voucher_note: '', kuickpay_enabled: false,
  bank_accounts: [{ id: 3, name: 'HBL', account_number: '1234' }],
}

// The buttons wait for the school's settings, so a print never starts with the wrong copies.
const clickReady = async (name) => {
  await waitFor(() => expect(screen.getByRole('button', { name })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name }))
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
    await clickReady('Download PDF')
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
    await clickReady('Download PDF')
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
    fireEvent.change(screen.getByLabelText('Copies'), { target: { value: 'student' } })
    await clickReady('Download PDF')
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
    await clickReady('Download PDF')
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
    await clickReady('Preview')
    expect(await screen.findByText(/bill is paused/)).toBeInTheDocument()
    expect(screen.getByText(/part of the fee was paid in cash/)).toBeInTheDocument()
    expect(financeApi.issueVoucherNumbers).toHaveBeenCalledTimes(1)
  })

  it('says so when nobody owes anything', async () => {
    financeApi.downloadFeeVouchers.mockResolvedValue({ data: new Blob(['%PDF']), headers: { 'x-voucher-count': '0' } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All Classes" canEditSettings />,
    )
    await clickReady('Download PDF')
    expect(await screen.findByText(/nobody in this list owes anything/)).toBeInTheDocument()
  })

  it('starts from the school defaults, which can be changed for one print', async () => {
    financeApi.getVoucherSettings.mockResolvedValue({ data: { ...settings, default_copies: 'student', default_only_unpaid: false } })
    financeApi.downloadFeeVouchers.mockResolvedValue({ data: new Blob(['%PDF']), headers: { 'x-voucher-count': '2' } })
    const onClose = vi.fn()
    renderWithProviders(
      <VoucherModal open onClose={onClose} month={12} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings />,
    )
    await waitFor(() => expect(screen.getByLabelText('Copies')).toHaveValue('student'))
    fireEvent.click(screen.getByLabelText('Only students who still owe money'))
    await clickReady('Download PDF')
    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(financeApi.downloadFeeVouchers).toHaveBeenCalledWith(expect.objectContaining({ copies: 'student', only_unpaid: 1 }))
  })

  it('sums up what prints and links an admin to Settings', async () => {
    financeApi.getVoucherSettings.mockResolvedValue({ data: {
      ...settings, kuickpay_enabled: true, voucher_bank_account_ids: [3, 4], voucher_note: 'Pay early', print_office_line: true,
      transfer_proof_number: '0300 1234567', strips_per_page: 2,
      bank_accounts: [...settings.bank_accounts, { id: 4, name: 'Office', bank_name: 'Easypaisa', account_number: '0345', qr: ['1'] }],
    } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings />,
    )
    expect(await screen.findByText('Kuickpay number')).toBeInTheDocument()
    expect(screen.getByText('Bank transfer: HBL (1234)')).toBeInTheDocument()
    expect(screen.getByText('Easypaisa: Office (0345), with QR code')).toBeInTheDocument()
    expect(screen.getByText('Transfer screenshots go to 0300 1234567')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Student copies only (4 students per A4 page)' })).toBeInTheDocument()
    expect(screen.getByText('Note: Pay early')).toBeInTheDocument()
    expect(screen.getByText(/You can also pay at the office/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Change in Settings' })).toHaveAttribute('href', '/settings?tab=finance')
  })

  it('says vouchers point to the office when no other way to pay prints', async () => {
    financeApi.getVoucherSettings.mockResolvedValue({ data: { ...settings, kuickpay_enabled: true, print_kuickpay: false, print_office_line: true } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings={false} />,
    )
    expect(await screen.findByText('Pay at the school accounts office')).toBeInTheDocument()
    expect(screen.queryByText('Kuickpay number')).not.toBeInTheDocument()
    expect(screen.queryByText(/You can also pay/)).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Change in Settings' })).not.toBeInTheDocument()
  })

  it('works for a teacher, who only gets the due day and print defaults', async () => {
    financeApi.getVoucherSettings.mockResolvedValue({ data: { due_day: 10, default_copies: 'both', default_only_unpaid: true } })
    renderWithProviders(
      <VoucherModal open onClose={vi.fn()} month={11} year={2026} studentIds={null} scopeParams={{}} scopeLabel="All" canEditSettings={false} />,
    )
    expect(await screen.findByText(/set by the school admin/)).toBeInTheDocument()
    expect(screen.queryByText('Pay at the school accounts office')).not.toBeInTheDocument()
  })
})
