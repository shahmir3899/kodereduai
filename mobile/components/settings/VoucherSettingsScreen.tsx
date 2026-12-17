import React, { useState } from 'react';
import { StyleSheet, Switch, Text, View } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { financeApi } from '../../services/api';
import { todayString } from '../../services/attendanceEntry';
import {
  changedSettings, NOTE_MAX, sampleVoucher, settingsForm, SHOW_OPTIONS, STAMP_NAME_MAX, STAMP_OPTIONS, stampChoice, stampPatch,
  studentsPerPage, type VoucherSettings, type VoucherSettingsForm,
} from '../../services/feeVouchers';
import { inventoryErrorMessage } from '../../services/inventory';
import { scopedKey } from '../../services/queryRules';
import { shareReportFile } from '../../services/reportShare';
import { useAuth } from '../../contexts/AuthContext';
import { useRefreshControl } from '../../hooks/useRefreshControl';
import { useSchoolProfile } from '../../hooks/useSchoolProfile';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import VoucherCard from '../finance/VoucherCard';
import Button from '../ui/Button';
import Card from '../ui/Card';
import FormScreen from '../ui/FormScreen';
import Input from '../ui/Input';
import QueryBoundary from '../ui/QueryBoundary';
import Select from '../ui/Select';
import { useToast } from '../ui/Toast';
import VoucherAccounts from './VoucherAccounts';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

// What this school's fee vouchers show, as on the web's Settings > Finance tab. Kuickpay and bank
// transfer are separate choices. Admin and principal only; the server refuses everyone else.
export default function VoucherSettingsScreen() {
  const q = useScopedQuery('voucherSettings', [], async () => (await financeApi.getVoucherSettings()).data as VoucherSettings);
  if (!q.data) return <View style={styles.wait}><QueryBoundary query={q} isEmpty={() => false}>{() => null}</QueryBoundary></View>;
  return <Body settings={q.data} refetch={q.refetch} />;
}

function Toggle({ label, hint, value, onChange }: { label: string; hint?: string; value: boolean; onChange: (on: boolean) => void }) {
  return (
    <View style={styles.toggle}>
      <View style={styles.flex}>
        <Text style={styles.value}>{label}</Text>
        {hint ? <Text style={styles.hint}>{hint}</Text> : null}
      </View>
      <Switch value={value} onValueChange={onChange} accessibilityLabel={label} />
    </View>
  );
}

function Body({ settings, refetch }: { settings: VoucherSettings; refetch: () => Promise<unknown> }) {
  const toast = useToast();
  const qc = useQueryClient();
  const { activeSchool } = useAuth();
  const school = useSchoolProfile();
  const refreshControl = useRefreshControl(refetch);
  const [draft, setDraft] = useState<VoucherSettingsForm | null>(null); // null = nothing edited
  const [busy, setBusy] = useState<'save' | 'sample' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const form = draft ?? settingsForm(settings);
  const set = (patch: Partial<VoucherSettingsForm>) => { setError(null); setDraft({ ...form, ...patch }); };
  const changes = changedSettings(form, settings);
  const dirty = Object.keys(changes).length > 0;
  const strips = form.voucher_bank_account_ids.length > 1 ? 2 : 3;
  const sample = sampleVoucher(form, settings, school.data, todayString());

  const keep = (data: Partial<VoucherSettings>) => qc.setQueryData<VoucherSettings>(
    scopedKey('voucherSettings', activeSchool?.id ?? 0, []), (old) => ({ ...(old ?? settings), ...data }),
  );

  const save = async () => {
    setBusy('save');
    setError(null);
    try {
      keep((await financeApi.updateVoucherSettings(changes)).data as VoucherSettings);
      setDraft(null);
      toast.success('Voucher settings saved.');
    } catch (e) {
      setError(inventoryErrorMessage(e, 'Could not save the settings.'));
    } finally { setBusy(null); }
  };

  const shareSample = async () => {
    setBusy('sample');
    try {
      await shareReportFile(
        async () => (await financeApi.downloadSampleVoucher(changes)) as { data: ArrayBuffer }, 'fee-voucher-sample.pdf', 'pdf',
      );
    } catch {
      toast.error('Could not make the sample PDF.');
    } finally { setBusy(null); }
  };

  return (
    <FormScreen submitLabel="Save" onSubmit={save} busy={busy === 'save'} disabled={!dirty || busy !== null} error={error}
      refreshControl={refreshControl} secondary={dirty ? { label: 'Discard', onPress: () => { setDraft(null); setError(null); } } : undefined}>
      <Card style={styles.card}>
        <Text style={styles.section}>How parents can pay</Text>
        <Text style={styles.hint}>The ways to pay printed on each fee voucher.</Text>
        {settings.kuickpay_enabled ? (
          <>
            <Toggle label="Kuickpay number" hint="Fees paid this way are marked paid automatically." value={form.print_kuickpay}
              onChange={(on) => set({ print_kuickpay: on })} />
            {!form.print_kuickpay ? <Text style={styles.warn}>Vouchers will not show the Kuickpay number. Parents can still see it in the app.</Text> : null}
          </>
        ) : <Text style={styles.hint}>Kuickpay is not active for this school, so no Kuickpay number prints.</Text>}
        <VoucherAccounts accounts={settings.bank_accounts ?? []} form={form} onChange={set} onSaved={keep}
          onAdded={(account) => {
            // Shown at once; the refetch fills in the rest.
            keep({ bank_accounts: [...(settings.bank_accounts ?? []), { ...account, qr: null }] });
            qc.invalidateQueries({ queryKey: scopedKey('voucherSettings', activeSchool?.id ?? 0, []) });
          }} />
        <Toggle label={'"You can also pay at the office"'} hint="Added beside the due date when another way to pay is printed."
          value={form.print_office_line} onChange={(on) => set({ print_office_line: on })} />
      </Card>

      <Card style={styles.card}>
        <Text style={styles.section}>What prints</Text>
        {SHOW_OPTIONS.map(({ key, label, hint }) => (
          <Toggle key={key} label={label} value={form.voucher_show[key]}
            hint={key === 'contact' && !settings.contact_line ? 'No phone or address is saved for this school yet. Ask Education AI support to add them.' : hint}
            onChange={(on) => set({ voucher_show: { ...form.voucher_show, [key]: on } })} />
        ))}
        <Select label="Signature or stamp" value={stampChoice(form)} options={STAMP_OPTIONS} onChange={(v) => set(stampPatch(form, v))} />
        {stampChoice(form) === 'digital' ? (
          <View>
            <Input label="School name on the stamp" value={form.stamp_name} maxLength={STAMP_NAME_MAX}
              placeholder={settings.stamp_name_default} onChangeText={(v) => set({ stamp_name: v })} />
            <Text style={styles.hint}>{`Use a short name. Left empty, it prints ${settings.stamp_name_default}. The stamp says "Digitally issued", not paid.`}</Text>
          </View>
        ) : null}
        <View>
          <Input label="Note (optional)" value={form.voucher_note} maxLength={NOTE_MAX} multiline
            placeholder="e.g. A late fee of Rs 200 applies after the due date."
            onChangeText={(v) => set({ voucher_note: v.replace(/\n/g, ' ') })} />
          <Text style={styles.hint}>{`${form.voucher_note.length}/${NOTE_MAX} characters`}</Text>
        </View>
      </Card>

      <Card style={styles.card}>
        <Text style={styles.section}>When printing</Text>
        <Text style={styles.hint}>What the Fee vouchers sheet starts with. The last two can be changed for one print.</Text>
        <View>
          <Select label="Due day of the month" value={form.due_day} onChange={(v) => set({ due_day: Number(v) })}
            options={Array.from({ length: 28 }, (_, i) => ({ value: i + 1, label: String(i + 1) }))} />
          {settings.kuickpay_enabled ? <Text style={styles.hint}>Also the due day of Kuickpay bills.</Text> : null}
        </View>
        <Select label="Copies" value={form.default_copies} onChange={(v) => set({ default_copies: v })}
          options={[{ value: 'both' as const, label: `School and student copies (${studentsPerPage(strips, false)} per page)` }, { value: 'student' as const, label: `Student copies only (${studentsPerPage(strips, true)} per page)` }]} />
        <Toggle label="Only students who still owe money" value={form.default_only_unpaid} onChange={(on) => set({ default_only_unpaid: on })} />
      </Card>

      <Card style={styles.card}>
        <Text style={styles.section}>Sample voucher</Text>
        <Text style={styles.hint}>Made-up student and amounts. It changes as you edit.</Text>
        <VoucherCard v={sample.v} data={sample.data} />
        <Button title="Share sample PDF" variant="outline" size="sm" onPress={shareSample} loading={busy === 'sample'} disabled={busy !== null} />
      </Card>

      {settings.last_change ? (
        <Text style={styles.hint}>
          Last changed{settings.last_change.by ? ` by ${settings.last_change.by}` : ''} on {new Date(settings.last_change.at).toLocaleString()}.
        </Text>
      ) : null}
    </FormScreen>
  );
}

const styles = StyleSheet.create({
  wait: { flex: 1, backgroundColor: Colors.background, padding: Spacing.lg },
  card: { gap: Spacing.md, marginBottom: Spacing.md },
  section: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text },
  hint: { fontSize: FontSize.sm, color: Colors.textSecondary },
  value: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  toggle: { flexDirection: 'row', alignItems: 'center', gap: Spacing.md, minHeight: 44 },
  flex: { flex: 1 },
  warn: { fontSize: FontSize.sm, color: Colors.warning, backgroundColor: Colors.warningLight, padding: Spacing.sm, borderRadius: BorderRadius.sm },
});
