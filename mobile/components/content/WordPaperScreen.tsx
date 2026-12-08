import React, { useEffect, useState } from 'react';
import { ActivityIndicator, Alert, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native';
import * as DocumentPicker from 'expo-document-picker';
import { useRouter, type Href } from 'expo-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { examinationsApi } from '../../services/api';
import { listOf } from '../../services/academicYear';
import { useAuth } from '../../contexts/AuthContext';
import { useAcademicYear } from '../../hooks/useAcademicYear';
import { useBlockRegistry } from '../../hooks/useBlockPaper';
import { usePersonaBase } from '../../hooks/usePersonaBase';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import { useClassSubjectOptions, useSectionPicker } from '../../hooks/useSectionPicker';
import { AI_OFF, emptyClassMessage, wordFileProblem, type BlockScanResult } from '../../services/blockPaper';
import { appendFile } from '../../services/formFile';
import { inventoryErrorMessage } from '../../services/inventory';
import { blockReviewFrom, POLL_MS, type GroupStatus } from '../../services/paperPages';
import { autoPaperTitle } from '../../services/questionExtras';
import { capturedPaperToBlocks, type Block } from '../../services/shared/blockDocument';
import { toPartsBlocks } from '../../services/shared/partsDocument';
import Button from '../ui/Button';
import Input from '../ui/Input';
import MultiSelect from '../ui/MultiSelect';
import Select from '../ui/Select';
import { useToast } from '../ui/Toast';
import BlockScanReview from './blocks/BlockScanReview';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

const DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

interface ExamSubjectRow { id: number; exam: number; exam_name: string; subject: number; total_marks: number | string }
interface WordFile { uri: string; name: string }

// Upload a finished Word or PDF paper, as on the web's WordPaperPage (docs/WORD_PAPER_QUESTION_MARKS_PLAN.md): class, subject,
// exams and the file -> the server reads its questions and marks -> check them -> a saved paper, opened in the builder.
export default function WordPaperScreen() {
  const router = useRouter();
  const base = usePersonaBase();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { persona } = useAuth();
  const { current: year } = useAcademicYear();
  const picker = useSectionPicker();
  const { data: registry } = useBlockRegistry();

  const [classPick, setClassPick] = useState<number | null>(null);
  const [subjectId, setSubjectId] = useState<number | null>(null);
  const [targetIds, setTargetIds] = useState<number[]>([]); // exam subjects: 2-A and 2-B have separate exams, one paper
  const [typedTitle, setTypedTitle] = useState<string | null>(null); // null = follow "Exam - Class - Subject"
  const [file, setFile] = useState<WordFile | null>(null);
  const [groupId, setGroupId] = useState<string | null>(null);
  const [freeGroupId, setFreeGroupId] = useState<string | null>(null); // the reading without AI, kept in case the AI cannot read the file
  // The draft made by a save that then failed: a retry fills it instead of leaving an empty paper behind.
  const [draftId, setDraftId] = useState<number | null>(null);

  const classId = picker.masterOf(classPick);
  const subjects = useClassSubjectOptions(classId);
  const examsQ = useScopedQuery('examSubjects', ['class', year?.id ?? null, classId], async () =>
    listOf<ExamSubjectRow>((await examinationsApi.getExamSubjects({ academic_year: year?.id, class_obj: classId, page_size: 9999 })).data),
  { enabled: !!year?.id && !!classId });
  const targets = (examsQ.data ?? []).filter((t) => t.subject === subjectId);
  const chosen = targets.filter((t) => targetIds.includes(t.id));
  // One total to check against: exams that differ are checked one by one in Marks Entry.
  const totals = new Set(chosen.map((t) => Number(t.total_marks)));
  const examTotal = totals.size === 1 ? [...totals][0] : null;
  const title = typedTitle ?? autoPaperTitle(
    chosen[0]?.exam_name ?? '',
    picker.options.find((o) => o.value === classPick)?.label ?? '',
    subjects.find((s) => s.value === subjectId)?.label ?? '',
  );

  const status = useQuery({
    queryKey: ['paper-group-status', groupId, 1],
    enabled: !!groupId,
    queryFn: async () => (await examinationsApi.getPaperGroupStatus(groupId as string, 1)).data as GroupStatus,
    // Stop asking once the file is read: the review must not be redrawn while it is being edited.
    refetchInterval: (q) => (['EXTRACTED', 'FAILED', 'CONFIRMED'].includes(q.state.data?.pages?.[0]?.status ?? '') ? false : POLL_MS),
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const page = groupId ? status.data?.pages?.[0] : undefined;
  const isWord = /\.docx$/i.test(file?.name ?? '');
  const review = groupId ? blockReviewFrom(status.data) : null;
  const failed = page?.status === 'FAILED' ? page.error_message || 'This file could not be read.' : null;

  const startAgain = () => {
    setGroupId(null);
    setFreeGroupId(null);
    setFile(null);
    setDraftId(null); // the class or exam may change too
  };

  const pickFile = async () => {
    // Any file can be tapped: some phones' file managers do not know the .docx type and would grey it out. The name is
    // checked instead.
    const result = await DocumentPicker.getDocumentAsync({ type: '*/*', copyToCacheDirectory: true });
    if (result.canceled || !result.assets?.[0]) return;
    const asset = result.assets[0];
    const problem = wordFileProblem(asset.name, asset.size);
    if (problem) toast.error(problem);
    else {
      setFile({ uri: asset.uri, name: asset.name });
      setGroupId(null); // what is said about the last file
    }
  };

  // Unknown (an older server) counts as on.
  const aiQ = useScopedQuery('paperAiStatus', [], async () => (await examinationsApi.getPaperAiStatus()).data as { available?: boolean }, { staleTime: 0, refetchInterval: 5 * 60 * 1000 });
  const aiOff = aiQ.data?.available === false;
  const recheckAi = aiQ.refetch;

  const upload = useMutation({
    mutationFn: async (ai: boolean) => {
      const form = new FormData();
      await appendFile(form, 'file', { uri: file!.uri, name: file!.name, type: /\.pdf$/i.test(file!.name) ? 'application/pdf' : DOCX });
      form.append('class_obj', String(classId));
      form.append('subject', String(subjectId));
      if (ai) form.append('ai', '1'); // without it the server reads a Word file or an English PDF by its own rules
      return (await examinationsApi.uploadWordPaper(form)).data as { group_id: string };
    },
    onSuccess: (d, ai) => {
      setFreeGroupId(ai ? groupId : null);
      setGroupId(d.group_id);
    },
    onError: (e) => {
      toast.error(inventoryErrorMessage(e, 'The file could not be uploaded. Please try again.'));
      recheckAi();
    },
  });

  const save = useMutation({
    mutationFn: async ({ kept, result }: { kept: Block[]; result: BlockScanResult }) => {
      let id = draftId;
      if (!id) {
        const minutes = Number(result.header?.duration_minutes);
        id = ((await examinationsApi.ensurePaperDraft({
          class_obj: classId, subject: subjectId, paper_title: title.trim(),
          ...(chosen.length > 0 ? { exam: chosen[0].exam, exam_subject: chosen[0].id } : {}),
          ...(minutes > 0 ? { duration_minutes: Math.round(minutes) } : {}),
        })).data as { id: number }).id;
        setDraftId(id);
      }
      const blocks = toPartsBlocks(capturedPaperToBlocks({ blocks: kept }));
      await examinationsApi.savePaperDocument(id, {
        direction: result.direction || 'ltr',
        header: Number(result.header?.duration_minutes) > 0 ? {} : { hide_time: true }, // no time on the file: do not print the default
        blocks,
      });
      // Only links the upload to the paper; the paper itself is already saved.
      if (page?.upload_id) await examinationsApi.confirmPaperUpload(page.upload_id, { exam_paper_id: id, confirmed_data: { blocks: kept } }).catch(() => undefined);
      let markingError = '';
      if (chosen.length > 0) {
        // The paper is saved either way; its questions can also be linked later on the website.
        try {
          const { rows } = (await examinationsApi.getPaperMarking(id)).data as { rows: unknown[] };
          await examinationsApi.savePaperMarking(id, { rows, exam_subjects: chosen.map((t) => t.id) });
        } catch (e) {
          markingError = `${inventoryErrorMessage(e, '')} Use "Use for marks entry" on the website.`.trim();
        }
      }
      return { id, markingError };
    },
    onSuccess: ({ id, markingError }) => {
      ['examPapers', 'examPaper', 'examSubjects', 'markingScheme', 'paperDocument'].forEach((root) =>
        queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] === root }));
      if (markingError) toast.error(`The paper is saved, but not set up for marks entry. ${markingError}`);
      else toast.success('The paper is saved. Check how it looks before you print it.');
      // This screen stays alive behind the tabs, so the next paper must start clean.
      startAgain();
      setTargetIds([]);
      setTypedTitle(null);
      router.replace({ pathname: `${base}/paper-builder`, params: { id } } as Href);
    },
    onError: (e) => toast.error(inventoryErrorMessage(e, 'The paper could not be saved. Please try again.')),
  });

  const readWithAI = () => Alert.alert('Read with AI?', 'The paper is read again from the file, so changes made on this screen are lost. It takes about a minute.', [
    { text: 'Cancel', style: 'cancel' },
    { text: 'Read with AI', onPress: () => upload.mutate(true) },
  ]);

  const resetUpload = upload.reset;
  useEffect(() => {
    if (failed) recheckAi();
  }, [failed, recheckAi]);
  // The AI could not read it: go back to the reading there was.
  useEffect(() => {
    if (!failed || !freeGroupId) return;
    toast.error(failed);
    setGroupId(freeGroupId);
    setFreeGroupId(null);
    resetUpload(); // so "Read with AI" can be tried again
  }, [failed, freeGroupId, toast, resetUpload]);

  const reading = upload.isPending || (!!groupId && !review && !failed);
  const ready = !!classId && !!subjectId && !!title.trim() && !!file;

  return (
    <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        {review && !reading ? (
          <>
            <Text style={styles.name}>{title}</Text>
            <BlockScanReview key={groupId} word result={review.result} photos={[]} registry={registry ?? null} examTotal={examTotal} busy={save.isPending}
              onAccept={(kept) => save.mutate({ kept, result: review.result })} onStartOver={startAgain}
              aiOff={aiOff} onReadWithAI={page?.free ? readWithAI : undefined} />
          </>
        ) : reading ? (
          <View style={styles.reading} accessibilityLiveRegion="polite">
            <ActivityIndicator color={Colors.primary} size="large" />
            <Text style={styles.name}>Reading {file?.name}</Text>
            <Text style={styles.sub}>{upload.variables ? 'This takes about a minute.' : isWord ? 'This takes a few seconds.' : 'This can take a minute.'} Please keep the app open.</Text>
            {status.isError ? <Button title="Check again" variant="outline" size="sm" onPress={() => status.refetch()} /> : null}
          </View>
        ) : (
          <>
            {failed ? <Text style={styles.error} accessibilityRole="alert">{failed}</Text> : null}
            {failed && page?.free ? <Button title="Read with AI" variant="outline" disabled={!ready || aiOff} onPress={() => upload.mutate(true)} /> : null}
            {failed && page?.free && aiOff ? <Text style={styles.sub}>{AI_OFF}</Text> : null}
            <Select label="Class" searchable value={classPick} options={picker.options} placeholder={picker.isLoading ? 'Loading classes...' : 'Choose a class'}
              onChange={(v) => { setClassPick(v); setSubjectId(null); setTargetIds([]); }} />
            {!picker.isLoading && picker.options.length === 0 ? <Text style={styles.sub}>{emptyClassMessage(persona)}</Text> : null}
            <Select label="Subject" searchable value={subjectId} options={subjects} placeholder="Choose a subject" disabled={!classId}
              onChange={(v) => { setSubjectId(v); setTargetIds([]); }} />
            <MultiSelect label="Exams" values={targetIds} disabled={targets.length === 0}
              options={targets.map((t) => ({ value: t.id, label: `${t.exam_name}, out of ${Number(t.total_marks)}` }))}
              onToggle={(id) => setTargetIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]))}
              placeholder={!subjectId ? 'Choose the class and subject first' : examsQ.isLoading ? 'Loading exams...' : targets.length === 0 ? 'No exam has this subject yet' : 'Choose exams'}
              hint="Marks of the chosen exams can then be entered question by question." />
            <Input label="Paper title" value={title} maxLength={250} onChangeText={(v) => setTypedTitle(v || null)} />
            <Button title={file ? 'Choose another file' : 'Choose the Word or PDF file'} variant="outline" onPress={pickFile} />
            <Text style={styles.sub}>{file ? file.name : 'A .docx or .pdf file, 10 MB and 15 PDF pages at most. The file itself is not kept; only its questions and pictures are.'}</Text>
            <Text style={styles.sub}>If you have both, upload the Word file: its wording is copied exactly. A PDF in Urdu, or a scanned one, is read by AI, so proofread it.</Text>
            <Button title="Read the paper" onPress={() => upload.mutate(false)} disabled={!ready} />
          </>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg, paddingBottom: Spacing.xxxl, gap: Spacing.sm },
  reading: { alignItems: 'center', gap: Spacing.md, paddingVertical: Spacing.xxxl },
  name: { fontSize: FontSize.md, fontWeight: '600', color: Colors.text },
  sub: { fontSize: FontSize.sm, color: Colors.textSecondary },
  error: { fontSize: FontSize.sm, color: Colors.errorText, backgroundColor: Colors.errorLight, borderRadius: BorderRadius.md, padding: Spacing.md },
});
