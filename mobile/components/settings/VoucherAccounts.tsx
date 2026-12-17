import React, { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { financeApi } from '../../services/api';
import {
  accountLabel, MAX_ACCOUNTS, newAccountPayload, WALLETS, type NewAccount, type VoucherBank, type VoucherSettings, type VoucherSettingsForm,
} from '../../services/feeVouchers';
import { inventoryErrorMessage } from '../../services/inventory';
import QrCode from '../finance/QrCode';
import FormSheet from '../inventory/FormSheet';
import Button from '../ui/Button';
import Input from '../ui/Input';
import Select from '../ui/Select';
import { useToast } from '../ui/Toast';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

// Bank transfer on vouchers, as on the web: up to two accounts, their QR codes and the number parents
// send the transfer screenshot to. A QR code is saved at once (the server has to read the picture
// first); the rest waits for Save.
export default function VoucherAccounts({ accounts, form, onChange, onSaved, onAdded }: {
  accounts: VoucherBank[];
  form: VoucherSettingsForm;
  onChange: (patch: Partial<VoucherSettingsForm>) => void;
  onSaved: (settings: VoucherSettings) => void;
  onAdded: (account: VoucherBank) => void;
}) {
  const [adding, setAdding] = useState(false);
  const ids = form.voucher_bank_account_ids;
  const chosen = ids.map((id) => accounts.find((a) => a.id === id)).filter((a): a is VoucherBank => !!a);
  const others = accounts.filter((a) => !ids.includes(a.id));
  const noNumber = ids.length > 0 && !form.transfer_proof_number.trim();

  return (
    <View style={styles.block}>
      <Text style={styles.title}>Bank transfer</Text>
      <Text style={styles.hint}>
        Up to {MAX_ACCOUNTS} bank, Easypaisa or JazzCash accounts. Transfers are not marked paid automatically: staff record each one.
      </Text>
      {chosen.map((a) => (
        <ChosenAccount key={a.id} account={a} onSaved={onSaved}
          onRemove={() => onChange({ voucher_bank_account_ids: ids.filter((i) => i !== a.id) })} />
      ))}
      {ids.length < MAX_ACCOUNTS ? (
        <>
          {others.length ? (
            <Select hiddenLabel="Choose an account to print" placeholder="Choose an account to print" value={null}
              options={others.map((a) => ({ value: a.id, label: accountLabel(a) }))}
              onChange={(id) => onChange({ voucher_bank_account_ids: [...ids, Number(id)] })} />
          ) : null}
          <Button title="New account" size="sm" variant="outline" onPress={() => setAdding(true)} />
        </>
      ) : null}
      {chosen.some((a) => a.qr) ? (
        <Text style={styles.hint}>Before you print: scan the QR code on the sample with a banking app and check the name it shows.</Text>
      ) : null}
      {ids.length > 1 ? <Text style={styles.hint}>Two accounts need more room, so 2 students print on each page instead of 3.</Text> : null}
      {ids.length > 0 || form.transfer_proof_number ? (
        <View>
          <Input label="Number for transfer screenshots" value={form.transfer_proof_number} keyboardType="phone-pad" maxLength={20}
            placeholder="e.g. 0300 1234567" onChangeText={(v) => onChange({ transfer_proof_number: v })} />
          <Text style={noNumber ? styles.warn : styles.hint}>
            {noNumber ? 'Add a WhatsApp number, so parents know where to send the screenshot.'
              : 'Use a WhatsApp number. The voucher asks parents to send the screenshot and the voucher here.'}
          </Text>
        </View>
      ) : null}
      {adding ? (
        <NewAccountSheet onClose={() => setAdding(false)} onAdded={(account) => {
          setAdding(false);
          onAdded(account);
          onChange({ voucher_bank_account_ids: [...ids, account.id] });
        }} />
      ) : null}
    </View>
  );
}

function ChosenAccount({ account, onRemove, onSaved }: { account: VoucherBank; onRemove: () => void; onSaved: (settings: VoucherSettings) => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<'upload' | 'remove' | null>(null);

  const upload = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return toast.error('Allow photo access in your phone settings.');
    const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.9 });
    if (result.canceled || !result.assets?.[0]) return;
    const a = result.assets[0];
    setBusy('upload');
    try {
      const data = new FormData();
      data.append('account', String(account.id));
      data.append('image', { uri: a.uri, name: a.fileName ?? 'qr.jpg', type: a.mimeType ?? 'image/jpeg' } as unknown as Blob);
      onSaved((await financeApi.uploadVoucherQr(data)).data as VoucherSettings);
      toast.success('QR code saved.');
    } catch (e) {
      toast.error(inventoryErrorMessage(e, 'Could not save the QR code.'));
    } finally { setBusy(null); }
  };

  const remove = async () => {
    setBusy('remove');
    try {
      onSaved((await financeApi.removeVoucherQr(account.id)).data as VoucherSettings);
      toast.success('QR code removed.');
    } catch (e) {
      toast.error(inventoryErrorMessage(e, 'Could not remove the QR code.'));
    } finally { setBusy(null); }
  };

  return (
    <View style={styles.account}>
      <View style={styles.row}>
        <View style={styles.flex}>
          <Text style={styles.title}>{accountLabel(account)}</Text>
          {account.account_title ? <Text style={styles.hint}>{account.account_title}</Text> : null}
        </View>
        {account.qr ? <QrCode rows={account.qr} size={72} label={`QR code for ${account.name}`} /> : null}
      </View>
      {account.qr_outdated ? (
        <Text style={styles.warn}>The account number changed after the QR code was added, so the code no longer prints. Upload the new one.</Text>
      ) : null}
      {account.receives_kuickpay ? (
        <Text style={styles.warn}>Kuickpay money also goes to this account, so transfers and Kuickpay payments will be mixed in one bank statement.</Text>
      ) : null}
      <View style={styles.actions}>
        <Button title={account.qr ? 'Replace QR' : 'Add QR code'} size="sm" variant="outline" onPress={upload} loading={busy === 'upload'} disabled={busy !== null} />
        {account.qr || account.qr_outdated
          ? <Button title="Remove QR" size="sm" variant="outline" onPress={remove} loading={busy === 'remove'} disabled={busy !== null} /> : null}
        <Button title="Do not print" size="sm" variant="outline" onPress={onRemove} disabled={busy !== null} />
      </View>
    </View>
  );
}

const EMPTY: NewAccount = { type: 'Bank', bank_name: '', account_title: '', account_number: '', iban: '' };
const TYPES = ['Bank', ...WALLETS].map((t) => ({ value: t, label: t }));

function NewAccountSheet({ onClose, onAdded }: { onClose: () => void; onAdded: (account: VoucherBank) => void }) {
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<NewAccount>) => { setError(null); setForm((f) => ({ ...f, ...patch })); };
  const isBank = form.type === 'Bank';

  const add = async () => {
    const payload = newAccountPayload(form);
    if (!payload) {
      return setError(isBank ? 'Fill in the bank name, the account title, and the account number or IBAN.' : 'Fill in the account title and the wallet number.');
    }
    setBusy(true);
    try {
      onAdded((await financeApi.createAccount(payload)).data as VoucherBank);
    } catch (e) {
      setError(inventoryErrorMessage(e, 'Could not add the account.'));
      setBusy(false);
    }
  };

  return (
    <FormSheet visible title="New account" onClose={onClose} onSubmit={add} submitLabel="Add account" busy={busy} error={error}>
      <Select label="Type" value={form.type} options={TYPES} onChange={(type) => set({ type })} />
      {isBank ? <Input label="Bank name" value={form.bank_name} maxLength={100} placeholder="e.g. HBL" onChangeText={(v) => set({ bank_name: v })} /> : null}
      <Input label="Account title" value={form.account_title} maxLength={100} placeholder="Name the account is held in" onChangeText={(v) => set({ account_title: v })} />
      <Input label={isBank ? 'Account number' : 'Wallet number'} value={form.account_number} maxLength={34}
        keyboardType={isBank ? 'default' : 'phone-pad'} onChangeText={(v) => set({ account_number: v })} />
      {isBank ? (
        <Input label="IBAN (optional)" value={form.iban} maxLength={34} autoCapitalize="characters" placeholder="e.g. PK36 HABB 0000 0123 4567 8901"
          onChangeText={(v) => set({ iban: v })} />
      ) : null}
      <Text style={styles.hint}>It is also added to Finance › Accounts. Check the number: parents will send money to it.</Text>
    </FormSheet>
  );
}

const styles = StyleSheet.create({
  block: { gap: Spacing.sm, borderTopWidth: 1, borderBottomWidth: 1, borderColor: Colors.border, paddingVertical: Spacing.md },
  title: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  hint: { fontSize: FontSize.sm, color: Colors.textSecondary },
  warn: { fontSize: FontSize.sm, color: Colors.warning },
  account: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, padding: Spacing.sm, gap: Spacing.sm },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.sm },
  flex: { flex: 1 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
});
