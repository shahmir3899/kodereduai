import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  View, Text, TextInput, Modal, ScrollView, KeyboardAvoidingView, Platform, StyleSheet,
} from 'react-native';
import { useNavigation } from 'expo-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { examinationsApi } from '../../services/api';
import { listOf } from '../../services/academicYear';
import type { ClassOption } from '../../services/attendanceEntry';
import {
  TOTAL_RATINGS, buildBulkPayload, buildRemarkRequest, canEditPrincipalRemark, canSuggestRemark,
  changedStudents, formFromRow, monthOptions, ratedCount,
  type AssessmentForm, type RemarkType, type RosterRow,
} from '../../services/assessments';
import { useAuth } from '../../contexts/AuthContext';
import { useAttendanceClassOptions } from '../../hooks/useAcademicYear';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import { useRefreshControl } from '../../hooks/useRefreshControl';
import Select from '../ui/Select';
import SearchBar from '../ui/SearchBar';
import Button from '../ui/Button';
import Skeleton from '../ui/Skeleton';
import ErrorState from '../ui/ErrorState';
import EmptyState from '../ui/EmptyState';
import RecordCard from '../ui/RecordCard';
import { useToast } from '../ui/Toast';
import { saveFailureMessage } from '../../services/errorKind';
import { confirm } from '../ui/confirm';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';
import AppList from '../ui/AppList';
import RatingGroups from './RatingGroups';

interface Props {
  // Teachers pass their own sections; admins leave it out and get every class.
  classOptions?: ClassOption[];
}

// Monthly student assessments: skill and behaviour ratings (1 to 5) plus remarks. Only the
// students you changed are sent on save. Needs a connection to save.
const PAGE_SIZE = 5;

export default function AssessmentsScreen({ classOptions }: Props) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const navigation = useNavigation();
  const { effectiveRole, isSuperAdmin } = useAuth();
  const canPrincipal = canEditPrincipalRemark(effectiveRole, isSuperAdmin);
  const { year, options, isLoading: classesLoading } = useAttendanceClassOptions(classOptions);
  const yearId = year.current?.id ?? null;

  const [classId, setClassId] = useState<number | null>(null);
  const [month, setMonth] = useState(new Date().getMonth() + 1);
  const [search, setSearch] = useState('');
  const [edits, setEdits] = useState<Record<number, AssessmentForm>>({});
  const [editing, setEditing] = useState<number | null>(null);
  const [page, setPage] = useState(0);
  const editsRef = useRef(edits);
  editsRef.current = edits;

  // Teachers get their first section pre-selected, as on the web.
  useEffect(() => {
    if (classOptions && classOptions.length > 0 && classId == null) setClassId(classOptions[0].id);
  }, [classOptions, classId]);

  const option = options.find((o) => o.id === classId) ?? null;
  const sessionClassId = option?.isSession ? option.id : null;
  const classObjId = option ? (option.classObj ?? option.id) : null;

  // Fresh each time so ratings from the web or another teacher show up.
  const rosterQ = useScopedQuery('studentAssessments', [yearId, month, sessionClassId, classObjId], async () =>
    listOf<RosterRow>((await examinationsApi.getStudentTermAssessmentRoster({
      academic_year: yearId,
      month,
      ...(sessionClassId ? { session_class: sessionClassId } : {}),
      ...(classObjId ? { class_obj: classObjId } : {}),
    })).data),
  { enabled: !!option && !!yearId, staleTime: 0 });
  const roster = rosterQ.data ?? [];
  const refreshControl = useRefreshControl(rosterQ.refetch);

  const changed = useMemo(() => changedStudents(roster, edits), [roster, edits]);
  const dirty = changed.length > 0;
  const formFor = (row: RosterRow) => edits[row.student] ?? formFromRow(row);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    // Teachers work 5 at a time; Next saves those 5 and moves on. Search shows all matches.
    if (!q) return roster.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);
    return roster.filter((r) => r.student_name.toLowerCase().includes(q) || String(r.roll_number ?? '').toLowerCase().includes(q));
  }, [roster, search, page]);
  const pageCount = Math.max(1, Math.ceil(roster.length / PAGE_SIZE));
  const isLastPage = page >= pageCount - 1;
  const isSearching = !!search.trim();

  const discardOk = useCallback(async () => {
    if (changedStudents(rosterRef.current, editsRef.current).length === 0) return true;
    return confirm({ title: 'Discard changes?', message: 'You have assessments that are not saved.', confirmLabel: 'Discard', destructive: true });
  }, []);
  const rosterRef = useRef<RosterRow[]>([]);
  rosterRef.current = roster;

  useEffect(() => {
    return navigation.addListener('beforeRemove', (e) => {
      if (changedStudents(rosterRef.current, editsRef.current).length === 0) return;
      e.preventDefault();
      confirm({ title: 'Leave without saving?', message: 'Your assessments will be lost.', confirmLabel: 'Leave', destructive: true })
        .then((ok) => ok && navigation.dispatch(e.data.action));
    });
  }, [navigation]);

  const switchTo = async (apply: () => void) => {
    if (!(await discardOk())) return;
    setEdits({});
    setEditing(null);
    setPage(0);
    apply();
  };

  const save = useMutation({
    mutationFn: async (rows: RosterRow[]) => (await examinationsApi.bulkSaveStudentTermAssessment(buildBulkPayload({
      academicYearId: yearId!, month, sessionClassId, classObjId, roster: rows, edits: editsRef.current, canEditPrincipal: canPrincipal,
    }))).data as { created?: number; updated?: number; error_count?: number; errors?: { student?: number; error?: string }[] },
    onSuccess: async (res) => {
      // The refetched roster is the new baseline, so the saved edits can go.
      // Rows the server rejected (it still answers 200) keep their edits.
      await queryClient.invalidateQueries({ queryKey: ['studentAssessments'] });
      const failed = new Set((res.errors ?? []).map((e) => e.student).filter(Boolean));
      setEdits((prev) => Object.fromEntries(Object.entries(prev).filter(([id]) => failed.has(Number(id)))));
      if (res.error_count) {
        toast.error(`${res.error_count} assessment(s) NOT saved. ${res.errors?.[0]?.error ?? ''}`);
      } else {
        toast.success(`Saved ${res.created ?? 0} new and ${res.updated ?? 0} updated assessment(s).`);
      }
    },
    onError: (error: any) => {
      if (!error?.response) toast.error('No connection. Check your internet and try again.');
      else toast.error(error.response?.data?.detail || error.response?.data?.error || 'Could not save assessments.');
    },
  });

  const goNext = () => {
    // Nothing changed on this page: just move on, no empty save.
    if (!visible.some((r) => changed.includes(r.student))) {
      if (!isLastPage) setPage((p) => p + 1);
      return;
    }
    save.mutate(visible, {
      onSuccess: (res) => {
        // Stay put if the server rejected a row, so the teacher can fix it.
        if (!res.error_count && !isLastPage) setPage((p) => p + 1);
      },
    });
  };

  if (classesLoading) return <Skeleton />;
  if (!year.current) return <EmptyState title="No academic session" message="Set a current academic year on the web app first." />;
  if (options.length === 0) return <EmptyState title="No classes" message="There are no classes to show." />;

  const editingRow = editing != null ? roster.find((r) => r.student === editing) ?? null : null;
  const loading = !!option && rosterQ.isLoading;
  const failed = !!option && !rosterQ.data && rosterQ.isError;

  const header = (
    <View>
      <Select label="Class" value={classId} options={options.map((o) => ({ value: o.id, label: o.label }))}
        onChange={(id) => switchTo(() => setClassId(id))} placeholder="Select a class" />
      <Select label="Month" value={month} options={monthOptions()} onChange={(m) => switchTo(() => setMonth(m))} />
      {roster.length > 0 ? <SearchBar value={search} onChangeText={setSearch} placeholder="Search by name or roll number..." /> : null}
    </View>
  );

  return (
    <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <AppList
        data={option && !loading && !failed ? visible : []}
        keyExtractor={(r) => String(r.student)}
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        refreshControl={refreshControl}
        ListHeaderComponent={header}
        ListEmptyComponent={
          !option ? <EmptyState title="Pick a class" message="Choose a class to rate its students." />
            : loading ? <Skeleton />
            : failed ? <ErrorState error={rosterQ.error} onRetry={() => rosterQ.refetch()} />
            : <EmptyState title="No students" message={search ? 'No students match your search.' : 'No students are enrolled in this class.'} />
        }
        renderItem={({ item }) => {
          const form = formFor(item);
          const rated = ratedCount(form);
          const isChanged = changed.includes(item.student);
          return (
            <RecordCard
              title={item.student_name}
              subtitle={`${item.roll_number ? `Roll ${item.roll_number}  ·  ` : ''}${rated}/${TOTAL_RATINGS} rated`}
              avatarName={item.student_name}
              status={isChanged ? { label: 'Unsaved', tone: 'warning' } : rated === TOTAL_RATINGS ? { label: 'Done', tone: 'success' } : undefined}
              accessibilityLabel={`${item.student_name}, ${rated} of ${TOTAL_RATINGS} rated`}
              onPress={() => setEditing(item.student)}
            />
          );
        }}
      />

      {roster.length > 0 ? (
        <View style={styles.footer}>
          {isSearching ? (
            <Button title={dirty ? `Save changes (${changed.length})` : 'No changes to save'} onPress={() => save.mutate(roster)}
              loading={save.isPending} disabled={!dirty} fullWidth size="lg" />
          ) : (
            <View style={styles.pager}>
              <Text style={styles.pagerLabel}>
                Students {page * PAGE_SIZE + 1}–{Math.min(roster.length, (page + 1) * PAGE_SIZE)} of {roster.length}
              </Text>
              <View style={styles.pagerButtons}>
                <View style={styles.pagerButton}>
                  <Button title="Previous" variant="outline" onPress={() => setPage((p) => Math.max(0, p - 1))}
                    disabled={page === 0 || save.isPending} fullWidth size="lg" />
                </View>
                <View style={styles.pagerButton}>
                  <Button title={isLastPage ? 'Save' : 'Save & Next'} onPress={goNext}
                    loading={save.isPending} disabled={isLastPage && !visible.some((r) => changed.includes(r.student))} fullWidth size="lg" />
                </View>
              </View>
            </View>
          )}
        </View>
      ) : null}

      <Modal visible={!!editingRow} animationType="slide" onRequestClose={() => setEditing(null)}>
        {editingRow ? (
          <Editor
            row={editingRow}
            form={formFor(editingRow)}
            canPrincipal={canPrincipal}
            onChange={(next) => setEdits((e) => ({ ...e, [editingRow.student]: next }))}
            onClose={() => setEditing(null)}
          />
        ) : null}
      </Modal>
    </KeyboardAvoidingView>
  );
}

function Editor({ row, form, canPrincipal, onChange, onClose }: {
  row: RosterRow; form: AssessmentForm; canPrincipal: boolean; onChange: (f: AssessmentForm) => void; onClose: () => void;
}) {
  const [drafting, setDrafting] = useState<RemarkType | null>(null);
  // Shown inline: this editor is a Modal, which would cover a toast from the app root.
  const [note, setNote] = useState<{ text: string; error: boolean } | null>(null);

  // The draft goes into the box for the teacher to edit; nothing is saved until Save changes.
  const suggest = async (type: RemarkType) => {
    setDrafting(type);
    setNote(null);
    try {
      const { remark, fallback } = (await examinationsApi.aiSuggestAssessmentRemark(buildRemarkRequest(form, type))).data ?? {};
      if (!remark) { setNote({ text: 'Rate at least one skill first.', error: false }); return; }
      onChange({ ...form, [type === 'teacher' ? 'teacher_remark' : 'principal_remark']: remark });
      setNote({ text: fallback ? 'Suggested text added (template, not AI). Review before saving.' : 'AI draft added. Review before saving.', error: false });
    } catch (e) {
      setNote({ text: saveFailureMessage(e, 'Could not get a suggestion. Please try again.'), error: true });
    } finally {
      setDrafting(null);
    }
  };
  const suggestButton = (type: RemarkType) => (
    <Button title="Suggest with AI" size="sm" variant="outline" onPress={() => suggest(type)}
      loading={drafting === type} disabled={!canSuggestRemark(form) || drafting !== null} />
  );

  return (
    <View style={styles.editor}>
      <View style={styles.editorHead}>
        <View style={{ flex: 1 }}>
          <Text style={styles.editorName} numberOfLines={1}>{row.student_name}</Text>
          <Text style={styles.sub}>{ratedCount(form)}/{TOTAL_RATINGS} rated</Text>
        </View>
        <Button title="Done" onPress={onClose} size="sm" />
      </View>
      <ScrollView contentContainerStyle={styles.editorBody} keyboardShouldPersistTaps="handled">
        <RatingGroups form={form} onChange={onChange} />
        {note ? <Text accessibilityLiveRegion="polite" style={[styles.note, note.error && styles.noteError]}>{note.text}</Text> : null}
        <View style={styles.remarkHead}>
          <Text style={styles.groupTitle}>Teacher remark</Text>
          {suggestButton('teacher')}
        </View>
        <TextInput style={styles.remark} multiline value={form.teacher_remark} placeholder="Remark about this student"
          placeholderTextColor={Colors.textTertiary} onChangeText={(t) => onChange({ ...form, teacher_remark: t })} />
        <View style={styles.remarkHead}>
          <Text style={styles.groupTitle}>Principal remark</Text>
          {canPrincipal ? suggestButton('principal') : null}
        </View>
        {canPrincipal ? (
          <TextInput style={styles.remark} multiline value={form.principal_remark} placeholder="Principal remark"
            placeholderTextColor={Colors.textTertiary} onChangeText={(t) => onChange({ ...form, principal_remark: t })} />
        ) : (
          <Text style={styles.readonly}>{form.principal_remark || 'No principal remark yet.'}</Text>
        )}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg, paddingBottom: 110 },
  row: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.sm, gap: Spacing.sm },
  who: { flex: 1 },
  name: { fontSize: FontSize.md, fontWeight: '500', color: Colors.text },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
  arrow: { fontSize: FontSize.xl, color: Colors.textTertiary },
  pager: { gap: Spacing.sm },
  pagerLabel: { textAlign: 'center', color: Colors.textSecondary, fontSize: 13 },
  pagerButtons: { flexDirection: 'row', gap: Spacing.sm },
  pagerButton: { flex: 1 },
  footer: { position: 'absolute', left: 0, right: 0, bottom: 0, padding: Spacing.lg, backgroundColor: Colors.surface, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: Colors.border },
  editor: { flex: 1, backgroundColor: Colors.background },
  editorHead: { flexDirection: 'row', alignItems: 'center', padding: Spacing.lg, paddingTop: Spacing.xxxl, backgroundColor: Colors.surface, gap: Spacing.md },
  editorName: { fontSize: FontSize.lg, fontWeight: '700', color: Colors.text },
  editorBody: { padding: Spacing.lg, paddingBottom: Spacing.xxxl },
  group: { marginBottom: Spacing.lg },
  groupTitle: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text, marginBottom: Spacing.sm },
  remark: { minHeight: 80, textAlignVertical: 'top', backgroundColor: Colors.surface, borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, padding: Spacing.md, fontSize: FontSize.sm, color: Colors.text, marginBottom: Spacing.lg },
  remarkHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  note: { fontSize: FontSize.sm, color: Colors.textSecondary, marginBottom: Spacing.sm },
  noteError: { color: Colors.error },
  readonly: { fontSize: FontSize.sm, color: Colors.textSecondary, marginBottom: Spacing.lg },
});
