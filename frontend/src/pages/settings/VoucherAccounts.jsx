import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { financeApi } from '../../services/api'
import Button from '../../components/ui/Button'
import { useToast } from '../../components/Toast'
import QrCode from '../fee-collection/QrCode'
import { accountLabel, MAX_ACCOUNTS, WALLETS } from '../fee-collection/voucherSettings'

const EMPTY = { type: 'Bank', bank_name: '', account_title: '', account_number: '', iban: '' }

// The API answers {detail} or {field: [message]}.
const errorText = (err, fallback) => {
  const data = err.response?.data
  if (data?.detail) return data.detail
  const first = data && typeof data === 'object' ? Object.values(data).flat()[0] : null
  return typeof first === 'string' ? first : fallback
}

function AddAccountForm({ onAdded, onCancel }) {
  const [form, setForm] = useState(EMPTY)
  const { showError } = useToast()
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })
  const isBank = form.type === 'Bank'
  const number = form.account_number.trim()
  const iban = isBank ? form.iban.trim() : ''
  const bankName = isBank ? form.bank_name.trim() : form.type
  const ready = bankName && form.account_title.trim() && (number || iban)

  const add = useMutation({
    // A normal account of Finance > Accounts, so a transfer into it can be recorded like any other.
    mutationFn: () => financeApi.createAccount({
      name: `${bankName} ${(number || iban).replace(/[^A-Za-z0-9]/g, '').slice(-4)}`, account_type: 'BANK',
      bank_name: bankName, account_title: form.account_title.trim(), account_number: number, iban,
    }),
    onSuccess: (res) => onAdded(res.data),
    onError: (err) => showError(errorText(err, 'Could not add the account')),
  })

  return (
    <div className="mt-3 space-y-3 rounded-lg border border-gray-200 p-3 dark:border-gray-700" role="group" aria-label="New account">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="label">Type</span>
          <select className="input" value={form.type} onChange={set('type')}>
            {['Bank', ...WALLETS].map((t) => <option key={t}>{t}</option>)}
          </select>
        </label>
        {isBank && (
          <label className="block">
            <span className="label">Bank name</span>
            <input className="input" value={form.bank_name} maxLength={100} placeholder="e.g. HBL" onChange={set('bank_name')} />
          </label>
        )}
        <label className="block">
          <span className="label">Account title</span>
          <input className="input" value={form.account_title} maxLength={100} placeholder="Name the account is held in" onChange={set('account_title')} />
        </label>
        <label className="block">
          <span className="label">{isBank ? 'Account number' : 'Wallet number'}</span>
          <input className="input" value={form.account_number} maxLength={34} onChange={set('account_number')} />
        </label>
        {isBank && (
          <label className="block">
            <span className="label">IBAN <span className="font-normal text-gray-400">(optional)</span></span>
            <input className="input" value={form.iban} maxLength={34} placeholder="e.g. PK36 HABB 0000 0123 4567 8901" onChange={set('iban')} />
          </label>
        )}
      </div>
      <p className="text-xs text-gray-500">It is also added to Finance, Accounts. Check the number: parents will send money to it.</p>
      <div className="flex gap-2">
        <Button size="sm" onClick={() => add.mutate()} disabled={!ready || add.isPending}>{add.isPending ? 'Adding...' : 'Add account'}</Button>
        <Button size="sm" variant="secondary" onClick={onCancel} disabled={add.isPending}>Cancel</Button>
      </div>
    </div>
  )
}

function ChosenAccount({ account, onRemove }) {
  const queryClient = useQueryClient()
  const { showError, showSuccess } = useToast()
  const fileRef = useRef(null)
  // Saved at once, unlike the rest of the page: the server has to read the picture first.
  const qr = useMutation({
    mutationFn: (file) => (file ? financeApi.uploadVoucherQr(account.id, file) : financeApi.removeVoucherQr(account.id)),
    onSuccess: (res, file) => {
      queryClient.setQueryData(['voucherSettings'], res.data)
      showSuccess(file ? 'QR code saved. Scan the sample voucher to check it.' : 'QR code removed')
    },
    onError: (err) => showError(errorText(err, 'Could not save the QR code')),
  })
  const hasQr = !!account.qr
  return (
    <li className="flex items-start gap-3 rounded-lg border border-gray-200 p-3 dark:border-gray-700">
      <div className="min-w-0 flex-1 text-sm">
        <p className="break-words font-medium text-gray-900">{accountLabel(account)}</p>
        {account.account_title && <p className="break-words text-xs text-gray-500">{account.account_title}</p>}
        {account.qr_outdated && (
          <p className="mt-1 text-xs text-amber-800">
            The account number changed after the QR code was added, so the code no longer prints. Upload the new one.
          </p>
        )}
        {account.receives_kuickpay && (
          <p className="mt-1 text-xs text-amber-800">
            Kuickpay money also goes to this account, so transfers and Kuickpay payments will be mixed in one bank statement.
          </p>
        )}
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium">
          <button type="button" className="text-primary-600 hover:underline disabled:opacity-60" disabled={qr.isPending}
            aria-label={`${hasQr ? 'Replace' : 'Add'} QR code for ${account.name}`} onClick={() => fileRef.current?.click()}>
            {qr.isPending ? 'Please wait...' : hasQr ? 'Replace QR code' : 'Add QR code'}
          </button>
          {(hasQr || account.qr_outdated) && (
            <button type="button" className="text-gray-600 hover:underline disabled:opacity-60" disabled={qr.isPending}
              aria-label={`Remove QR code for ${account.name}`} onClick={() => qr.mutate(null)}>Remove QR code</button>
          )}
          <button type="button" className="text-red-600 hover:underline" aria-label={`Do not print ${account.name}`} onClick={onRemove}>
            Do not print
          </button>
        </div>
        <input ref={fileRef} type="file" accept="image/*" className="hidden" aria-label={`QR picture for ${account.name}`}
          onChange={(e) => {
            const file = e.target.files?.[0]
            e.target.value = '' // so the same file can be chosen again after an error
            if (file) qr.mutate(file)
          }} />
      </div>
      {hasQr && <QrCode rows={account.qr} className="h-16 w-16 shrink-0" label={`QR code for ${account.name}`} />}
    </li>
  )
}

/** Bank transfer on vouchers: up to two accounts, their QR codes and where parents send the screenshot. */
export default function VoucherAccounts({ accounts, ids, proofNumber, onChange }) {
  const queryClient = useQueryClient()
  const [adding, setAdding] = useState(false)
  const chosen = ids.map((id) => accounts.find((a) => a.id === id)).filter(Boolean)
  const others = accounts.filter((a) => !ids.includes(a.id))
  const full = ids.length >= MAX_ACCOUNTS

  return (
    <div>
      <p className="text-sm font-medium text-gray-700 dark:text-gray-200">Bank transfer</p>
      <p className="text-xs text-gray-500">
        Up to {MAX_ACCOUNTS} bank, Easypaisa or JazzCash accounts. Transfers are not marked paid automatically: staff record each one.
      </p>
      {chosen.length > 0 && (
        <ul className="mt-2 space-y-2">
          {chosen.map((a) => (
            <ChosenAccount key={a.id} account={a} onRemove={() => onChange({ voucher_bank_account_ids: ids.filter((i) => i !== a.id) })} />
          ))}
        </ul>
      )}
      {!full && !adding && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {others.length > 0 && (
            <select className="input max-w-xs" aria-label="Choose an account to print" value=""
              onChange={(e) => onChange({ voucher_bank_account_ids: [...ids, Number(e.target.value)] })}>
              <option value="">Choose an account to print</option>
              {others.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
            </select>
          )}
          <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>New account</Button>
        </div>
      )}
      {adding && (
        <AddAccountForm onCancel={() => setAdding(false)} onAdded={(account) => {
          // Shown at once; the refetch fills in the rest.
          queryClient.setQueryData(['voucherSettings'], (old) => ({
            ...old, bank_accounts: [...(old.bank_accounts || []), { ...account, qr: null }],
          }))
          queryClient.invalidateQueries({ queryKey: ['voucherSettings'] })
          queryClient.invalidateQueries({ queryKey: ['accounts'] })
          setAdding(false)
          onChange({ voucher_bank_account_ids: [...ids, account.id] })
        }} />
      )}
      {chosen.some((a) => a.qr) && (
        <p className="mt-2 text-xs text-gray-500">Before you print: scan the QR code on the sample with a banking app and check the name it shows.</p>
      )}
      {ids.length > 1 && <p className="mt-2 text-xs text-gray-500">Two accounts need more room, so 2 students print on each page instead of 3.</p>}

      {(ids.length > 0 || proofNumber) && (
        <label className="mt-3 block max-w-xs">
          <span className="label">Number for transfer screenshots</span>
          <input className="input" type="tel" value={proofNumber} maxLength={20} placeholder="e.g. 0300 1234567"
            onChange={(e) => onChange({ transfer_proof_number: e.target.value })} />
          <span className={`mt-1 block text-xs ${ids.length && !proofNumber.trim() ? 'text-amber-800' : 'text-gray-500'}`}>
            {ids.length && !proofNumber.trim()
              ? 'Add a WhatsApp number, so parents know where to send the screenshot.'
              : 'Use a WhatsApp number. The voucher asks parents to send the screenshot and the voucher here.'}
          </span>
        </label>
      )}
    </div>
  )
}
