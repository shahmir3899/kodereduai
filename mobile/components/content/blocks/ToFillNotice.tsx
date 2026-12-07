import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import Button from '../../ui/Button';
import { Colors, FontSize, Spacing, BorderRadius } from '../../../constants/colors';

/** The list of what is left to fill before a paper or worksheet can be set Ready (web: blocks/StatusBar.jsx). */
export default function ToFillNotice({ title, lines, onClose }: { title: string; lines: string[]; onClose: () => void }) {
  if (!lines.length) return null;
  return (
    <View style={styles.box} accessibilityRole="alert">
      <Text style={styles.title}>{title}</Text>
      {lines.slice(0, 8).map((line) => <Text key={line} style={styles.line}>• {line}</Text>)}
      {lines.length > 8 ? <Text style={styles.line}>and {lines.length - 8} more</Text> : null}
      <Button title="Close" size="sm" variant="ghost" onPress={onClose} />
    </View>
  );
}

const styles = StyleSheet.create({
  box: { backgroundColor: Colors.warningLight, borderRadius: BorderRadius.sm, padding: Spacing.sm, gap: 2 },
  title: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  line: { fontSize: FontSize.sm, color: Colors.textSecondary },
});
