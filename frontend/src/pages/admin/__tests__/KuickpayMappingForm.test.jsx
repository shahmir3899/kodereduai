import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, fireEvent } from '@testing-library/react'
import { renderWithProviders } from '../../../test/utils'
import { MappingFormModal } from '../KuickpayForms'
import { financeApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({
  financeApi: {
    createKuickpayMapping: vi.fn(),
    updateKuickpayMapping: vi.fn(),
    getKuickpayBankAccounts: vi.fn(),
    getKuickpaySwitchPreview: vi.fn(),
  },
  schoolsApi: { getAllSchools: vi.fn() },
}))

const mapping = {
  id: 4, school_id: 2, school: 'Branch 2', biller_id: 1, settlement_account_id: 24,
  due_day: 10, is_enabled: true, allow_voucher_bank_details: false,
}

describe('MappingFormModal: bank details on vouchers', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    financeApi.getKuickpayBankAccounts.mockResolvedValue({ data: [{ id: 24, name: 'Kuickpay Settlement' }] })
    financeApi.updateKuickpayMapping.mockResolvedValue({ data: {} })
  })

  it('starts hidden and sends the super admin choice when saved', async () => {
    renderWithProviders(
      <MappingFormModal mapping={mapping} billers={[{ id: 1, name: 'K', prefix: '12345', mode: 'UAT' }]}
        mappedSchoolIds={new Set([2])} confirm={vi.fn()} onClose={vi.fn()} />,
    )
    const box = screen.getByRole('checkbox', { name: /Allow bank details on vouchers/ })
    expect(box).not.toBeChecked()
    fireEvent.click(box)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save changes' })).not.toBeDisabled())
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(financeApi.updateKuickpayMapping).toHaveBeenCalledWith(4, expect.objectContaining({
      allow_voucher_bank_details: true,
    })))
  })
})
