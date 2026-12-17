import React, { useEffect, useMemo, useState } from 'react';
import { StyleSheet, Switch, Text, TouchableOpacity, View } from 'react-native';
import { useRouter, type Href } from 'expo-router';
import { financeApi } from '../../services/api';
import { todayString } from '../../services/attendanceEntry';
import {
  defaultDueDate, issueMissingVoucherNumbers, printedLines, studentsPerPage, voucherDownloadParams, voucherFileName, withOnlyUnpaid,
  type VoucherCopies, type VoucherPreview, type VoucherSettings,
} from '../../services/feeVouchers';
import { shareReportFile } from '../../services/reportShare';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import FormSheet from '../inventory/FormSheet';
import VoucherCard from './VoucherCard';
import DateField from '../ui/DateField';
import SegmentedTabs from '../ui/SegmentedTabs';
import { useToast } from '../ui/Toast';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

// Fee vouchers for the month: pick the due date (the school's due day, or a week from today once that
// has passed), preview the first vouchers, then share the A4 PDF. Same steps as the web dialog. What prints is
// the school's choice on the voucher settings screen; here it is only summed up.
export default function VoucherSheet({ visible, onClose, month, year, params, canEditSettings = false }: {
  visible: boolean;
  onClose: () => void;
  month: number;
  year: number;
  params: Record<string, string | number>;
  // Admin and principal get a link to the voucher settings; only their screens pass this.
  canEditSettings?: boolean;
}) {
  const toast = useToast();
  const router = useRouter();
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
  // null = not touched for this print, so the school's defaults apply.
  const [copiesChoice, setCopies] = useState<VoucherCopies | null>(null);
  const [onlyUnpaidChoice, setOnlyUnpaid] = useState<boolean | null>(null);
  const copies = copiesChoice ?? settings.data?.default_copies ?? 'both';
  const onlyUnpaid = onlyUnpaidChoice ?? settings.data?.default_only_unpaid ?? true;

  useEffect(() => {
    if (visible && due) setDueDate(due.date);
    if (!visible) { setPreview(null); setError(null); setCopies(null); setOnlyUnpaid(null); }
  }, [visible, due]); // eslint-disable-line react-hooks/exhaustive-deps
  const printed = settings.data ? printedLines(settings.data) : null;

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
    <FormSheet visible={visible} title="Fee vouchers" onClose={onClose} onSubmit={share} submitLabel="Share PDF" busy={busy || settings.isLoading}
      error={error} secondaryLabel="Preview" onSecondary={loadPreview}>
      <SegmentedTabs tabs={[{ value: 'both', label: 'School + student copy' }, { value: 'student', label: 'Student copies only' }]} value={copies} onChange={setCopies} />
      <Text style={styles.hint}>
        {copies === 'student'
          ? `A4 paper, ${studentsPerPage(settings.data?.strips_per_page, true)} students per page, only the student copy (half the paper).`
          : `A4 paper, ${studentsPerPage(settings.data?.strips_per_page, false)} students per page, a school copy and a student copy each.`} Totals include unpaid dues from earlier months.
      </Text>
      <DateField label="Due date on these vouchers" value={dueDate} onChange={(v) => { setDueDate(v); setPreview(null); }} />
      {due?.late ? (
        <Text style={styles.warn}>The school's due date for this month ({due.usual}) has passed, so these vouchers are due a week from today. Change it above if needed.</Text>
      ) : null}
      <View style={styles.switchRow}>
        <Text style={styles.switchText}>Only students who still owe money</Text>
        <Switch value={onlyUnpaid} onValueChange={(v) => { setOnlyUnpaid(v); setPreview(null); }} accessibilityLabel="Only students who still owe money" />
      </View>

      {settings.data ? (
        <View style={styles.settings}>
          <Text style={styles.settingsTitle}>Printed on these vouchers</Text>
          {printed
            ? printed.map((line) => <Text key={line} style={styles.line}>•  {line}</Text>)
            : <Text style={styles.line}>The ways to pay and the note are set by the school admin.</Text>}
          {canEditSettings ? (
            <TouchableOpacity accessibilityRole="link" hitSlop={8} onPress={() => { onClose(); router.push('/(admin)/voucher-settings' as Href); }}>
              <Text style={styles.link}>Change in Settings</Text>
            </TouchableOpacity>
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
            <VoucherCard key={v.student_id} v={v} data={preview} />
          ))}
        </View>
      ) : null}
    </FormSheet>
  );
}

const styles = StyleSheet.create({
  hint: { fontSize: FontSize.sm, color: Colors.textSecondary, marginBottom: Spacing.sm },
  warn: { fontSize: FontSize.sm, color: Colors.warning, backgroundColor: Colors.warningLight, padding: Spacing.sm, borderRadius: BorderRadius.sm, marginBottom: Spacing.sm },
  switchRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: Spacing.sm },
  switchText: { fontSize: FontSize.sm, color: Colors.text, flex: 1 },
  settings: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, padding: Spacing.sm, marginBottom: Spacing.sm, gap: Spacing.xs },
  settingsTitle: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.text },
  line: { fontSize: FontSize.sm, color: Colors.textSecondary },
  link: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600', paddingVertical: Spacing.xs },
});
