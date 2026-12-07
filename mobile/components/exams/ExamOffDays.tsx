import React from 'react';
import { View, Text, Switch, StyleSheet } from 'react-native';
import { examinationsApi } from '../../services/api';
import { offDayList, type OffDayPreview } from '../../services/examWizard';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import { Colors, FontSize, Spacing } from '../../constants/colors';

type Patch = { auto_off_days?: boolean; off_after_last_paper?: boolean };

// The two off-day settings of an exam. Shared by the wizard and the date sheet.
export function OffDaySwitches({ auto, after, onChange, disabled }: { auto: boolean; after: boolean; onChange: (p: Patch) => void; disabled?: boolean }) {
  return (
    <View style={styles.gap}>
      <View style={styles.row}>
        <View style={styles.text}>
          <Text style={styles.label}>Mark classes off between their papers</Text>
          <Text style={styles.sub}>Attendance is not taken for those classes only. Staff are not affected.</Text>
        </View>
        <Switch value={auto} disabled={disabled} onValueChange={(v) => onChange({ auto_off_days: v })} accessibilityLabel="Mark classes off between their papers" />
      </View>
      {auto ? (
        <View style={styles.row}>
          <Text style={[styles.label, styles.text]}>Also off after the last paper, until the exam ends</Text>
          <Switch value={after} disabled={disabled} onValueChange={(v) => onChange({ off_after_last_paper: v })} accessibilityLabel="Also off after the last paper" />
        </View>
      ) : null}
    </View>
  );
}

// Wizard review step: the switches plus the off days this date sheet will make. `auto` is null until
// the person chooses; the exam type decides until then (monthly tests run beside normal lessons).
export default function ExamOffDays({ request, auto, after, onChange }: { request: object; auto: boolean | null; after: boolean; onChange: (p: Patch) => void }) {
  const q = useScopedQuery('examOffDayPreview', [JSON.stringify(request)], async () =>
    (await examinationsApi.previewExamOffDays(request)).data as OffDayPreview, { staleTime: 0 });
  const isAuto = auto ?? q.data?.suggested ?? false;
  const days = offDayList(q.data, after);
  return (
    <View style={styles.gap}>
      <Text style={styles.title}>Off days</Text>
      <OffDaySwitches auto={isAuto} after={after} onChange={onChange} disabled={q.isLoading} />
      {isAuto && q.isError ? <Text style={styles.sub}>The off days could not be previewed. They will still be added.</Text> : null}
      {isAuto && q.data && days.length === 0 ? <Text style={styles.sub}>No class has a free day between its papers.</Text> : null}
      {isAuto ? days.map((d) => <Text key={d.date} style={styles.sub}>{`${d.date}: ${d.sections.join(', ')} off`}</Text>) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  gap: { gap: Spacing.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, minHeight: 44 },
  text: { flex: 1 },
  title: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text },
  label: { fontSize: FontSize.sm, color: Colors.text },
  sub: { fontSize: FontSize.sm, color: Colors.textSecondary },
});
