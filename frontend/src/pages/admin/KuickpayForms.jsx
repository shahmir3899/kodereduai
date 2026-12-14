import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Modal from '../../components/ui/Modal'
import { useToast } from '../../components/Toast'
import { financeApi, schoolsApi } from '../../services/api'

const STATUS_KEY = ['kuickpayPlatformStatus']
// Issued consumer numbers carry these, so the server refuses changes once a biller has bills.
const LOCKED = ['prefix', 'mode', 'consumer_number_length', 'check_digit_scheme']

const firstError = (v) => (Array.isArray(v) ? v[0] : typeof v === 'string' ? v : null)

function FieldError({ errors, name }) {
  const msg = firstError(errors?.[name])
  return msg ? <p className="text-xs text-red-600 mt-1">{msg}</p> : null
}

function FormError({ errors }) {
  const msg = firstError(errors?.non_field_errors) || firstError(errors?.detail)
  return msg ? <div className="p-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{msg}</div> : null
}

function Label({ children, hint }) {
  return (
    <label className="label">
      {children}
      {hint && <span className="block text-xs font-normal text-gray-500">{hint}</span>}
    </label>
  )
}

function EnabledNote({ enabled }) {
  return (
    <p className="text-xs text-gray-500 border-t pt-3">
      Enabled: <strong>{enabled ? 'Yes' : 'No'}</strong>. Switch it on or off with the Enable / Disable button in the list.
    </p>
  )
}

function useSave({ create, update, id, onDone, successText }) {
  const queryClient = useQueryClient()
  const { showSuccess } = useToast()
  return useMutation({
    mutationFn: (data) => (id ? update(id, data) : create(data)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: STATUS_KEY })
      showSuccess(successText)
      onDone()
    },
  })
}

export function BillerFormModal({ biller, schemes, confirm, onClose, onAddNew }) {
  const billed = biller?.total_bills > 0
  const [form, setForm] = useState({
    name: biller?.name ?? '',
    prefix: biller?.prefix ?? '',
    mode: biller?.mode ?? 'UAT',
    consumer_number_length: biller?.consumer_number_length ?? '',
    check_digit_scheme: biller?.check_digit_scheme ?? 'NONE',
    institution_id: biller?.institution_id ?? '',
    credentials_key: biller?.credentials_key ?? '',
  })
  const save = useSave({
    create: financeApi.createKuickpayBiller,
    update: financeApi.updateKuickpayBiller,
    id: biller?.id,
    onDone: onClose,
    successText: biller ? 'Biller saved' : 'Biller added',
  })
  const errors = save.error?.response?.data
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const submit = async () => {
    const data = { ...form, consumer_number_length: form.consumer_number_length === '' ? null : Number(form.consumer_number_length) }
    if (billed) LOCKED.forEach((k) => delete data[k])
    if (form.mode === 'PROD') {
      const ok = await confirm({
        title: 'Save a production biller?',
        message: 'This biller is in PROD mode. Check the prefix and length against what Kuickpay confirmed before saving.',
        variant: 'primary',
        confirmLabel: 'Save',
      })
      if (!ok) return
    }
    save.mutate(data)
  }

  const lockedProps = billed ? { disabled: true, title: 'Locked: this biller already has bills' } : {}

  return (
    <Modal
      title={biller ? 'Edit biller' : 'Add biller'}
      onClose={onClose}
      closeOnBackdrop={false}
      footer={<>
        <button className="btn btn-secondary" onClick={onClose} disabled={save.isPending}>Cancel</button>
        <button className="btn btn-primary" onClick={submit} disabled={save.isPending || !form.name || !form.prefix}>
          {save.isPending ? 'Saving...' : biller ? 'Save changes' : 'Add biller'}
        </button>
      </>}
    >
      <div className="space-y-4">
        {billed && (
          <div className="p-3 bg-amber-50 border border-amber-200 text-amber-800 rounded-lg text-sm">
            This biller has {biller.total_bills} bills. Their consumer numbers already carry prefix {biller.prefix},
            so prefix, mode, length and check digit scheme cannot change.{' '}
            <button type="button" className="underline font-medium" onClick={onAddNew}>Add a new biller</button> instead.
          </div>
        )}
        <div>
          <Label>Name *</Label>
          <input className="input" value={form.name} onChange={set('name')} maxLength={100} />
          <FieldError errors={errors} name="name" />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <Label hint="Digits only, up to 5">Prefix *</Label>
            <input className="input" inputMode="numeric" maxLength={5} value={form.prefix}
              onChange={(e) => setForm({ ...form, prefix: e.target.value.replace(/\D/g, '') })} {...lockedProps} />
            <FieldError errors={errors} name="prefix" />
          </div>
          <div>
            <Label hint="UAT for testing">Mode</Label>
            <select className="input" value={form.mode} onChange={set('mode')} {...lockedProps}>
              <option value="UAT">UAT</option>
              <option value="PROD">Production</option>
            </select>
            <FieldError errors={errors} name="mode" />
          </div>
          <div>
            <Label hint="Max 18. Leave empty until Kuickpay confirms it">Consumer number length</Label>
            <input className="input" type="number" min={1} max={18} value={form.consumer_number_length}
              onChange={set('consumer_number_length')} {...lockedProps} />
            <FieldError errors={errors} name="consumer_number_length" />
          </div>
          <div>
            <Label>Check digit scheme</Label>
            <select className="input" value={form.check_digit_scheme} onChange={set('check_digit_scheme')} {...lockedProps}>
              {schemes.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <FieldError errors={errors} name="check_digit_scheme" />
          </div>
          <div>
            <Label>Institution ID</Label>
            <input className="input" maxLength={32} value={form.institution_id} onChange={set('institution_id')} />
            <FieldError errors={errors} name="institution_id" />
          </div>
          <div>
            <Label hint="Name suffix of the Render env vars, not a secret">Credentials key</Label>
            <input className="input" maxLength={50} value={form.credentials_key} onChange={set('credentials_key')} />
            <FieldError errors={errors} name="credentials_key" />
          </div>
        </div>
        <p className="text-xs text-gray-500">The Kuickpay username and password are never entered here. They stay in Render.</p>
        <FormError errors={errors} />
        <EnabledNote enabled={biller?.is_enabled} />
      </div>
    </Modal>
  )
}

export function MappingFormModal({ mapping, billers, mappedSchoolIds, confirm, onClose }) {
  const [form, setForm] = useState({
    school: mapping?.school_id ?? '',
    biller: mapping?.biller_id ?? '',
    settlement_account: mapping?.settlement_account_id ?? '',
    due_day: mapping?.due_day ?? 10,
    allow_voucher_bank_details: mapping?.allow_voucher_bank_details ?? false,
  })
  // Only asked when an existing mapping moves to another biller while the school has open bills.
  const [currentBills, setCurrentBills] = useState('')
  const billerChanged = !!mapping && String(form.biller) !== String(mapping.biller_id)
  const save = useSave({
    create: financeApi.createKuickpayMapping,
    update: financeApi.updateKuickpayMapping,
    id: mapping?.id,
    onDone: onClose,
    successText: mapping ? 'Mapping saved' : 'Mapping added',
  })
  const errors = save.error?.response?.data

  const { data: schoolsRes, isLoading: schoolsLoading } = useQuery({
    queryKey: ['adminSchoolsAll'],
    queryFn: () => schoolsApi.getAllSchools({ page_size: 9999 }),
    enabled: !mapping,
  })
  const schools = (schoolsRes?.data?.results ?? schoolsRes?.data ?? []).filter((s) => !mappedSchoolIds.has(s.id))

  const { data: accountsRes, isFetching: accountsLoading } = useQuery({
    queryKey: ['kuickpayBankAccounts', form.school],
    queryFn: () => financeApi.getKuickpayBankAccounts(form.school),
    enabled: !!form.school,
  })
  const accounts = accountsRes?.data ?? []

  const { data: previewRes, isFetching: previewLoading } = useQuery({
    queryKey: ['kuickpaySwitchPreview', mapping?.id],
    queryFn: () => financeApi.getKuickpaySwitchPreview(mapping.id),
    enabled: billerChanged,
  })
  const preview = previewRes?.data
  const needsChoice = billerChanged && preview?.open_bills > 0
  const newBiller = billers.find((b) => String(b.id) === String(form.biller))

  const submit = async () => {
    const data = { biller: Number(form.biller), settlement_account: Number(form.settlement_account), due_day: Number(form.due_day),
      allow_voucher_bank_details: !!form.allow_voucher_bank_details }
    if (!mapping) data.school = Number(form.school)
    if (needsChoice) {
      data.current_bills = currentBills
      if (currentBills === 'reissue') {
        const ok = await confirm({
          title: 'Reissue current bills?',
          message: `${preview.untouched} unpaid bills will get new numbers from ${newBiller?.name ?? 'the new biller'} straight away. `
            + 'Their old numbers stop working. Bills that already have a payment keep their number.',
          variant: 'warning',
          confirmLabel: 'Reissue',
        })
        if (!ok) return
      }
    }
    save.mutate(data)
  }

  return (
    <Modal
      title={mapping ? `Edit mapping: ${mapping.school}` : 'Add school mapping'}
      onClose={onClose}
      closeOnBackdrop={false}
      footer={<>
        <button className="btn btn-secondary" onClick={onClose} disabled={save.isPending}>Cancel</button>
        <button className="btn btn-primary" onClick={submit}
          disabled={save.isPending || !form.school || !form.biller || !form.settlement_account || (billerChanged && (previewLoading || (needsChoice && !currentBills)))}>
          {save.isPending ? 'Saving...' : mapping ? 'Save changes' : 'Add mapping'}
        </button>
      </>}
    >
      <div className="space-y-4">
        <div>
          <Label>School *</Label>
          {mapping ? (
            <input className="input" value={mapping.school} disabled title="A mapping's school cannot change" />
          ) : (
            <select className="input" value={form.school}
              onChange={(e) => setForm({ ...form, school: e.target.value, settlement_account: '' })}>
              <option value="">{schoolsLoading ? 'Loading…' : 'Choose a school'}</option>
              {schools.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          )}
          <FieldError errors={errors} name="school" />
        </div>
        <div>
          <Label>Biller *</Label>
          <select className="input" value={form.biller} onChange={(e) => { setForm({ ...form, biller: e.target.value }); setCurrentBills('') }}>
            <option value="">Choose a biller</option>
            {billers.map((b) => <option key={b.id} value={b.id}>{b.name} ({b.prefix}, {b.mode})</option>)}
          </select>
          <FieldError errors={errors} name="biller" />
        </div>
        {billerChanged && (
          <SwitchChoice loading={previewLoading} preview={preview} value={currentBills} onChange={setCurrentBills} errors={errors} />
        )}
        <div>
          <Label hint="Only this school's Bank accounts">Settlement account *</Label>
          <select className="input" value={form.settlement_account}
            onChange={(e) => setForm({ ...form, settlement_account: e.target.value })} disabled={!form.school}>
            <option value="">
              {!form.school ? 'Choose a school first' : accountsLoading ? 'Loading…' : accounts.length ? 'Choose an account' : 'This school has no Bank account'}
            </option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
          <FieldError errors={errors} name="settlement_account" />
        </div>
        <div>
          <Label hint="Day of the month printed as the due date (1 to 28)">Due day *</Label>
          <input className="input" type="number" min={1} max={28} value={form.due_day}
            onChange={(e) => setForm({ ...form, due_day: e.target.value })} />
          <FieldError errors={errors} name="due_day" />
        </div>
        <div>
          <label className="flex items-start gap-2 text-sm text-gray-700">
            <input type="checkbox" className="mt-0.5" checked={!!form.allow_voucher_bank_details}
              onChange={(e) => setForm({ ...form, allow_voucher_bank_details: e.target.checked })} />
            <span>
              Allow bank details on vouchers
              <span className="block text-xs text-gray-500">
                Off: vouchers show only the Kuickpay number while Kuickpay is on. Parents who transfer to a printed
                bank account are not marked paid automatically. The settlement account is never printed.
              </span>
            </span>
          </label>
          <FieldError errors={errors} name="allow_voucher_bank_details" />
        </div>
        <FormError errors={errors} />
        <EnabledNote enabled={mapping?.is_enabled} />
      </div>
    </Modal>
  )
}

function SwitchChoice({ loading, preview, value, onChange, errors }) {
  if (loading || !preview) return <p className="text-sm text-gray-500">Checking this school's current bills…</p>
  if (!preview.open_bills) {
    return <p className="text-sm text-gray-600">This school has no current bills. New bills will use the new biller.</p>
  }
  const options = [
    ['keep', 'Keep current numbers', `All ${preview.open_bills} current bills keep their numbers. New numbers start with next month's bills.`],
    ['reissue', 'Reissue now', `${preview.untouched} unpaid bills get new numbers from the new biller now; their old numbers stop working.`
      + (preview.with_payment ? ` ${preview.with_payment} bills that already have a payment keep their number.` : '')],
  ]
  return (
    <div className="p-3 border border-amber-200 bg-amber-50 rounded-lg space-y-2">
      <p className="text-sm font-medium text-amber-900">This school has {preview.open_bills} current bills. What should happen to them?</p>
      {options.map(([key, label, help]) => (
        <label key={key} className="flex items-start gap-2 text-sm cursor-pointer">
          <input type="radio" name="current_bills" className="mt-1" checked={value === key} onChange={() => onChange(key)} />
          <span><span className="font-medium text-gray-900">{label}</span><span className="block text-xs text-gray-600">{help}</span></span>
        </label>
      ))}
      <FieldError errors={errors} name="current_bills" />
    </div>
  )
}

/**
 * Enable / Disable for a biller or mapping. Switching on runs the server's go-live checks
 * (finance.kuickpay.go_live); when they fail, the reasons are listed and nothing changes.
 */
export function EnableControl({ kind, item, confirm, billerOff = false, schoolCount = 0 }) {
  const queryClient = useQueryClient()
  const { showSuccess } = useToast()
  const [problems, setProblems] = useState(null)
  const isBiller = kind === 'biller'
  const name = isBiller ? item.name : item.school
  const call = isBiller ? financeApi.setKuickpayBillerEnabled : financeApi.setKuickpayMappingEnabled

  const mutation = useMutation({
    mutationFn: (enabled) => call(item.id, enabled),
    onSuccess: (_, enabled) => {
      queryClient.invalidateQueries({ queryKey: STATUS_KEY })
      showSuccess(`${name} ${enabled ? 'enabled' : 'disabled'}`)
    },
    onError: (err) => {
      const data = err.response?.data
      setProblems(data?.problems || [firstError(data?.enabled) || firstError(data?.detail) || 'Could not change it. Try again.'])
    },
  })

  const toggle = async () => {
    const enabling = !item.is_enabled
    let message
    if (enabling && isBiller) {
      message = item.mode === 'PROD'
        ? `${name} is a PRODUCTION biller. Kuickpay and banks will be able to look up and pay real bills with prefix ${item.prefix}.`
        : `${name} (UAT) will answer Kuickpay's test requests.`
    } else if (enabling) {
      message = `Parents of ${name} will be able to pay through Kuickpay.`
        + (billerOff ? ' Its biller is still off, so bills cannot be looked up until the biller is enabled too.' : '')
    } else {
      message = isBiller
        ? `Kuickpay will not be able to look up or pay any bill with prefix ${item.prefix}${schoolCount ? ` (${schoolCount} school${schoolCount > 1 ? 's' : ''})` : ''} until it is enabled again.`
        : `Parents of ${name} will not be able to look up or pay bills through Kuickpay until it is enabled again.`
    }
    const ok = await confirm({
      title: `${enabling ? 'Enable' : 'Disable'} ${name}?`,
      message,
      variant: enabling && !(isBiller && item.mode === 'PROD') ? 'primary' : 'warning',
      confirmLabel: enabling ? 'Enable' : 'Disable',
    })
    if (ok) mutation.mutate(enabling)
  }

  return (
    <>
      <button type="button" onClick={toggle} disabled={mutation.isPending}
        className={`text-sm font-medium disabled:opacity-50 ${item.is_enabled ? 'text-red-600 hover:underline' : 'text-green-700 hover:underline'}`}>
        {mutation.isPending ? 'Saving...' : item.is_enabled ? 'Disable' : 'Enable'}
      </button>
      {problems && (
        <Modal title={`Cannot enable ${name} yet`} size="md" layer="top" onClose={() => setProblems(null)}
          footer={<button className="btn btn-primary" onClick={() => setProblems(null)}>OK</button>}>
          <ul className="list-disc pl-5 space-y-1 text-sm text-gray-700">
            {problems.map((p) => <li key={p}>{p}</li>)}
          </ul>
        </Modal>
      )}
    </>
  )
}
