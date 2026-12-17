import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Image } from 'expo-image';
import { SHOW_DEFAULTS, type VoucherPrintData, type VoucherRow } from '../../services/feeVouchers';
import { formatMoney } from '../../services/feeCollect';
import DigitalStamp from './DigitalStamp';
import QrCode from './QrCode';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

// One student's voucher as the PDF prints it: the print sheet's preview and the sample on the voucher
// settings screen. The PDF itself is drawn by the server; the web has the same card (VoucherCard.jsx).
export default function VoucherCard({ v, data }: { v: VoucherRow; data: VoucherPrintData }) {
  const show = { ...SHOW_DEFAULTS, ...data.show };
  const kuickpayOn = !!(v.kuickpay_on ?? data.kuickpay?.enabled);
  const accounts = data.accounts ?? [];
  const hasBox = accounts.length > 0 || !!v.kuickpay_number || kuickpayOn;
  return (
    <View style={styles.card} accessibilityLabel={`Voucher for ${v.student_name}`}>
      <View style={styles.head}>
        {show.logo && data.logo ? <Image source={{ uri: data.logo }} style={styles.logo} contentFit="contain" accessibilityLabel="School logo" /> : null}
        <View style={styles.flex}>
          <Text style={styles.school}>{data.school_name}</Text>
          {show.contact && data.contact ? <Text style={styles.small}>{data.contact}</Text> : null}
        </View>
      </View>
      <Text style={styles.who}>{v.student_name}  ·  {v.class_label}</Text>
      {show.parent_name && v.parent_name ? <Text style={styles.small}>Father/Guardian: {v.parent_name}</Text> : null}
      <Text style={styles.small}>Voucher {v.voucher_number}  ·  Due {v.due_date}</Text>
      <View>
        {data.stamp ? <View style={styles.stamp}><DigitalStamp stamp={data.stamp} size={84} /></View> : null}
        {v.lines.map((l) => <Row key={l.label} label={l.label} value={formatMoney(Number(l.amount))} />)}
        {Number(v.discount) > 0 ? <Row label="Less: discount" value={`-${formatMoney(Number(v.discount))}`} /> : null}
        <Row label="Previous unpaid" value={formatMoney(Number(v.previous_unpaid))} />
        {Number(v.paid) > 0 ? <Row label="Less: already paid" value={`-${formatMoney(Number(v.paid))}`} /> : null}
        <Row label="Total payable" value={formatMoney(Number(v.total_payable))} bold />
      </View>
      {v.kuickpay_number || kuickpayOn ? (
        <View style={styles.box}>
          <View style={styles.flex}>
            <Text style={styles.boxTitle}>Pay via Kuickpay</Text>
            {v.kuickpay_number
              ? <Text style={[styles.rowText, styles.bold]}>{v.kuickpay_number}</Text>
              : <Text style={styles.small}>Kuickpay number not available yet. Ask the school office.</Text>}
          </View>
        </View>
      ) : null}
      {accounts.map((a) => (
        <View key={a.id} style={styles.box}>
          <View style={styles.flex}>
            <Text style={styles.boxTitle}>{a.title}</Text>
            {a.lines.map((line) => <Text key={line} style={styles.small}>{line}</Text>)}
          </View>
          {a.qr ? <QrCode rows={a.qr} size={64} /> : null}
        </View>
      ))}
      {data.transfer_line ? <Text style={[styles.small, styles.strong]}>{data.transfer_line}</Text> : null}
      {!hasBox ? <Text style={styles.small}>Pay at the school accounts office.</Text> : null}
      {data.note ? <Text style={[styles.small, styles.note]}>{data.note}</Text> : null}
      <Text style={styles.small}>Please pay by {v.due_date}.{data.office_line && hasBox ? ' You can also pay at the office.' : ''}</Text>
      {data.stamp ? <Text style={[styles.small, styles.right]}>No signature or stamp needed</Text>
        : show.signature ? <Text style={styles.signature}>Signature / Stamp</Text> : null}
    </View>
  );
}

function Row({ label, value, bold }: { label: string; value: string; bold?: boolean }) {
  return (
    <View style={styles.row}>
      <Text style={[styles.rowText, styles.flex, bold && styles.bold]}>{label}</Text>
      <Text style={[styles.rowText, bold && styles.bold]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, padding: Spacing.sm, marginBottom: Spacing.sm, backgroundColor: Colors.surface },
  head: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  flex: { flex: 1 },
  logo: { width: 32, height: 32 },
  school: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.text },
  who: { fontSize: FontSize.sm, color: Colors.text, marginTop: 2 },
  small: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
  note: { fontStyle: 'italic' },
  right: { textAlign: 'right' },
  // Behind the rows, between the labels and the amounts, as on paper.
  stamp: { position: 'absolute', top: 0, bottom: 0, left: '16%', right: 0, alignItems: 'center', justifyContent: 'center' },
  strong: { fontWeight: '600', color: Colors.text },
  box: { flexDirection: 'row', gap: Spacing.sm, borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.sm, padding: Spacing.sm, marginTop: Spacing.xs },
  boxTitle: { fontSize: FontSize.xs, fontWeight: '700', color: Colors.text },
  signature: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: Spacing.sm, paddingLeft: Spacing.lg, alignSelf: 'flex-end', borderTopWidth: 1, borderTopColor: Colors.textSecondary },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: Spacing.sm, marginTop: 2 },
  rowText: { fontSize: FontSize.sm, color: Colors.text },
  bold: { fontWeight: '700' },
});
