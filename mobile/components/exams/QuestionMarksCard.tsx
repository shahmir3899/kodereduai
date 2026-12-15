import React, { useEffect, useRef, useState } from 'react';
import { View, Text, TextInput, Switch, TouchableOpacity, StyleSheet } from 'react-native';
import { questionName, questionState, type MarkingQuestion } from '../../services/questionMarks';
import { validateMark, type MarkRow } from '../../services/marksEntry';
import Select from '../ui/Select';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

interface Props {
  rows: MarkRow[];
  index: number;
  questions: MarkingQuestion[];
  total: number;
  passing: number;
  // The student's total as saved: a half-filled row keeps it.
  savedTotal: string;
  // rows.length means "done with the last student".
  onGo: (index: number) => void;
  onMark: (key: string, text: string) => void;
  onAbsent: (absent: boolean) => void;
  onRemarks: (text: string) => void;
}

// One student's marks, a box per question. The total counts only when every question has a mark (0 must be typed).
export default function QuestionMarksCard({ rows, index, questions, total, passing, savedTotal, onGo, onMark, onAbsent, onRemarks }: Props) {
  const row = rows[index];
  const boxes = useRef<Array<TextInput | null>>([]);
  const [remarksFor, setRemarksFor] = useState<number | null>(null);
  const [typing, setTyping] = useState<string | null>(null);

  // Moving to another student lands in the first box; the first student shown does not pop the keyboard up.
  const shown = useRef(row.studentId);
  useEffect(() => {
    if (shown.current === row.studentId) return;
    shown.current = row.studentId;
    if (!row.isAbsent) boxes.current[0]?.focus();
  }, [row.studentId, row.isAbsent]);

  const state = questionState(row, questions);
  const tone = !state.complete ? styles.muted : state.sum >= passing ? styles.pass : styles.fail;
  const saved = savedTotal === '' ? '' : String(Number(savedTotal));
  const line = row.isAbsent ? 'Absent'
    : state.invalid ? 'Check the marks in red'
    : state.left === questions.length ? (saved ? `Saved total ${saved}` : 'No marks yet')
    : state.left > 0 ? `${state.left} left${saved ? `, saved total ${saved}` : ''}` : '';

  return (
    <View style={styles.card}>
      <Select label={`Student ${index + 1} of ${rows.length}`} value={row.studentId}
        onChange={(id) => { const to = rows.findIndex((r) => r.studentId === id); if (to !== index) onGo(to); }}
        options={rows.map((r) => ({
          value: r.studentId,
          label: `${r.isAbsent || questionState(r, questions).complete ? '✓ ' : ''}${r.roll ? `${r.roll}. ` : ''}${r.name}`,
        }))} />
      <View style={styles.line}>
        <View style={styles.flex} accessibilityLiveRegion="polite">
          {!row.isAbsent && state.left < questions.length ? <Text style={styles.total}><Text style={tone}>{state.sum}</Text> / {total}</Text> : null}
          {line ? <Text style={styles.sub}>{line}</Text> : null}
        </View>
        <Text style={styles.sub}>Absent</Text>
        <Switch value={row.isAbsent} onValueChange={onAbsent} accessibilityLabel={`${row.name} absent`}
          trackColor={{ true: Colors.error, false: Colors.border }} />
      </View>
      {row.isAbsent ? null : questions.map((q, i) => {
        const text = row.questions?.[q.key] ?? '';
        // A lone dot is the start of ".5", so it is not called wrong until the person leaves the box.
        const error = typing === q.key && text === '.' ? null : validateMark(text, q.max);
        return (
          <View key={q.key} style={styles.line}>
            <View style={styles.flex}>
              <Text style={styles.name}>{questionName(q)}</Text>
              {q.title ? <Text style={styles.sub} numberOfLines={1}>{q.title}</Text> : null}
              {error ? <Text style={styles.error}>{error}</Text> : null}
            </View>
            <TextInput
              ref={(el) => { boxes.current[i] = el; }}
              style={[styles.box, error ? styles.boxError : null]}
              value={text}
              onChangeText={(t) => onMark(q.key, t.replace(',', '.'))}
              keyboardType="decimal-pad"
              returnKeyType="next"
              submitBehavior="submit"
              // As on the marked sheet: the next question, then the next student.
              onSubmitEditing={() => (i + 1 < questions.length ? boxes.current[i + 1]?.focus() : onGo(index + 1))}
              onFocus={() => setTyping(q.key)}
              onBlur={() => setTyping((k) => (k === q.key ? null : k))}
              maxLength={7}
              selectTextOnFocus
              accessibilityLabel={`${row.name}, ${questionName(q)}, out of ${q.max}`}
            />
            <Text style={styles.max}>/ {q.max}</Text>
          </View>
        );
      })}
      {remarksFor === row.studentId || row.remarks !== '' ? (
        <TextInput style={styles.remarks} value={row.remarks} onChangeText={onRemarks} placeholder="Remarks"
          placeholderTextColor={Colors.textTertiary} accessibilityLabel={`Remarks for ${row.name}`} />
      ) : (
        <TouchableOpacity accessibilityRole="button" style={styles.add} onPress={() => setRemarksFor(row.studentId)}>
          <Text style={styles.addText}>+ Remarks</Text>
        </TouchableOpacity>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.sm, gap: Spacing.sm },
  line: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, minHeight: 44 },
  flex: { flex: 1 },
  name: { fontSize: FontSize.md, color: Colors.text, fontWeight: '600' },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary },
  total: { fontSize: FontSize.lg, fontWeight: '700', color: Colors.textSecondary },
  muted: { color: Colors.text },
  pass: { color: Colors.success },
  fail: { color: Colors.error },
  error: { fontSize: FontSize.xs, color: Colors.error },
  box: {
    width: 72, minHeight: 44, textAlign: 'center', fontSize: FontSize.md, fontWeight: '600', color: Colors.text,
    borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, backgroundColor: Colors.surface,
  },
  boxError: { borderColor: Colors.error },
  max: { width: 40, fontSize: FontSize.sm, color: Colors.textSecondary },
  add: { minHeight: 44, justifyContent: 'center' },
  addText: { fontSize: FontSize.sm, color: Colors.primary },
  remarks: {
    borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md,
    paddingHorizontal: Spacing.md, minHeight: 44, fontSize: FontSize.sm, color: Colors.text,
  },
});
