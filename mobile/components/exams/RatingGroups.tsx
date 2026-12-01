import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { BEHAVIOUR_FIELDS, RATING_LABELS, SKILL_FIELDS, toggleRating, type AssessmentForm, type RatingField } from '../../services/assessments';
import { BorderRadius, Colors, FontSize, Spacing } from '../../constants/colors';

// The 12 ratings (Skills, then Behaviour) as 1-5 chips; tapping the chosen one clears it. Shared by
// the class Assessments editor and a student's Assessment tab.
export default function RatingGroups({ form, onChange }: { form: AssessmentForm; onChange: (f: AssessmentForm) => void }) {
  const group = (title: string, fields: ReadonlyArray<readonly [RatingField, string]>) => (
    <View style={styles.group}>
      <Text style={styles.groupTitle}>{title}</Text>
      {fields.map(([key, label]) => (
        <View key={key} style={styles.ratingRow}>
          <View style={styles.ratingHead}>
            <Text style={styles.ratingLabel}>{label}</Text>
            <Text style={styles.ratingText}>{form[key] ? RATING_LABELS[form[key] as number] : 'Not rated'}</Text>
          </View>
          <View style={styles.chips}>
            {[1, 2, 3, 4, 5].map((n) => (
              <TouchableOpacity accessibilityRole="button" key={n} style={[styles.chip, form[key] === n && styles.chipOn]}
                accessibilityLabel={`${label} ${n}`} accessibilityState={{ selected: form[key] === n }} onPress={() => onChange(toggleRating(form, key, n))}>
                <Text style={[styles.chipText, form[key] === n && styles.chipTextOn]}>{n}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>
      ))}
    </View>
  );
  return <>{group('Skills', SKILL_FIELDS)}{group('Behaviour', BEHAVIOUR_FIELDS)}</>;
}

const styles = StyleSheet.create({
  group: { marginBottom: Spacing.lg },
  groupTitle: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text, marginBottom: Spacing.sm },
  ratingRow: { backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.sm },
  ratingHead: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: Spacing.sm },
  ratingLabel: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  ratingText: { fontSize: FontSize.xs, color: Colors.textSecondary },
  chips: { flexDirection: 'row', gap: Spacing.sm },
  chip: { flex: 1, alignItems: 'center', paddingVertical: Spacing.sm, borderRadius: BorderRadius.md, borderWidth: 1, borderColor: Colors.border },
  chipOn: { backgroundColor: Colors.primary, borderColor: Colors.primary },
  chipText: { fontSize: FontSize.md, fontWeight: '600', color: Colors.textSecondary },
  chipTextOn: { color: Colors.textInverse },
});
