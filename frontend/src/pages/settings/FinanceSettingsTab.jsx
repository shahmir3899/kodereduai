import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { financeApi, schoolsApi } from '../../services/api'
import Button from '../../components/ui/Button'
import LoadingState from '../../components/ui/LoadingState'
import { useToast } from '../../components/Toast'
import { schoolToday } from '../../utils/schoolTime'
import VoucherCard from '../fee-collection/VoucherCard'
import {
  changedSettings, NOTE_MAX, sampleVoucher, settingsForm, STAMP_NAME_MAX, STAMP_OPTIONS, stampChoice, stampPatch, studentsPerPage,
} from '../fee-collection/voucherSettings'
import VoucherAccounts from './VoucherAccounts'

function Check({ label, help, checked, disabled, onChange }) {
  return (
    <label className={`flex items-start gap-3 py-1.5 text-sm ${disabled ? 'opacity-60' : 'cursor-pointer'}`}>
      <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-gray-300" checked={checked} disabled={disabled}
        onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="font-medium text-gray-700 dark:text-gray-200">{label}</span>
        {help && <span className="block text-xs text-gray-500">{help}</span>}
      </span>
    </label>
  )
}

const SHOW_OPTIONS = [
  ['logo', 'School logo'],
  ['contact', 'School phone and address'],
  ['parent_name', 'Father/guardian name'],
  ['discount', 'Discount on its own line', 'Off: each fee prints after its discount. The total is the same.'],
]

/**
 * Settings > Finance: what this school's fee vouchers show. Kuickpay and bank transfer are separate
 * choices: a school prints either, both or neither. Admin and principal only; the API enforces it too.
 */
export default function FinanceSettingsTab() {
  const queryClient = useQueryClient()
  const { showError, showSuccess } = useToast()
  const [draft, setDraft] = useState(null) // null = nothing edited, so a refetch shows through
  const settingsQuery = useQuery({
    queryKey: ['voucherSettings'],
    queryFn: () => financeApi.getVoucherSettings().then((r) => r.data),
  })
  const { data: schoolRes } = useQuery({ queryKey: ['currentSchool'], queryFn: () => schoolsApi.getMySchool() })
  const settings = settingsQuery.data
  const school = schoolRes?.data

  const errorText = (err, fallback) => err.response?.data?.detail || fallback
  const saveMutation = useMutation({
    mutationFn: (changes) => financeApi.updateVoucherSettings(changes),
    onSuccess: (res) => {
      queryClient.setQueryData(['voucherSettings'], res.data)
      setDraft(null)
      showSuccess('Finance settings saved')
    },
    onError: (err) => showError(errorText(err, 'Could not save the settings')),
  })
  const sampleMutation = useMutation({
    mutationFn: (changes) => financeApi.downloadSampleVoucher(changes),
    onSuccess: (res) => {
      const url = URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }))
      const a = document.createElement('a')
      a.href = url
      a.download = 'fee-voucher-sample.pdf'
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
    },
    onError: () => showError('Could not create the sample PDF'),
  })

  if (settingsQuery.isLoading) return <LoadingState />
  if (!settings) {
    return (
      <div className="card py-8 text-center text-sm text-gray-500">
        <p>Could not load the finance settings.</p>
        <Button variant="secondary" size="sm" className="mt-3" onClick={() => settingsQuery.refetch()}>Try again</Button>
      </div>
    )
  }

  const form = draft || settingsForm(settings)
  const set = (patch) => setDraft({ ...form, ...patch })
  const setShow = (key, on) => set({ voucher_show: { ...form.voucher_show, [key]: on } })
  const changes = changedSettings(form, settings)
  const dirty = Object.keys(changes).length > 0
  const sample = sampleVoucher(form, settings, school, schoolToday())
  const studentOnly = form.default_copies === 'student'
  const strips = form.voucher_bank_account_ids.length > 1 ? 2 : 3

  return (
    <div className="space-y-6">
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="space-y-6">
          <div className="card">
            <h3 className="font-medium text-gray-900">How parents can pay</h3>
            <p className="mb-3 text-sm text-gray-500">The ways to pay printed on each fee voucher.</p>

            {settings.kuickpay_enabled ? (
              <>
                <Check label="Kuickpay number" checked={form.print_kuickpay} onChange={(on) => set({ print_kuickpay: on })}
                  help="Fees paid this way are marked paid automatically." />
                {!form.print_kuickpay && (
                  <p className="mb-2 rounded bg-amber-50 p-2 text-xs text-amber-800">
                    Vouchers will not show the Kuickpay number. Parents can still see it in the app.
                  </p>
                )}
              </>
            ) : (
              <p className="py-1.5 text-sm text-gray-500">Kuickpay is not active for this school, so no Kuickpay number prints.</p>
            )}

            <div className="my-3 border-y border-gray-200 py-3 dark:border-gray-700">
              <VoucherAccounts accounts={settings.bank_accounts || []} ids={form.voucher_bank_account_ids}
                proofNumber={form.transfer_proof_number} onChange={set} />
            </div>

            <Check label={'"You can also pay at the office"'} checked={form.print_office_line}
              onChange={(on) => set({ print_office_line: on })} help="Added beside the due date when another way to pay is printed." />
          </div>

          <div className="card">
            <h3 className="mb-2 font-medium text-gray-900">What prints</h3>
            {SHOW_OPTIONS.map(([key, label, help]) => (
              <Check key={key} label={label} help={key === 'contact' && !settings.contact_line
                ? 'No phone or address is saved for this school yet. Ask Education AI support to add them.' : help}
                checked={form.voucher_show[key]} onChange={(on) => setShow(key, on)} />
            ))}
            <label className="mt-3 block max-w-xs">
              <span className="label">Signature or stamp</span>
              <select className="input" value={stampChoice(form)} onChange={(e) => set(stampPatch(form, e.target.value))}>
                {STAMP_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            {stampChoice(form) === 'digital' && (
              <label className="mt-3 block max-w-xs">
                <span className="label">School name on the stamp</span>
                <input className="input" maxLength={STAMP_NAME_MAX} value={form.stamp_name} placeholder={settings.stamp_name_default}
                  onChange={(e) => set({ stamp_name: e.target.value })} />
                <span className="text-xs text-gray-500">
                  Use a short name. Left empty, it prints {settings.stamp_name_default}. The stamp says &quot;Digitally issued&quot;, not paid.
                </span>
              </label>
            )}
            <label className="mt-3 block">
              <span className="label">Note <span className="font-normal text-gray-400">(optional)</span></span>
              <textarea className="input" rows={2} maxLength={NOTE_MAX} value={form.voucher_note}
                placeholder="e.g. A late fee of Rs 200 applies after the due date."
                onChange={(e) => set({ voucher_note: e.target.value.replace(/\n/g, ' ') })} />
              <span className="text-xs text-gray-400">{form.voucher_note.length}/{NOTE_MAX}</span>
            </label>
          </div>

          <div className="card">
            <h3 className="font-medium text-gray-900">When printing</h3>
            <p className="mb-3 text-sm text-gray-500">What the Print Vouchers window starts with. The last two can be changed for one print.</p>
            <label className="block max-w-xs">
              <span className="label">Due day of the month</span>
              <select className="input" value={form.due_day} onChange={(e) => set({ due_day: Number(e.target.value) })}>
                {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
              {settings.kuickpay_enabled && <span className="text-xs text-gray-500">Also the due day of Kuickpay bills.</span>}
            </label>
            <label className="mt-3 block max-w-xs">
              <span className="label">Copies</span>
              <select className="input" value={form.default_copies} onChange={(e) => set({ default_copies: e.target.value })}>
                <option value="both">School and student copies ({studentsPerPage(strips, false)} students per page)</option>
                <option value="student">Student copies only ({studentsPerPage(strips, true)} students per page)</option>
              </select>
            </label>
            <div className="mt-2">
              <Check label="Only students who still owe money" checked={form.default_only_unpaid}
                onChange={(on) => set({ default_only_unpaid: on })} />
            </div>
          </div>
        </div>

        <div className="card lg:sticky lg:top-4" aria-label="Sample voucher">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h3 className="font-medium text-gray-900">Sample voucher</h3>
            <Button variant="secondary" size="sm" onClick={() => sampleMutation.mutate(changes)} disabled={sampleMutation.isPending}>
              {sampleMutation.isPending ? 'Preparing...' : 'Download sample PDF'}
            </Button>
          </div>
          <VoucherCard v={sample.v} data={sample.data} copyLabel={studentOnly ? 'STUDENT COPY' : 'SCHOOL COPY'} />
          <p className="mt-2 text-xs text-gray-500">Made-up student and amounts. It changes as you edit.</p>
        </div>
      </div>

      {settings.last_change && (
        <p className="text-xs text-gray-500">
          Last changed{settings.last_change.by ? ` by ${settings.last_change.by}` : ''} on {new Date(settings.last_change.at).toLocaleString()}.
        </p>
      )}

      {dirty && (
        // pr-24 keeps the buttons clear of the Aura button, which floats over this corner.
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-end gap-2 rounded-lg border border-gray-200 bg-white p-3 pr-24 shadow-lg dark:border-gray-700 dark:bg-gray-800">
          <span className="mr-auto text-sm text-gray-600 dark:text-gray-300">You have unsaved changes.</span>
          <Button variant="secondary" onClick={() => setDraft(null)} disabled={saveMutation.isPending}>Discard</Button>
          <Button onClick={() => saveMutation.mutate(changes)} disabled={saveMutation.isPending}>
            {saveMutation.isPending ? 'Saving...' : 'Save changes'}
          </Button>
        </div>
      )}
    </div>
  )
}
