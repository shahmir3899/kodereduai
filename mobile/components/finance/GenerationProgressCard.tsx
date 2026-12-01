import React from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import {
  doneChips, errorText, pct, stepCount, stepStatuses, type Chip, type GenProgress, type StepStatus,
} from '../../services/feeGenerationBatches';
import Button from '../ui/Button';
import Card from '../ui/Card';
import { BorderRadius, Colors, FontSize, Spacing } from '../../constants/colors';

// Live progress of a batched fee generation run (step 1 fee records, step 2 Kuickpay numbers),
// then what it did and what to do next. Same panel as the web's GenerationProgress.
export default function GenerationProgressCard({ progress, onRetry, onPrintVouchers, printLabel, onOpenCollection, onDone }: {
  progress: GenProgress;
  onRetry: () => void;
  onPrintVouchers?: () => void;
  printLabel?: string;
  onOpenCollection?: () => void;
  onDone: () => void;
}) {
  if (progress.phase === 'idle') return null;
  const s = stepStatuses(progress);
  const running = progress.phase === 'fees' || progress.phase === 'bills';

  return (
    <Card>
      <View style={styles.gap} accessibilityLiveRegion="polite">
        {s.showFees ? (
          <StepRow number={1} title="Creating fee records" status={s.fees} done={progress.fees.done} total={progress.fees.total} />
        ) : null}
        {s.showBills ? (
          <StepRow number={2} title="Issuing Kuickpay numbers" status={s.bills} done={progress.bills.done} total={progress.bills.total}
            note={s.bills === 'active' ? "Each student gets this month's number for the voucher." : undefined} />
        ) : null}

        {running ? (
          <View style={styles.row}>
            <ActivityIndicator size="small" color={Colors.primary} />
            <Text style={styles.hint}>Keep the app open until it finishes.</Text>
          </View>
        ) : null}

        {progress.phase === 'error' ? <ErrorBox progress={progress} onRetry={onRetry} /> : null}
        {progress.phase === 'done' ? (
          <DonePanel progress={progress} onPrintVouchers={onPrintVouchers} printLabel={printLabel} onOpenCollection={onOpenCollection} onDone={onDone} />
        ) : null}
      </View>
    </Card>
  );
}

function StepRow({ number, title, status, done, total, note }: { number: number; title: string; status: StepStatus; done: number; total: number; note?: string }) {
  const value = status === 'done' ? 100 : pct(done, total);
  const count = stepCount(done, total, status);
  const tone = status === 'error' ? Colors.error : status === 'done' ? Colors.success : Colors.primary;
  return (
    <View style={[styles.step, status === 'active' && styles.stepActive]}>
      <View style={styles.row}>
        <View style={[styles.badge, { backgroundColor: status === 'pending' ? Colors.border : tone }]}>
          <Text style={styles.badgeText}>{status === 'done' ? '✓' : status === 'error' ? '!' : number}</Text>
        </View>
        <View style={styles.flex}>
          <Text style={[styles.stepTitle, status === 'pending' && styles.muted]}>{title}</Text>
          {count ? <Text style={styles.hint}>{count}</Text> : null}
          {note ? <Text style={styles.hint}>{note}</Text> : null}
        </View>
      </View>
      {status !== 'pending' && total > 0 ? (
        <View style={styles.track} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: value }}>
          <View style={[styles.fill, { width: `${Math.max(value, status === 'active' ? 4 : 0)}%`, backgroundColor: tone }]} />
        </View>
      ) : null}
    </View>
  );
}

function ErrorBox({ progress, onRetry }: { progress: GenProgress; onRetry: () => void }) {
  const t = errorText(progress);
  return (
    <View style={styles.errorBox} accessibilityRole="alert">
      <Text style={styles.errorTitle}>{t.title}</Text>
      <Text style={styles.errorText}>{t.detail}</Text>
      <Button title="Retry from here" size="sm" variant="danger" onPress={onRetry} style={styles.topGap} />
    </View>
  );
}

const CHIP_TONES: Record<Chip['tone'], { bg: string; fg: string }> = {
  green: { bg: Colors.surface, fg: Colors.successText },
  blue: { bg: Colors.infoLight, fg: Colors.infoText },
  amber: { bg: Colors.warningLight, fg: Colors.warningText },
  red: { bg: Colors.errorLight, fg: Colors.errorText },
  gray: { bg: Colors.surfaceSecondary, fg: Colors.neutralText },
};

function DonePanel({ progress, onPrintVouchers, printLabel, onOpenCollection, onDone }: {
  progress: GenProgress; onPrintVouchers?: () => void; printLabel?: string; onOpenCollection?: () => void; onDone: () => void;
}) {
  const chips = doneChips(progress);
  return (
    <View style={styles.donePanel}>
      <Text style={styles.doneTitle}>All done</Text>
      <ChipRow chips={chips.records} />
      <ChipRow chips={chips.bills} />
      {chips.records.length === 0 && chips.bills.length === 0 ? <Text style={styles.hint}>Nothing needed changing.</Text> : null}
      <View style={styles.buttons}>
        {onPrintVouchers ? <Button title={`Print vouchers for ${printLabel}`} variant="outline" onPress={onPrintVouchers} /> : null}
        {onOpenCollection ? <Button title="Open Fee Collection" variant="outline" onPress={onOpenCollection} /> : null}
        <Button title="Done" onPress={onDone} />
      </View>
    </View>
  );
}

function ChipRow({ chips }: { chips: Chip[] }) {
  if (chips.length === 0) return null;
  return (
    <View style={styles.chips}>
      {chips.map((c) => (
        <View key={c.label} style={[styles.chip, { backgroundColor: CHIP_TONES[c.tone].bg }]}>
          <Text style={[styles.chipText, { color: CHIP_TONES[c.tone].fg }]}><Text style={styles.bold}>{c.value}</Text> {c.label}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  gap: { gap: Spacing.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  flex: { flex: 1 },
  hint: { fontSize: FontSize.xs, color: Colors.textSecondary },
  muted: { color: Colors.textSecondary },
  step: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, padding: Spacing.sm },
  stepActive: { borderColor: Colors.primary },
  stepTitle: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  badge: { width: 26, height: 26, borderRadius: 13, alignItems: 'center', justifyContent: 'center' },
  badgeText: { color: '#fff', fontWeight: '700', fontSize: FontSize.xs },
  track: { height: 8, borderRadius: 4, backgroundColor: Colors.border, overflow: 'hidden', marginTop: Spacing.sm },
  fill: { height: '100%', borderRadius: 4 },
  errorBox: { backgroundColor: Colors.errorLight, borderRadius: BorderRadius.md, padding: Spacing.sm },
  errorTitle: { color: Colors.errorText, fontWeight: '700', fontSize: FontSize.sm },
  errorText: { color: Colors.errorText, fontSize: FontSize.xs, marginTop: 2 },
  topGap: { marginTop: Spacing.sm, alignSelf: 'flex-start' },
  donePanel: { backgroundColor: Colors.successLight, borderRadius: BorderRadius.md, padding: Spacing.sm, gap: Spacing.sm },
  doneTitle: { color: Colors.successText, fontWeight: '700', fontSize: FontSize.md },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  chip: { borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 },
  chipText: { fontSize: FontSize.xs },
  bold: { fontWeight: '700' },
  buttons: { gap: Spacing.sm },
});
