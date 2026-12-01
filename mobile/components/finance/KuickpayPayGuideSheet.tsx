import React, { useMemo, useState } from 'react';
import { Linking, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import BottomSheet from '../ui/BottomSheet';
import SegmentedTabs from '../ui/SegmentedTabs';
import CopyableNumber from '../ui/CopyableNumber';
import {
  CHANNEL_LABELS, GUIDE, METHODS, channelsFor, checkedLabel, displayName, partnersFor, stepText,
  type PayChannel, type PayMethod,
} from '../../services/kuickpayPayGuide';
import { BorderRadius, Colors, FontSize, Spacing } from '../../constants/colors';

const TIPS = [
  "Can't find Kuickpay? Look under 'Others', 'Education' or 'Utility', or search for 'Kuickpay'.",
  'You get an SMS when the payment goes through. The school sees it in its records by itself.',
  "Each month's bill has a new number. Last month's number stops working.",
];

// Bank-by-bank steps for paying this bill: way to pay -> bank -> steps, the same as the web guide.
export default function KuickpayPayGuideSheet({ visible, onClose, consumerNumber, amount }: {
  visible: boolean;
  onClose: () => void;
  consumerNumber: string;
  amount: string;
}) {
  const [method, setMethod] = useState<PayMethod>('bank');
  const [partnerId, setPartnerId] = useState<string | null>(null);
  const [channel, setChannel] = useState<PayChannel | null>(null);
  const [query, setQuery] = useState('');

  const partners = useMemo(() => partnersFor(method, query), [method, query]);
  const partner = partnerId ? GUIDE.partners.find((p) => p.id === partnerId) ?? null : null;
  const available = partner ? channelsFor(partner, method) : [];
  const active = channel && available.includes(channel) ? channel : available[0];
  const flow = partner && active ? partner.channels[active] : null;

  const chooseMethod = (id: PayMethod) => {
    setMethod(id);
    setQuery('');
    setChannel(null);
    // Keep the bank if it also works the new way (HBL app -> HBL ATM); otherwise ask again.
    if (!(partner && channelsFor(partner, id).length)) setPartnerId(null);
  };

  return (
    <BottomSheet visible={visible} onClose={onClose} title="How to pay">
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        <SegmentedTabs tabs={METHODS.map((m) => ({ value: m.id, label: m.label }))} value={method} onChange={chooseMethod} scrollable />

        {!flow ? (
          <>
            <TextInput
              value={query}
              onChangeText={setQuery}
              placeholder="Search"
              placeholderTextColor={Colors.textTertiary}
              accessibilityLabel="Search"
              style={styles.search}
            />
            {partners.length === 0 ? (
              <Text style={styles.muted}>Nothing matches. Look for Kuickpay under Bill Payment in your bank app.</Text>
            ) : (
              <View style={styles.grid}>
                {partners.map((p) => (
                  <TouchableOpacity
                    key={p.id}
                    style={styles.chip}
                    onPress={() => { setPartnerId(p.id); setChannel(null); }}
                    accessibilityRole="button"
                  >
                    <Text style={styles.chipText} numberOfLines={2}>{displayName(p, method)}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            )}
          </>
        ) : (
          <>
            <View style={styles.head}>
              <Text style={styles.partner}>{displayName(partner!, method)}</Text>
              <TouchableOpacity onPress={() => setPartnerId(null)} accessibilityRole="button" style={styles.change}>
                <Text style={styles.changeText}>Change</Text>
              </TouchableOpacity>
            </View>
            {available.length > 1 ? (
              <SegmentedTabs tabs={available.map((c) => ({ value: c, label: CHANNEL_LABELS[c] }))} value={active!} onChange={setChannel} />
            ) : null}
            {flow.setupFirst ? (
              <Text style={styles.setup}>
                One-time setup: the first time, you add the bill to your app, then pay it. Next month you only pick the saved bill and enter the new number.
              </Text>
            ) : null}
            {flow.steps.map((s, i) => (
              <View key={i} style={[styles.step, s.number && styles.stepNumber]}>
                <Text style={styles.stepIndex}>{i + 1}</Text>
                <View style={styles.stepBody}>
                  <Text style={styles.stepText}>{stepText(s, consumerNumber)}</Text>
                  {s.number ? (
                    <>
                      <CopyableNumber value={consumerNumber} textStyle={styles.number} />
                      <Text style={styles.muted}>Amount to pay: <Text style={styles.bold}>{amount}</Text></Text>
                    </>
                  ) : null}
                </View>
              </View>
            ))}
          </>
        )}

        <View style={styles.tips}>
          <Text style={styles.tipsTitle}>Good to know</Text>
          {TIPS.map((tip) => <Text key={tip} style={styles.tip}>{'•'} {tip}</Text>)}
        </View>
        <Text style={styles.checked}>
          Steps checked on {checkedLabel()}. Bank apps change; if a screen looks different, see{' '}
          <Text style={styles.link} onPress={() => Linking.openURL(GUIDE.source)}>Kuickpay's own guide</Text>.
        </Text>
      </ScrollView>
    </BottomSheet>
  );
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: Spacing.lg, paddingBottom: Spacing.xl, gap: Spacing.md },
  search: {
    borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm, fontSize: FontSize.sm, color: Colors.text,
  },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.sm },
  chip: {
    width: '48%', minHeight: 44, justifyContent: 'center', borderWidth: 1, borderColor: Colors.border,
    borderRadius: BorderRadius.md, paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm, backgroundColor: Colors.surface,
  },
  chipText: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  partner: { fontSize: FontSize.lg, fontWeight: '700', color: Colors.text },
  change: { minHeight: 36, justifyContent: 'center', paddingHorizontal: Spacing.md, borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md },
  changeText: { fontSize: FontSize.xs, fontWeight: '600', color: Colors.text },
  setup: { backgroundColor: Colors.warningLight, color: Colors.text, fontSize: FontSize.xs, padding: Spacing.sm, borderRadius: BorderRadius.md },
  step: { flexDirection: 'row', gap: Spacing.sm },
  stepNumber: { borderWidth: 2, borderColor: Colors.secondaryLight, backgroundColor: Colors.surfaceSecondary, borderRadius: BorderRadius.lg, padding: Spacing.sm },
  stepIndex: {
    width: 26, height: 26, borderRadius: 13, textAlign: 'center', lineHeight: 26, overflow: 'hidden',
    backgroundColor: Colors.surfaceSecondary, color: Colors.secondary, fontSize: FontSize.xs, fontWeight: '700',
  },
  stepBody: { flex: 1, gap: Spacing.xs },
  stepText: { fontSize: FontSize.sm, color: Colors.text, lineHeight: 20 },
  number: { fontSize: FontSize.lg, fontWeight: '700' },
  muted: { fontSize: FontSize.xs, color: Colors.textSecondary },
  bold: { fontWeight: '700', color: Colors.text },
  tips: { backgroundColor: Colors.surfaceSecondary, borderRadius: BorderRadius.lg, padding: Spacing.md, gap: Spacing.xs },
  tipsTitle: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.text },
  tip: { fontSize: FontSize.xs, color: Colors.textSecondary, lineHeight: 18 },
  checked: { fontSize: FontSize.xxs, color: Colors.textSecondary },
  link: { color: Colors.primary, textDecorationLine: 'underline' },
});
