import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import BottomSheet from '../../ui/BottomSheet';
import Button from '../../ui/Button';
import Input from '../../ui/Input';
import { Colors, FontSize, Spacing } from '../../../constants/colors';

/**
 * A name for a school design: "Save this design for the school" (save) or renaming one (rename). The caller does
 * the saving and says what went wrong, so the same sheet serves both.
 */
export default function SaveDesignSheet({ visible, title, startName = '', busy, error, onSubmit, onClose }: {
  visible: boolean; title: string; startName?: string; busy?: boolean; error?: string | null;
  onSubmit: (name: string) => void; onClose: () => void;
}) {
  const [name, setName] = useState(startName);
  useEffect(() => { if (visible) setName(startName); }, [visible, startName]);
  return (
    <BottomSheet visible={visible} onClose={onClose} title={title}>
      <View style={styles.body}>
        <Input label="Name" value={name} onChangeText={setName} maxLength={120} placeholder="e.g. Urdu letter joining, 5 rows" />
        <Text style={styles.help}>The parts, their settings and how many there are are saved. What they say, answers and pictures are not.</Text>
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <Button title="Save" loading={busy} disabled={!name.trim()} onPress={() => onSubmit(name.trim())} />
      </View>
    </BottomSheet>
  );
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: Spacing.lg, paddingBottom: Spacing.lg, gap: Spacing.sm },
  help: { fontSize: FontSize.xs, color: Colors.textSecondary },
  error: { fontSize: FontSize.sm, color: Colors.error },
});
