import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { renderWithProviders } from '../../../test/utils'
import FinanceSettingsTab from '../FinanceSettingsTab'
import { financeApi, schoolsApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({
  financeApi: {
    getVoucherSettings: vi.fn(), updateVoucherSettings: vi.fn(),
    downloadSampleVoucher: vi.fn(),
    createAccount: vi.fn(), uploadVoucherQr: vi.fn(), removeVoucherQr: vi.fn(),
  },
  schoolsApi: { getMySchool: vi.fn() },
}))

const settings = {
  due_day: 10, voucher_bank_account_ids: [], transfer_proof_number: '', voucher_note: '', print_kuickpay: true, print_office_line: false,
  voucher_show: { logo: true, contact: false, parent_name: true, discount: true, signature: true },
  default_copies: 'both', default_only_unpaid: true, kuickpay_enabled: true,
  contact_line: '0300 | Rawalpindi', last_change: null,
  bank_accounts: [
    { id: 3, name: 'HBL', bank_name: 'HBL', account_number: '1234', qr: null },
    { id: 4, name: 'Office', bank_name: 'Easypaisa', account_number: '0345', qr: ['10', '01'] },
  ],
}

const open = async (over = {}) => {
  financeApi.getVoucherSettings.mockResolvedValue({ data: { ...settings, ...over } })
  renderWithProviders(<FinanceSettingsTab />)
  await screen.findByText('How parents can pay')
  return within(screen.getByLabelText('Sample voucher'))
}

describe('FinanceSettingsTab', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    schoolsApi.getMySchool.mockResolvedValue({ data: { name: 'Focus', logo: null } })
    global.URL.createObjectURL = vi.fn(() => 'blob:x')
    global.URL.revokeObjectURL = vi.fn()
  })

  it('changes the sample at once and saves only what changed', async () => {
    const sample = await open()
    expect(sample.getByText('0000000000000')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByLabelText(/^Kuickpay number/))
    fireEvent.change(screen.getByLabelText('Choose an account to print'), { target: { value: '3' } })
    fireEvent.change(screen.getByLabelText(/^Number for transfer screenshots/), { target: { value: '0300 1234567' } })
    fireEvent.click(screen.getByLabelText(/Discount on its own line/))
    expect(sample.queryByText('0000000000000')).not.toBeInTheDocument()
    expect(sample.getByText('Bank transfer')).toBeInTheDocument()
    expect(sample.getByText('Send the fee transfer screenshot and this voucher via WhatsApp to 0300 1234567. Without the screenshot, the fee may not be marked as paid.')).toBeInTheDocument()
    expect(sample.queryByText('Less: discount')).not.toBeInTheDocument()
    expect(sample.getByText('7,000')).toBeInTheDocument() // the total does not move
    expect(screen.getByText(/Vouchers will not show the Kuickpay number/)).toBeInTheDocument()

    financeApi.updateVoucherSettings.mockResolvedValue({ data: {
      ...settings, print_kuickpay: false, voucher_bank_account_ids: [3], transfer_proof_number: '0300 1234567', voucher_show: { ...settings.voucher_show, discount: false },
    } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(financeApi.updateVoucherSettings).toHaveBeenCalledWith({
      print_kuickpay: false, voucher_bank_account_ids: [3], transfer_proof_number: '0300 1234567', voucher_show: { discount: false },
    }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument())
  })

  it('prints a signature line, a digital stamp with the short school name, or nothing', async () => {
    const sample = await open({ stamp_name_default: 'Focus School' })
    const choose = (value) => fireEvent.change(screen.getByLabelText('Signature or stamp'), { target: { value } })
    expect(sample.getByText('Signature / Stamp')).toBeInTheDocument()
    expect(screen.queryByLabelText(/^School name on the stamp/)).not.toBeInTheDocument()

    choose('digital')
    expect(sample.getByRole('img', { name: 'Digital stamp: FOCUS SCHOOL, digitally issued' })).toBeInTheDocument()
    expect(sample.getByText('No signature or stamp needed')).toBeInTheDocument()
    expect(sample.queryByText('Signature / Stamp')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/^School name on the stamp/), { target: { value: 'FMS' } })
    expect(sample.getByRole('img', { name: /FMS/ })).toBeInTheDocument()

    financeApi.updateVoucherSettings.mockResolvedValue({ data: { ...settings, voucher_stamp: 'digital', stamp_name: 'FMS' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(financeApi.updateVoucherSettings).toHaveBeenCalledWith({ voucher_stamp: 'digital', stamp_name: 'FMS' }))

    choose('none')
    expect(sample.queryByRole('img', { name: /Digital stamp/ })).not.toBeInTheDocument()
    expect(sample.queryByText(/signature/i)).not.toBeInTheDocument()
  })

  it('draws the sample PDF from the unsaved settings, and discard goes back', async () => {
    await open()
    financeApi.downloadSampleVoucher.mockResolvedValue({ data: new Blob(['%PDF']) })
    fireEvent.change(screen.getByLabelText(/^Note/), { target: { value: 'Pay early' } })
    fireEvent.click(screen.getByRole('button', { name: 'Download sample PDF' }))
    await waitFor(() => expect(financeApi.downloadSampleVoucher).toHaveBeenCalledWith({ voucher_note: 'Pay early' }))
    fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
    expect(screen.getByLabelText(/^Note/)).toHaveValue('')
  })

  it('prints two accounts beside Kuickpay, 2 students per page', async () => {
    const sample = await open()
    fireEvent.change(screen.getByLabelText('Choose an account to print'), { target: { value: '3' } })
    expect(screen.getByText(/Add a WhatsApp number, so parents know/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Choose an account to print'), { target: { value: '4' } })
    expect(sample.getByText('0000000000000')).toBeInTheDocument()
    expect(sample.getByText('Easypaisa')).toBeInTheDocument()
    expect(sample.getByText('Number: 0345')).toBeInTheDocument()
    expect(sample.getByRole('img', { name: 'QR code' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: /School and student copies \(2 students/ })).toBeInTheDocument()
    expect(screen.queryByLabelText('Choose an account to print')).not.toBeInTheDocument() // no room for a third
    fireEvent.click(screen.getByRole('button', { name: 'Do not print HBL' }))
    expect(screen.getByRole('option', { name: /School and student copies \(3 students/ })).toBeInTheDocument()
  })

  it('adds a wallet as a normal account and chooses it', async () => {
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'New account' }))
    fireEvent.change(screen.getByLabelText('Type'), { target: { value: 'JazzCash' } })
    expect(screen.queryByLabelText('Bank name')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Account title'), { target: { value: 'Focus School' } })
    expect(screen.getByRole('button', { name: 'Add account' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Wallet number'), { target: { value: '0301 1112223' } })
    const account = { id: 9, name: 'JazzCash 2223', bank_name: 'JazzCash', account_title: 'Focus School', account_number: '0301 1112223' }
    financeApi.createAccount.mockResolvedValue({ data: account })
    financeApi.getVoucherSettings.mockResolvedValue({ data: { ...settings, bank_accounts: [...settings.bank_accounts, account] } })
    fireEvent.click(screen.getByRole('button', { name: 'Add account' }))
    expect(await screen.findByRole('button', { name: 'Do not print JazzCash 2223' })).toBeInTheDocument()
    expect(financeApi.createAccount).toHaveBeenCalledWith({
      name: 'JazzCash 2223', account_type: 'BANK', bank_name: 'JazzCash', account_title: 'Focus School',
      account_number: '0301 1112223', iban: '',
    })
  })

  it('saves a QR code at once and keeps the other unsaved changes', async () => {
    await open({ voucher_bank_account_ids: [3], transfer_proof_number: '0300 1234567' })
    fireEvent.change(screen.getByLabelText(/^Note/), { target: { value: 'Pay early' } })
    const file = new File(['x'], 'qr.png', { type: 'image/png' })
    financeApi.uploadVoucherQr.mockRejectedValueOnce({ response: { data: { detail: 'No QR code could be read' } } })
    fireEvent.change(screen.getByLabelText('QR picture for HBL'), { target: { files: [file] } })
    expect(await screen.findByText('No QR code could be read')).toBeInTheDocument()

    financeApi.uploadVoucherQr.mockResolvedValueOnce({ data: {
      ...settings, voucher_bank_account_ids: [3], transfer_proof_number: '0300 1234567',
      bank_accounts: [{ ...settings.bank_accounts[0], qr: ['11', '01'] }, settings.bank_accounts[1]],
    } })
    fireEvent.change(screen.getByLabelText('QR picture for HBL'), { target: { files: [file] } })
    expect(await screen.findByRole('img', { name: 'QR code for HBL' })).toBeInTheDocument()
    expect(financeApi.uploadVoucherQr).toHaveBeenLastCalledWith(3, file)
    expect(screen.getByLabelText(/^Note/)).toHaveValue('Pay early')
  })

  it('warns about an out of date QR and an account Kuickpay also pays into', async () => {
    await open({ voucher_bank_account_ids: [3], transfer_proof_number: '0300 1234567',
      bank_accounts: [{ ...settings.bank_accounts[0], qr_outdated: true, receives_kuickpay: true }] })
    expect(screen.getByText(/the code no longer prints/)).toBeInTheDocument()
    expect(screen.getByText(/will be mixed in one bank statement/)).toBeInTheDocument()
  })

  it('opens with settings saved before the new options existed', async () => {
    const sample = await open({ voucher_show: undefined, print_kuickpay: undefined, default_copies: undefined, kuickpay_enabled: false })
    expect(sample.getByText('Pay at the school accounts office.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()
  })
})
