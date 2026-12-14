import React, { useEffect, useMemo, useState } from 'react';
import { StyleSheet, Switch, Text, TouchableOpacity, View } from 'react-native';
import { financeApi } from '../../services/api';
import { todayString } from '../../services/attendanceEntry';
import {
  bankLabel, defaultDueDate, issueMissingVoucherNumbers, NOTE_MAX, settingsChanged, settingsForm, settingsPayload, validateSettings, voucherDownloadParams,
  voucherFileName, withOnlyUnpaid, type VoucherPreview, type VoucherSettings, type VoucherSettingsForm,
} from '../../services/feeVouchers';
import { formatMoney } from '../../services/feeCollect';
import { shareReportFile } from '../../services/reportShare';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import FormSheet from '../inventory/FormSheet';
import DateField from '../ui/DateField';
import SegmentedTabs from '../ui/SegmentedTabs';
import Select from '../ui/Select';
import Input from '../ui/Input';
import Button from '../ui/Button';
import { useToast } from '../ui/Toast';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

// Fee vouchers for the month: pick the due date (the school's due day, or a week from today once that
// has passed), preview the first vouchers, then share the A4 PDF. Same steps as the web dialog.
export default function VoucherSheet({ visible, onClose, month, year, params, canEditSettings = false }: {
  visible: boolean;
  onClose: () => void;
  month: number;
  year: number;
  params: Record<string, string | number>;
  // Admin and principal change the school's voucher settings; everyone else sees them read-only.
  canEditSettings?: boolean;
}) {
  const toast = useToast();
  const today = todayString();
  const settings = useScopedQuery('voucherSettings', [], async () => (await financeApi.getVoucherSettings()).data as VoucherSettings, { enabled: visible });
  const due = useMemo(
    () => (settings.data ? defaultDueDate(year, month, settings.data.due_day, today) : null),
    [settings.data, year, month, today],
  );
  const [dueDate, setDueDate] = useState('');
  const [preview, setPreview] = useState<VoucherPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [issuing, setIssuing] = useState<string | null>(null);
  const [copies, setCopies] = useState<'both' | 'student'>('both');
  const [onlyUnpaid, setOnlyUnpaid] = useState(true);
  const [showSettings, setShowSettings] = useState(false);
  const [form, setForm] = useState<VoucherSettingsForm | null>(null);
  const [saving, setSaving] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  useEffect(() => {
    if (visible && due) setDueDate(due.date);
    if (!visible) { setPreview(null); setError(null); setCopies('both'); setOnlyUnpaid(params.only_unpaid !== 0); setShowSettings(false); setSettingsError(null); }
  }, [visible, due]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (settings.data) setForm(settingsForm(settings.data)); }, [settings.data]);

  const changed = !!form && !!settings.data && settingsChanged(form, settings.data);
  const banks = settings.data?.bank_accounts ?? [];
  const bankLocked = !!settings.data?.bank_details_locked;

  const saveSettings = async () => {
    if (!form) return;
    const problem = validateSettings(form);
    if (problem) return setSettingsError(problem);
    setSaving(true);
    setSettingsError(null);
    try {
      await financeApi.updateVoucherSettings(settingsPayload(form));
      await settings.refetch();
      setPreview(null);
      toast.success('Voucher settings saved.');
    } catch (e) {
      setSettingsError((e as { response?: { data?: { detail?: string } } })?.response?.data?.detail ?? 'Could not save the settings.');
    } finally {
      setSaving(false);
    }
  };

  const withDue = () => ({ ...withOnlyUnpaid(params, onlyUnpaid), ...(dueDate ? { due_date: dueDate } : {}) });

  // Students without a Kuickpay number get one first, so no slip goes out without it.
  const ensureNumbers = async () => {
    const data = (await financeApi.previewFeeVouchers(withDue())).data as VoucherPreview;
    const missing = data.kuickpay?.missing_numbers || 0;
    if (missing > 0) {
      setIssuing(`Issuing Kuickpay numbers: 0 of ${missing}`);
      try {
        await issueMissingVoucherNumbers(
          missing,
          async () => (await financeApi.issueVoucherNumbers(withDue())).data as { enabled: boolean; remaining: number },
          (done, total) => setIssuing(`Issuing Kuickpay numbers: ${done} of ${total}`),
        );
      } finally {
        setIssuing(null);
      }
      return (await financeApi.previewFeeVouchers(withDue())).data as VoucherPreview;
    }
    return data;
  };

  const loadPreview = async () => {
    setBusy(true);
    setError(null);
    try {
      const data = await ensureNumbers();
      if (!data.count) setError('Nobody in this list owes anything for this month.');
      setPreview(data);
    } catch {
      setError('Could not load the preview.');
    } finally {
      setBusy(false);
    }
  };

  const share = async () => {
    setBusy(true);
    setError(null);
    try {
      await ensureNumbers();
      await shareReportFile(async () => {
        const res = await financeApi.downloadFeeVouchers(voucherDownloadParams(withDue(), copies === 'student'));
        if (Number((res.headers as Record<string, string>)?.['x-voucher-count'] ?? -1) === 0) {
          throw new Error('Nobody in this list owes anything for this month.');
        }
        return res as { data: ArrayBuffer };
      }, voucherFileName(month, year, copies === 'student'), 'pdf');
      onClose();
    } catch (e) {
      setError((e as Error)?.message || 'Could not make the vouchers.');
      toast.error('Could not make the vouchers.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <FormSheet visible={visible} title="Fee vouchers" onClose={onClose} onSubmit={share} submitLabel="Share PDF" busy={busy}
      error={error} secondaryLabel="Preview" onSecondary={loadPreview}>
      <SegmentedTabs tabs={[{ value: 'both', label: 'School + student copy' }, { value: 'student', label: 'Student copies only' }]} value={copies} onChange={setCopies} />
      <Text style={styles.hint}>
        {copies === 'student'
          ? 'A4 paper, 6 students per page, only the student copy (half the paper).'
          : 'A4 paper, 3 students per page, a school copy and a student copy each.'} Totals include unpaid dues from earlier months.
      </Text>
      <DateField label="Due date on these vouchers" value={dueDate} onChange={(v) => { setDueDate(v); setPreview(null); }} />
      {due?.late ? (
        <Text style={styles.warn}>The school's due date for this month ({due.usual}) has passed, so these vouchers are due a week from today. Change it above if needed.</Text>
      ) : null}
      <View style={styles.switchRow}>
        <Text style={styles.switchText}>Only students who still owe money</Text>
        <Switch value={onlyUnpaid} onValueChange={(v) => { setOnlyUnpaid(v); setPreview(null); }} accessibilityLabel="Only students who still owe money" />
      </View>

      <TouchableOpacity accessibilityRole="button" accessibilityState={{ expanded: showSettings }} onPress={() => setShowSettings((v) => !v)} hitSlop={8}>
        <Text style={styles.link}>{showSettings ? '▾' : '▸'} Voucher settings (this school)</Text>
      </TouchableOpacity>
      {showSettings && form ? (
        <View style={styles.settings}>
          <Select label="Due day of the month" value={form.dueDay} disabled={!canEditSettings}
            onChange={(v) => setForm((f) => f && { ...f, dueDay: Number(v) })}
            options={Array.from({ length: 28 }, (_, i) => ({ value: i + 1, label: String(i + 1) }))} />
          <Select label="Bank account printed" value={form.bankId ?? -1} disabled={!canEditSettings || bankLocked}
            onChange={(v) => setForm((f) => f && { ...f, bankId: v === -1 ? null : Number(v) })}
            options={[{ value: -1, label: 'None' }, ...banks.map((b) => ({ value: b.id, label: bankLabel(b) }))]} />
          {bankLocked ? (
            <Text style={styles.warn}>Bank details are hidden while Kuickpay is on, so parents pay with the Kuickpay number and the fee is marked paid automatically. Ask Education AI support if you need them printed.</Text>
          ) : null}
          {!bankLocked && banks.length === 0 ? <Text style={styles.hint}>No bank account yet. Add one with bank details under Finance › Accounts.</Text> : null}
          <Input label="Note on voucher (optional)" value={form.note} editable={canEditSettings} maxLength={NOTE_MAX}
            placeholder="e.g. A late fee of Rs 200 applies after the due date." onChangeText={(v) => setForm((f) => f && { ...f, note: v })} />
          {settings.data?.kuickpay_enabled ? (
            <Text style={styles.hint}>Kuickpay is on: each voucher also shows the student's Kuickpay number. The due day is used for Kuickpay bills too.</Text>
          ) : null}
          {!canEditSettings ? <Text style={styles.hint}>Only the school admin or principal can change these.</Text> : null}
          {settingsError ? <Text style={styles.error} accessibilityRole="alert">{settingsError}</Text> : null}
          {canEditSettings && changed ? (
            <View style={styles.saveRow}>
              <Button title="Save settings" size="sm" onPress={saveSettings} loading={saving} disabled={saving} />
              <Text style={styles.hint}>Save before sharing.</Text>
            </View>
          ) : null}
        </View>
      ) : null}

      {issuing ? <Text style={styles.hint}>{issuing}</Text> : null}
      {preview?.kuickpay?.not_payable?.length ? (
        <Text style={styles.warn}>{preview.kuickpay.not_payable.length} voucher{preview.kuickpay.not_payable.length === 1 ? '' : 's'} will show no Kuickpay number because the bill is paused. Those parents pay at the bank or office.</Text>
      ) : null}
      {preview && preview.count > 0 ? (
        <View>
          <Text style={styles.hint}>Preview: {preview.count} voucher{preview.count === 1 ? '' : 's'}. First ones shown.</Text>
          {preview.vouchers.slice(0, 2).map((v) => (
            <View key={v.student_id} style={styles.card} accessibilityLabel={`Voucher for ${v.student_name}`}>
              <Text style={styles.school}>{preview.school_name}</Text>
              <Text style={styles.who}>{v.student_name}  ·  {v.class_label}</Text>
              <Text style={styles.small}>Voucher {v.voucher_number}  ·  Due {v.due_date}</Text>
              {v.lines.map((l) => <Row key={l.label} label={l.label} value={formatMoney(Number(l.amount))} />)}
              {Number(v.discount) > 0 ? <Row label="Less: discount" value={`-${formatMoney(Number(v.discount))}`} /> : null}
              <Row label="Previous unpaid" value={formatMoney(Number(v.previous_unpaid))} />
              {Number(v.paid) > 0 ? <Row label="Less: already paid" value={`-${formatMoney(Number(v.paid))}`} /> : null}
              <Row label="Total payable" value={formatMoney(Number(v.total_payable))} bold />
              {preview.bank ? <Text style={styles.small}>Pay at bank: {preview.bank.bank_name}{preview.bank.account_number ? `, A/C ${preview.bank.account_number}` : ''}</Text> : null}
              {v.kuickpay_number ? <Text style={styles.small}>Kuickpay No. {v.kuickpay_number}</Text> : null}
            </View>
          ))}
        </View>
      ) : null}
    </FormSheet>
  );
}

function Row({ label, value, bold }: { label: string; value: string; bold?: boolean }) {
  return (
    <View style={styles.row}>
      <Text style={[styles.rowText, bold && styles.bold]}>{label}</Text>
      <Text style={[styles.rowText, bold && styles.bold]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  hint: { fontSize: FontSize.sm, color: Colors.textSecondary, marginBottom: Spacing.sm },
  warn: { fontSize: FontSize.sm, color: Colors.warning, backgroundColor: Colors.warningLight, padding: Spacing.sm, borderRadius: BorderRadius.sm, marginBottom: Spacing.sm },
  card: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, padding: Spacing.sm, marginBottom: Spacing.sm, backgroundColor: Colors.surface },
  school: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.text },
  who: { fontSize: FontSize.sm, color: Colors.text, marginTop: 2 },
  small: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
  row: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 2 },
  rowText: { fontSize: FontSize.sm, color: Colors.text },
  bold: { fontWeight: '700' },
  switchRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.sm },
  switchText: { fontSize: FontSize.sm, color: Colors.text, flex: 1 },
  link: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600', marginBottom: Spacing.sm },
  settings: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, padding: Spacing.sm, marginBottom: Spacing.sm, gap: Spacing.xs },
  error: { fontSize: FontSize.sm, color: Colors.error },
  saveRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
});
