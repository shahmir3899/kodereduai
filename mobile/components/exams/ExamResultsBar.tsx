import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { useGroupPublishing } from '../../hooks/useExamGroups';
import { inventoryErrorMessage } from '../../services/inventory';
import { resultsBar, type ExamLite } from '../../services/marksEntry';
import Button from '../ui/Button';
import StatusPill from '../ui/StatusPill';
import { useToast } from '../ui/Toast';
import { confirm } from '../ui/confirm';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

// Marks Entry: how far the picked exam is, over all its subjects, and Announce results for admins and principals.
// Announces this one exam (one class), not the other classes of the same exam.
export default function ExamResultsBar({ exam, unsaved, canAnnounce, onChanged }: {
  exam: ExamLite; unsaved: boolean; canAnnounce: boolean; onChanged: () => void;
}) {
  const toast = useToast();
  const { announceExam } = useGroupPublishing();
  const bar = resultsBar(exam, unsaved);

  const announce = async () => {
    const ok = await confirm({
      title: 'Announce results?',
      message: `Results of ${exam.name}${exam.class_name ? ` for ${exam.class_name}` : ''} (all subjects) become visible, and parents and students are notified.`,
      confirmLabel: 'Announce',
    });
    if (!ok) return;
    try {
      await announceExam.mutateAsync(exam.id);
      toast.success('Results announced.');
    } catch (err) {
      toast.error(inventoryErrorMessage(err, 'Could not announce the results.'));
    }
    onChanged(); // also after a refusal: the counts here may be old
  };

  if (bar.announced) {
    return (
      <View style={styles.box}>
        <View style={styles.pill}><StatusPill label="Results announced" tone="success" /></View>
        <Text style={styles.warn}>Changes to these marks show to parents and students at once.</Text>
      </View>
    );
  }
  return (
    <View style={styles.box}>
      <Text style={styles.text}><Text style={styles.bold}>{bar.progress}</Text> marks entered in all subjects of this exam</Text>
      {canAnnounce ? (
        <>
          {bar.hint ? <Text style={styles.sub}>{bar.hint}</Text> : null}
          <Button title="Announce results" size="sm" style={styles.button} disabled={!bar.ready} loading={announceExam.isPending} onPress={announce} />
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.md },
  pill: { alignSelf: 'flex-start' },
  text: { fontSize: FontSize.sm, color: Colors.text },
  bold: { fontWeight: '700' },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
  warn: { fontSize: FontSize.sm, color: Colors.warningText, marginTop: Spacing.xs },
  button: { marginTop: Spacing.sm },
});
