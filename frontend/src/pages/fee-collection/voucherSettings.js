// The school's voucher settings (GET/PUT /api/finance/voucher-settings/), shared by the Finance tab of
// Settings, where they are edited, and the print window, which only reads them.

export const NOTE_MAX = 150
export const MAX_ACCOUNTS = 2
// Saved as Bank accounts with this bank name (finance.vouchers.WALLETS).
export const WALLETS = ['Easypaisa', 'JazzCash']

const walletOf = (account) => WALLETS.find((w) => w.toLowerCase() === (account.bank_name || '').trim().toLowerCase())

export const isWallet = (account) => !!walletOf(account)

/** "HBL Main (1234)", or "Easypaisa: Office (0345...)". */
export function accountLabel(account) {
  const number = account.account_number || account.iban
  const wallet = walletOf(account)
  const name = wallet && !account.name.toLowerCase().includes(wallet.toLowerCase()) ? `${wallet}: ${account.name}` : account.name
  return number ? `${name} (${number})` : name
}

/** The box one account gets on the voucher; the same text as finance.vouchers.account_box. */
export function accountBox(account) {
  const wallet = walletOf(account)
  return {
    id: account.id, title: wallet || 'Bank transfer', qr: account.qr || null,
    lines: [
      !wallet && account.bank_name,
      account.account_title && `Title: ${account.account_title}`,
      account.account_number && `${wallet ? 'Number' : 'A/C'}: ${account.account_number}`,
      account.iban && `IBAN: ${account.iban}`,
    ].filter(Boolean),
  }
}

/** Students on one A4 page: two accounts need more room. */
export const studentsPerPage = (strips, studentOnly) => (strips || 3) * (studentOnly ? 2 : 1)

// Same defaults as the server (schools.models.default_finance_config).
export const SHOW_DEFAULTS = { logo: true, contact: false, parent_name: true, discount: true, signature: true }

export function settingsForm(s) {
  return {
    due_day: Number(s.due_day) || 10,
    voucher_bank_account_ids: s.voucher_bank_account_ids || [],
    transfer_proof_number: s.transfer_proof_number || '',
    voucher_note: s.voucher_note || '',
    print_kuickpay: s.print_kuickpay ?? true,
    print_office_line: s.print_office_line ?? false,
    voucher_show: { ...SHOW_DEFAULTS, ...s.voucher_show },
    default_copies: s.default_copies || 'both',
    default_only_unpaid: s.default_only_unpaid ?? true,
  }
}

/** Only what differs from the saved settings, in the shape the API takes; {} when nothing changed. */
export function changedSettings(form, settings) {
  const saved = settingsForm(settings)
  const changes = {}
  for (const key of Object.keys(saved)) {
    if (key === 'voucher_show') {
      const show = Object.fromEntries(Object.entries(form.voucher_show).filter(([k, v]) => v !== saved.voucher_show[k]))
      if (Object.keys(show).length) changes.voucher_show = show
    } else if (JSON.stringify(form[key]) !== JSON.stringify(saved[key])) {
      changes[key] = form[key]
    }
  }
  return changes
}

/** The made-up voucher shown beside the settings; the same figures as the server's sample PDF. */
export function sampleVoucher(form, settings, school, today) {
  const [year, month] = today.split('-')
  const discount = 500
  const tuition = form.voucher_show.discount ? 5000 : 5000 - discount
  const kuickpayOn = form.print_kuickpay && !!settings.kuickpay_enabled
  const proof = form.transfer_proof_number.trim()
  const accounts = form.voucher_bank_account_ids
    .map((id) => (settings.bank_accounts || []).find((b) => b.id === id)).filter(Boolean).map(accountBox)
  const monthName = new Date(Number(year), Number(month) - 1, 1).toLocaleString('en-GB', { month: 'long' })
  return {
    v: {
      student_name: 'Sample Student', parent_name: 'Sample Parent', class_label: 'Class 1', voucher_number: 'SAMPLE',
      month_label: `${monthName} ${year}`, due_date: `${year}-${month}-${String(form.due_day).padStart(2, '0')}`,
      lines: [{ label: 'Tuition', amount: tuition }, { label: 'Transport', amount: 1500 }],
      current_total: tuition + 1500, discount: form.voucher_show.discount ? discount : 0,
      previous_unpaid: 2000, paid: 1000, total_payable: 7000,
      kuickpay_number: kuickpayOn ? '0000000000000' : '', kuickpay_on: kuickpayOn,
    },
    data: {
      school_name: school?.name || '', logo: school?.logo || null, contact: settings.contact_line || '',
      note: form.voucher_note.trim(), show: form.voucher_show, office_line: form.print_office_line,
      accounts,
      transfer_line: accounts.length && proof ? `Send the fee transfer screenshot and this voucher via WhatsApp to ${proof}. Without the screenshot, the fee may not be marked as paid.` : '',
    },
  }
}
