import React, { useMemo, useState } from 'react';
import { StyleSheet, Switch, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { Image } from 'expo-image';
import Button from '../../ui/Button';
import PaperPhotoViewer from '../PaperPhotoViewer';
import { usePartKinds, usePictureLookups } from '../../../hooks/useBlockPaper';
import { blockPictures, isQuestionBlock, numbersLookWrong, type Block, type Registry } from '../../../services/shared/blockDocument';
import { describePicture } from '../../../services/shared/pictureRefs';
import { AI_OFF, keptBlocks, marksCheck, scanCardLine, scanMarkFromText, scanMarks, scanSummary, thumbUrl, wordSummary, type BlockScanResult } from '../../../services/blockPaper';
import type { PagePhoto } from '../../../services/paperPages';
import { Colors, FontSize, Spacing, BorderRadius } from '../../../constants/colors';

// What the photo scan read (Paper Builder v2), as on the web's blocks/BlockScanReview.jsx: one card per block with
// its kind, title, marks and pictures. The teacher unticks anything wrong and adds the rest; details are fixed in
// the editor afterwards, where the preview is.
// word: the questions came from a Word file. There is no photo, so the number printed on the child's sheet and the marks
// are fixed here, and the total is checked against examTotal (the exam subject's).
export default function BlockScanReview({ result, photos, registry, busy, word = false, examTotal = null, onAccept, onStartOver, onReadWithAI, aiOff = false }: {
  result: BlockScanResult; photos: PagePhoto[]; registry: Registry | null; busy?: boolean; word?: boolean; examTotal?: number | null;
  onAccept: (blocks: Block[]) => void; onStartOver: () => void; onReadWithAI?: () => void; aiOff?: boolean;
}) {
  const lookups = usePictureLookups();
  const { data: partKinds } = usePartKinds();
  // As typed; blank marks are sent as null, as on the web.
  const [edits, setEdits] = useState<Record<number, { label?: string; marks?: string }>>({});
  const edit = (index: number, patch: { label?: string; marks?: string }) => setEdits((e) => ({ ...e, [index]: { ...e[index], ...patch } }));
  const blocks = useMemo(() => (result.blocks ?? []).map((block, index): Block => {
    const e = edits[index];
    if (!e) return block;
    return {
      ...block,
      ...(e.label !== undefined ? { label: e.label } : {}),
      ...(e.marks !== undefined ? { marks: scanMarkFromText(e.marks) as number, flag: undefined } : {}),
    };
  }), [result, edits]);
  const [skipped, setSkipped] = useState<number[]>([]);
  const [viewer, setViewer] = useState<number | null>(null);
  const kept = keptBlocks(blocks, skipped);
  const check = marksCheck(scanMarks(kept, registry), examTotal || result.header?.total_marks, word, examTotal ? 'exam' : 'paper');
  const notes = result.notes ?? [];
  const wrongNumbers = word && numbersLookWrong(kept.filter((b) => isQuestionBlock(b, registry)).map((b) => b.label));
  const renumber = () => {
    let count = 0;
    blocks.forEach((block, index) => {
      if (skipped.includes(index) || !isQuestionBlock(block, registry)) return;
      count += 1;
      edit(index, { label: String(count) });
    });
  };
  let number = 0;
  return (
    <View style={styles.gap}>
      <Text style={styles.hint}>{word ? wordSummary(blocks.filter((b) => isQuestionBlock(b, registry)).length) : scanSummary(result, photos.length)}</Text>
      {notes.length > 0 ? (
        <View style={styles.notes} accessibilityRole="summary">
          <Text style={styles.noteTitle}>Check these:</Text>
          {notes.map((n) => <Text key={n} style={styles.noteText}>• {n}</Text>)}
        </View>
      ) : null}
      {wrongNumbers ? (
        <View style={styles.notes}>
          <Text style={styles.noteText}>The question numbers repeat or skip. Renumber them if the printed paper will be made from here.</Text>
          <Button title="Renumber 1, 2, 3" size="sm" variant="outline" onPress={renumber} />
        </View>
      ) : null}
      {photos.length > 0 ? <Button title="View the photo" size="sm" variant="outline" onPress={() => setViewer(photos[0].page_number)} /> : null}
      {blocks.map((block, index) => {
        const isQuestion = isQuestionBlock(block, registry);
        if (isQuestion) number += 1;
        const included = !skipped.includes(index);
        const pictures = blockPictures(block).slice(0, 8).map((ref) => describePicture(ref, lookups));
        const line = scanCardLine(block, isQuestion && !word ? number : null, registry, photos.length, partKinds);
        return (
          <View key={`${block.id ?? 'b'}-${index}`} style={[styles.card, !included && styles.off]}>
            <View style={styles.row}>
              <View style={styles.flex}>
                <Text style={styles.sub}>{line}</Text>
                <Text style={styles.title}>{block.title || 'No instruction read'}</Text>
              </View>
              {isQuestion && !word ? <Text style={styles.sub}>{block.marks ?? 0} mark{Number(block.marks) === 1 ? '' : 's'}</Text> : null}
              <Switch value={included} accessibilityLabel={`Add ${line} to the paper`}
                onValueChange={(on) => setSkipped((s) => (on ? s.filter((i) => i !== index) : [...s, index]))} />
            </View>
            {isQuestion && word ? (
              <View style={styles.row}>
                <Text style={styles.sub}>Number</Text>
                <TextInput style={styles.box} value={block.label ?? ''} maxLength={12} selectTextOnFocus
                  accessibilityLabel={`Printed number of question ${number}`} onChangeText={(t) => edit(index, { label: t })} />
                <Text style={styles.sub}>Marks</Text>
                <TextInput style={[styles.box, block.flag && included ? styles.boxWarn : null]} keyboardType="decimal-pad" maxLength={6} selectTextOnFocus
                  value={edits[index]?.marks ?? (block.marks == null ? '' : String(block.marks))}
                  accessibilityLabel={`Marks of question ${number}`} onChangeText={(t) => edit(index, { marks: t })} />
              </View>
            ) : null}
            {word && block.flag && included ? <Text style={styles.flag}>{block.flag}</Text> : null}
            {pictures.length > 0 ? (
              <View style={styles.thumbs}>
                {pictures.map((p, i) => {
                  const uri = thumbUrl(p?.image);
                  // eslint-disable-next-line react/no-array-index-key -- a block may use one picture twice
                  return uri ? <Image key={i} source={{ uri }} style={styles.thumb} contentFit="contain" accessibilityLabel={p?.label} />
                    : <Text key={i} style={styles.missing}>{p?.label || 'picture'}</Text>;
                })}
              </View>
            ) : null}
            {block.page_number && photos.length > 0 ? (
              <TouchableOpacity accessibilityRole="button" onPress={() => setViewer(block.page_number as number)}>
                <Text style={styles.link}>See page {block.page_number}</Text>
              </TouchableOpacity>
            ) : null}
          </View>
        );
      })}
      {check ? <Text style={[styles.check, check.ok ? styles.ok : styles.warn]}>{check.text}</Text> : null}
      <Button title={word ? `Save paper (${kept.length})` : `Add ${kept.length} to the paper`} onPress={() => onAccept(kept)} disabled={kept.length === 0 || busy} loading={busy} />
      {onReadWithAI ? <Button title="Read with AI" variant="ghost" size="sm" onPress={onReadWithAI} disabled={busy || aiOff} /> : null}
      {onReadWithAI && aiOff ? <Text style={styles.aiOff}>{AI_OFF}</Text> : null}
      <Button title={word ? 'Choose another file' : 'Start over'} variant="ghost" size="sm" onPress={onStartOver} />
      <PaperPhotoViewer visible={viewer !== null} photos={photos} page={viewer ?? 1} box={null}
        onPageChange={(page) => setViewer(page)} onClose={() => setViewer(null)} />
    </View>
  );
}

const styles = StyleSheet.create({
  gap: { gap: Spacing.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  flex: { flex: 1 },
  hint: { fontSize: FontSize.sm, color: Colors.textSecondary },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary },
  title: { fontSize: FontSize.md, color: Colors.text },
  card: { backgroundColor: Colors.surfaceSecondary, borderRadius: BorderRadius.sm, padding: Spacing.sm, gap: Spacing.xs },
  off: { opacity: 0.5 },
  box: { width: 64, minHeight: 44, textAlign: 'center', fontSize: FontSize.md, color: Colors.text, backgroundColor: Colors.surface, borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.sm },
  boxWarn: { borderColor: Colors.warning },
  flag: { fontSize: FontSize.sm, color: Colors.warningText },
  thumbs: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  thumb: { width: 40, height: 40, backgroundColor: Colors.surface, borderRadius: 4, borderWidth: 1, borderColor: Colors.border },
  missing: { minWidth: 40, height: 40, paddingHorizontal: 4, fontSize: FontSize.xxs, color: Colors.textSecondary, borderWidth: 1, borderStyle: 'dashed', borderColor: Colors.textTertiary, borderRadius: 4, textAlignVertical: 'center' },
  link: { fontSize: FontSize.sm, color: Colors.primary },
  notes: { backgroundColor: Colors.warningLight, borderRadius: BorderRadius.sm, padding: Spacing.sm, gap: 2 },
  noteTitle: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.warningText },
  noteText: { fontSize: FontSize.sm, color: Colors.warningText },
  check: { fontSize: FontSize.sm, borderRadius: BorderRadius.sm, padding: Spacing.sm },
  aiOff: { fontSize: FontSize.xs, color: Colors.textSecondary, textAlign: 'center' },
  ok: { backgroundColor: Colors.successLight, color: Colors.text },
  warn: { backgroundColor: Colors.warningLight, color: Colors.warningText },
});
