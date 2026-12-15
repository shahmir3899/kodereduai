import React, { useState } from 'react';
import { View, Text, TouchableOpacity, StyleSheet } from 'react-native';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import { examinationsApi } from '../../services/api';
import { marksStatus, missingText, type MarksStatusExam, type MissingSubject } from '../../services/marksStatus';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

// Under a class exam: whether its results can be announced, and if not, which subjects and students are left.
// `canList` is off for the manager's view: the server shows student names only to those who may see marks.
export default function MarksStatusLine({ exam, canList = true }: { exam: MarksStatusExam & { id: number }; canList?: boolean }) {
  const [open, setOpen] = useState(false);
  const status = marksStatus(exam);
  const listable = status.canList && canList;
  // The count is part of the key: once marks are saved and the exam list reloads, this list is asked for again.
  const q = useScopedQuery('marksMissing', [exam.id, exam.marks_entered_count ?? 0], async () =>
    ((await examinationsApi.getMarksMissing(exam.id)).data as { subjects: MissingSubject[] }).subjects,
  { enabled: open && listable, staleTime: 0 });
  if (status.tone === 'done') return null;
  return (
    <View>
      <Text style={[styles.text, { color: status.tone === 'ready' ? Colors.success : Colors.warningText }]}>{status.text}</Text>
      {listable ? (
        <TouchableOpacity accessibilityRole="button" accessibilityState={{ expanded: open }} style={styles.toggle} onPress={() => setOpen((o) => !o)}>
          <Text style={styles.link}>{open ? 'Hide' : "See what's missing"}</Text>
        </TouchableOpacity>
      ) : null}
      {open && listable ? (
        <View style={styles.box}>
          {q.isLoading ? <Text style={styles.text}>Loading…</Text>
            : q.isError ? (
              <TouchableOpacity accessibilityRole="button" style={styles.toggle} onPress={() => q.refetch()}>
                <Text style={styles.text}>Could not load this. <Text style={styles.link}>Try again</Text></Text>
              </TouchableOpacity>
            )
            : (q.data ?? []).length === 0 ? <Text style={styles.text}>Nothing is missing any more. Pull down to refresh.</Text>
            : (q.data ?? []).map((s) => (
              <Text key={s.exam_subject} style={styles.text}><Text style={styles.bold}>{s.subject_name}</Text>: {missingText(s)}</Text>
            ))}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  text: { fontSize: FontSize.sm, color: Colors.text },
  bold: { fontWeight: '700' },
  link: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600' },
  toggle: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  box: { backgroundColor: Colors.warningLight, borderRadius: BorderRadius.md, padding: Spacing.sm, gap: Spacing.xs },
});
