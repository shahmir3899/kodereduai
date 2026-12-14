import React, { useEffect, useState } from 'react';
import { ScrollView, Text, TextInput, StyleSheet } from 'react-native';
import { todayString } from '../../services/attendanceEntry';
import {
  PAYMENT_METHODS, buildEditPatch, editPaymentForm, feeLabel, formatMoney, kuickpayFloor, validateEditPayment,
  type EditPaymentForm, type FeePayment,
} from '../../services/feeCollect';
import { useRecordPayment } from '../../hooks/useFees';
import BottomSheet from '../ui/BottomSheet';
import Select from '../ui/Select';
import DateField from '../ui/DateField';
import Button from '../ui/Button';
import { useToast } from '../ui/Toast';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

interface Account { id: number; name: string; is_active?: boolean }

// Corrects a fee that already has money on it: the web fee table's click-to-edit cells. The
// received amount is the total, so a wrong entry can be lowered or reversed (0). canEditDue (admin
// and principal) also unlocks the amount due and previous balance, as on the web.
export default function FeeEditPaymentSheet({ fee, onClose, accounts, canEditDue }: {
  fee: FeePayment | null; onClose: () => void; accounts: Account[]; canEditDue: boolean;
}) {
  const toast = useToast();
  const save = useRecordPayment();
  const today = todayString();
  const [form, setForm] = useState<EditPaymentForm | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setForm(fee ? editPaymentForm(fee, today) : null);
    setError(null);
  }, [fee, today]);

  // The fee's own account stays choosable even if it was switched off since.
  const options = accounts
    .filter((a) => a.is_active !== false || a.id === fee?.account)
    .map((a) => ({ value: a.id, label: a.name }));
  const set = (patch: Partial<EditPaymentForm>) => { setForm((f) => (f ? { ...f, ...patch } : f)); setError(null); };

  const submit = async () => {
    if (!fee || !form) return;
    const problem = validateEditPayment(form, fee, today, canEditDue);
    if (problem) return setError(problem);
    try {
      await save.mutateAsync({ id: fee.id, data: buildEditPatch(form, canEditDue) });
      toast.success(`Updated ${fee.student_name}: ${feeLabel(fee)}.`);
      onClose();
    } catch (e: any) {
      if (!e?.response) return setError('No connection. Check your internet and try again.');
      const d = e.response?.data ?? {};
      const first = (v: unknown) => (Array.isArray(v) ? v[0] : v);
      setError(String(first(d.detail) || first(d.amount_paid) || first(d.account) || first(d.amount_due)
        || first(d.previous_balance) || first(d.payment_date) || 'Could not save the change.'));
    }
  };

  const floor = fee ? kuickpayFloor(fee) : 0;

  return (
    <BottomSheet visible={!!fee && !!form} onClose={onClose} title="Edit payment">
      {fee && form ? (
        <ScrollView contentContainerStyle={styles.sheet} keyboardShouldPersistTaps="handled">
          <Text style={styles.who}>{fee.student_name}  ·  {feeLabel(fee)}</Text>
          <Text style={styles.sub}>
            Stored now: received {formatMoney(Number(fee.amount_paid))} of {formatMoney(Number(fee.amount_due))}
            {fee.account_name ? ` into ${fee.account_name}` : ''}.
            {floor > 0 ? ` ${formatMoney(floor)} came through Kuickpay and cannot be removed.` : ''}
          </Text>

          <Text style={styles.label}>Total received (0 reverses it)</Text>
          <TextInput style={styles.input} keyboardType="decimal-pad" value={form.received} selectTextOnFocus
            onChangeText={(t) => set({ received: t.replace(',', '.') })} />
          {canEditDue ? (
            <>
              <Text style={styles.label}>Amount due</Text>
              <TextInput style={styles.input} keyboardType="decimal-pad" value={form.due} selectTextOnFocus
                onChangeText={(t) => set({ due: t.replace(',', '.') })} />
              <Text style={styles.label}>Previous balance</Text>
              <TextInput style={styles.input} keyboardType="decimal-pad" value={form.previousBalance} selectTextOnFocus
                onChangeText={(t) => set({ previousBalance: t.replace(',', '.') })} />
            </>
          ) : null}
          <Select label="Account" value={form.account} options={options} onChange={(v) => set({ account: v })} placeholder="Select account" />
          <Select label="Method" value={form.method} options={PAYMENT_METHODS.map((m) => ({ value: m.value, label: m.label }))}
            onChange={(v) => set({ method: String(v) })} />
          <DateField label="Payment date" value={form.date} onChange={(v) => set({ date: v })} maximumDate={new Date()} />
          <Text style={styles.label}>Receipt # (optional)</Text>
          <TextInput style={styles.input} value={form.receipt} onChangeText={(t) => set({ receipt: t })} />
          <Text style={styles.label}>Notes (optional)</Text>
          <TextInput style={[styles.input, styles.multi]} multiline value={form.notes} onChangeText={(t) => set({ notes: t })} />
          {error ? <Text style={styles.error}>{error}</Text> : null}
          <Button title="Save changes" onPress={submit} loading={save.isPending} fullWidth size="lg" />
        </ScrollView>
      ) : null}
    </BottomSheet>
  );
}

const styles = StyleSheet.create({
  sheet: { padding: Spacing.lg, paddingBottom: Spacing.xxxl },
  who: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2, marginBottom: Spacing.lg },
  label: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text, marginBottom: Spacing.xs },
  input: {
    backgroundColor: Colors.surface, borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md,
    paddingHorizontal: Spacing.md, paddingVertical: Spacing.md, fontSize: FontSize.md, color: Colors.text, marginBottom: Spacing.lg,
  },
  multi: { minHeight: 70, textAlignVertical: 'top' },
  error: { fontSize: FontSize.sm, color: Colors.error, marginBottom: Spacing.md },
});
