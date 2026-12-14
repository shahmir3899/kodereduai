import React from 'react';
import { View, Text, ScrollView, StyleSheet } from 'react-native';
import { examinationsApi } from '../../services/api';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import { PAPER_STATES, paperMarksNote, paperSummary, papersByClass, type PaperStatusRow } from '../../services/examGroups';
import BottomSheet from '../ui/BottomSheet';
import StatusPill from '../ui/StatusPill';
import { SectionError, SectionLoading } from '../ui/SectionState';
import { Colors, FontSize, Spacing } from '../../constants/colors';

// Which subjects of an exam group have a paper, class by class: the web's Papers button
// (ExamPaperStatus.jsx). Read only; the papers themselves are made in the Paper Builder.
export default function ExamPapersSheet({ groupId, groupName, visible, onClose }: { groupId: number; groupName: string; visible: boolean; onClose: () => void }) {
  const q = useScopedQuery('examPaperStatus', ['group', groupId], async () =>
    (await examinationsApi.getExamPaperStatus({ group: groupId })).data as PaperStatusRow[],
  { enabled: visible, retry: false });
  const rows = q.data ?? [];

  return (
    <BottomSheet visible={visible} onClose={onClose} title={`Papers: ${groupName}`}>
      <ScrollView style={styles.scroll} contentContainerStyle={styles.content}>
        {q.isLoading ? <SectionLoading /> : null}
        {q.isError ? <SectionError message="The papers could not be loaded." onRetry={() => q.refetch()} /> : null}
        {q.data ? <Text style={styles.summary}>{paperSummary(rows)}</Text> : null}
        {papersByClass(rows).map((g) => (
          <View key={g.exam} style={styles.group}>
            <Text style={styles.className}>{g.className}</Text>
            {g.rows.map((r) => {
              const note = paperMarksNote(r);
              return (
                <View key={r.exam_subject} style={styles.row}>
                  <View style={styles.who}>
                    <Text style={styles.subject} numberOfLines={1}>{r.subject_name}</Text>
                    {note ? <Text style={styles.note}>{note}</Text> : null}
                    {r.papers.length > 1 ? <Text style={styles.note}>{r.papers.length} papers</Text> : null}
                  </View>
                  <StatusPill label={PAPER_STATES[r.state].label} tone={PAPER_STATES[r.state].tone} />
                </View>
              );
            })}
          </View>
        ))}
      </ScrollView>
    </BottomSheet>
  );
}

const styles = StyleSheet.create({
  scroll: { maxHeight: 520 },
  content: { gap: Spacing.md, paddingBottom: Spacing.lg, paddingHorizontal: Spacing.lg },
  summary: { fontSize: FontSize.sm, color: Colors.text },
  group: { gap: Spacing.xs },
  className: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: Colors.border, paddingTop: Spacing.xs },
  who: { flex: 1 },
  subject: { fontSize: FontSize.sm, color: Colors.text },
  note: { fontSize: FontSize.xs, color: Colors.warning },
});
