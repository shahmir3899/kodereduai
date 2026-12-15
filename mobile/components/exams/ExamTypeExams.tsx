import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { useExamTypeExams } from '../../hooks/useExamSetup';
import { examDetail, examsByYear } from '../../services/examSetup';
import StatusPill from '../ui/StatusPill';
import { SectionError, SectionLoading } from '../ui/SectionState';
import { Colors, FontSize, Spacing } from '../../constants/colors';

// The exams that use one exam type, year by year. Shown inside the Edit sheet for an admin and in a sheet of its own
// for a manager.
export default function ExamTypeExams({ typeId }: { typeId: number }) {
  const q = useExamTypeExams(typeId, true);
  return (
    <View style={styles.list}>
      {q.isLoading ? <SectionLoading /> : null}
      {q.isError ? <SectionError message="The exams could not be loaded." onRetry={() => q.refetch()} /> : null}
      {examsByYear(q.data ?? []).map((g) => (
        <View key={g.year}>
          <Text style={styles.year}>{g.year}</Text>
          {g.rows.map((e, i) => (
            <View key={i} style={styles.row}>
              <View style={styles.who}>
                <Text style={styles.name}>{e.name}</Text>
                <Text style={styles.sub}>{examDetail(e)}</Text>
              </View>
              {e.removed ? <StatusPill label="Removed" /> : null}
            </View>
          ))}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  list: { gap: Spacing.md },
  year: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text, marginBottom: Spacing.xs },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: Colors.border, paddingVertical: Spacing.sm },
  who: { flex: 1 },
  name: { fontSize: FontSize.sm, color: Colors.text },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
});
