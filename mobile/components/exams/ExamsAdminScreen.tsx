import React, { useMemo, useState } from 'react';
import { View, Text, ActivityIndicator, StyleSheet, type RefreshControlProps } from 'react-native';
import { useRouter, type Href } from 'expo-router';
import { useAcademicYear, useAttendanceClassOptions } from '../../hooks/useAcademicYear';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import { listOf } from '../../services/academicYear';
import { examinationsApi } from '../../services/api';
import { useExamActions, useExamsPaged, useExamTypeList, useTermList } from '../../hooks/useExamsAdmin';
import { useGroupPublishing } from '../../hooks/useExamGroups';
import { useRefreshControl } from '../../hooks/useRefreshControl';
import { useRefreshOnFocus } from '../../hooks/useRefreshOnFocus';
import { splitSectionId } from '../../services/attendanceEntry';
import {
  bulkDeleteDone, datesPill, toggleId, buildExamPayload, emptyExamForm, EDITABLE_STATUSES, EXAM_FILTERS, examShortcutParams, examToForm, isRemoved, marksProgress,
  populateText, reactivatePayload, resultsPill, testActions, validateExam, workingStatusText,
  type ExamForm, type ExamRow,
} from '../../services/examsAdmin';
import { kindOptions, type ExamKind } from '../../services/examKind';
import { inventoryErrorMessage } from '../../services/inventory';
import SegmentedTabs from '../ui/SegmentedTabs';
import Select from '../ui/Select';
import Input from '../ui/Input';
import DateField from '../ui/DateField';
import Button from '../ui/Button';
import Skeleton from '../ui/Skeleton';
import ErrorState from '../ui/ErrorState';
import EmptyState from '../ui/EmptyState';
import { useToast } from '../ui/Toast';
import { confirm } from '../ui/confirm';
import FormSheet from '../inventory/FormSheet';
import ExamSubjectsEditor from './ExamSubjectsEditor';
import BulkDeleteSheet from './BulkDeleteSheet';
import ExamGroupsScreen from './ExamGroupsScreen';
import MarksStatusLine from './MarksStatusLine';
import StatusPill from '../ui/StatusPill';
import { Colors, FontSize, Spacing, BorderRadius, GlyphSize } from '../../constants/colors';
import AppList from '../ui/AppList';
import RecordCard from '../ui/RecordCard';
import { day, dayTime } from '../../services/dates';


interface SubjectLine { id: number; subject_name: string; exam_date?: string | null; total_marks?: number | string | null; passing_marks?: number | string | null }

// One exam's subjects with date and marks, for the read-only view.
function SubjectLines({ examId }: { examId: number }) {
  const q = useScopedQuery('examSubjects', ['lines', examId], async () =>
    listOf<SubjectLine>((await examinationsApi.getExamSubjects({ exam: examId, page_size: 9999 })).data));
  if (q.isLoading) return <Text style={styles.sub}>Loading…</Text>;
  if (q.isError) return <Text style={styles.sub}>Could not load the subjects.</Text>;
  const rows = [...(q.data ?? [])].sort((a, b) => (a.exam_date ?? '9999').localeCompare(b.exam_date ?? '9999'));
  if (rows.length === 0) return <Text style={styles.sub}>No subjects on this exam yet.</Text>;
  return (
    <View style={styles.lines}>
      {rows.map((s) => (
        <View key={s.id} style={styles.line}>
          <Text style={styles.lineName} numberOfLines={1}>{s.subject_name}</Text>
          <Text style={styles.sub}>{[s.exam_date || 'No date', s.total_marks != null ? `${Number(s.total_marks)} marks` : '', s.passing_marks != null ? `pass ${Number(s.passing_marks)}` : ''].filter(Boolean).join('  ·  ')}</Text>
        </View>
      ))}
    </View>
  );
}

// Exams and tests, by their exam type and as the web splits them: each lists the ones for several classes
// (one card per exam), then the ones for one class. The third view is every class exam as a flat list for
// search and bulk delete.
type View3 = 'groups' | 'tests' | 'all';
const VIEWS: Array<{ value: View3; label: string }> = [
  { value: 'groups', label: 'Exams' }, { value: 'tests', label: 'Tests' }, { value: 'all', label: 'All class exams' },
];

// Exams for the active academic year. Opens on the exam groups (dates and results publishing, Papers),
// then tests with their own publish and announce actions, then every class exam. Writes are admin and
// principal only. `readOnly` is the manager's view: the server refuses every exam write for that role,
// so the lists show details and offer no action.
export default function ExamsAdminScreen({ readOnly = false }: { readOnly?: boolean }) {
  const [open, setOpen] = useState<number | null>(null);
  const router = useRouter();
  const toast = useToast();
  const actions = useExamActions();
  const pub = useGroupPublishing();
  const { current: year } = useAcademicYear();
  const [view, setView] = useState<View3>('groups');
  const [status, setStatus] = useState('');
  const kind = view === 'all' ? undefined : view === 'tests' ? 'test' : 'exam';
  const query = useExamsPaged(status, kind);
  useRefreshOnFocus('examsAdmin');
  const types = useExamTypeList();
  const terms = useTermList();
  const sections = useAttendanceClassOptions().options;
  const [classOption, setClassOption] = useState<number | null>(null); // the new exam's class as picked
  const pickClass = (id: number) => {
    const o = sections.find((x) => x.id === id);
    setClassOption(id);
    setForm((f) => ({ ...f, classObj: o ? o.classObj ?? o.id : null, sessionClass: splitSectionId(o, sections) }));
  };
  const refreshControl = useRefreshControl(query.refetch) as React.ReactElement<RefreshControlProps>;
  const rows = useMemo(() => query.data?.pages.flatMap((p) => p.results) ?? [], [query.data]);

  const [editing, setEditing] = useState<ExamRow | 'new' | null>(null);
  const [form, setForm] = useState<ExamForm>(emptyExamForm());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Select mode: tick exams, then delete them together (admin and principal; the web has the same).
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkError, setBulkError] = useState<string | null>(null);
  const set = <K extends keyof ExamForm>(k: K, v: ExamForm[K]) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    const problem = validateExam(form);
    if (problem) return setError(problem);
    if (!year) return setError('There is no active academic year.');
    setError(null);
    try {
      const creating = editing === 'new';
      const payload = buildExamPayload(form, year.id, creating);
      if (creating) {
        const res = await actions.create.mutateAsync(payload);
        const id = (res.data as { id?: number })?.id;
        if (id) {
          // Same step the web takes after creating: copy the class's subjects onto the exam.
          const pop = await actions.populate.mutateAsync(id);
          toast.success(populateText(pop.data as { added_count?: number; total_count?: number }));
        } else toast.success('Exam created.');
      } else {
        await actions.update.mutateAsync({ id: (editing as ExamRow).id, data: payload });
        toast.success('Exam saved.');
      }
      setEditing(null);
    } catch (e) {
      setError(inventoryErrorMessage(e));
    }
  };

  const sync = async (e: ExamRow) => {
    setBusy(true);
    try {
      const res = await actions.populate.mutateAsync(e.id);
      toast.success(populateText(res.data as { added_count?: number; total_count?: number }));
    } catch (err) {
      toast.error(inventoryErrorMessage(err, 'Could not sync subjects.'));
    } finally {
      setBusy(false);
    }
  };

  // A removed exam comes back as it was; nothing about it was erased.
  const reactivate = async (e: ExamRow) => {
    try {
      await actions.update.mutateAsync({ id: e.id, data: reactivatePayload() });
      toast.success(`${e.name} is active again.`);
      setEditing(null);
    } catch (err) {
      toast.error(inventoryErrorMessage(err, 'Could not reactivate the exam.'));
    }
  };

  // Marks entry and Results open with this exam already chosen.
  const openShortcut = (e: ExamRow, route: '/(admin)/marks-entry' | '/(admin)/results') => {
    const params = examShortcutParams(e, sections);
    if (!params) { toast.error('This exam\'s class has no section to open.'); return; }
    setEditing(null);
    // These tabs stay open: `at` makes a second tap count as a new request.
    router.push({ pathname: route, params: { ...params, at: String(Date.now()) } } as unknown as Href);
  };

  const remove = async (e: ExamRow) => {
    if (!(await confirm({ title: 'Delete this exam?', message: `${e.name} (${e.class_name ?? 'class'}). An exam that already has marks cannot be deleted.`, confirmLabel: 'Delete', destructive: true }))) return;
    try {
      await actions.remove.mutateAsync(e.id);
      toast.success('Exam deleted.');
      setEditing(null);
    } catch (err) {
      toast.error(inventoryErrorMessage(err, 'Could not delete the exam.'));
    }
  };

  const bulkDelete = async () => {
    setBulkError(null);
    try {
      const res = await actions.bulkRemove.mutateAsync(picked);
      toast.success(bulkDeleteDone('exam', res.data as { deleted_count?: number }, picked.length));
      setBulkOpen(false); setSelecting(false); setPicked([]);
    } catch (err) { setBulkError(inventoryErrorMessage(err, 'Could not delete the exams.')); }
  };

  // One test's own publishing, as on the web's Tests tab (a group's classes are done on its card).
  const testAction = async (e: ExamRow, kind: 'pub' | 'unpub' | 'announce' | 'withdraw') => {
    const ask = {
      pub: { title: 'Publish the dates?', message: `Students, parents and teachers of ${e.class_name ?? 'this class'} will see the dates of ${e.name}.`, confirmLabel: 'Publish' },
      unpub: { title: 'Hide the dates?', message: 'The dates are hidden from students and parents again.', confirmLabel: 'Hide' },
      announce: { title: 'Announce results?', message: `Results of ${e.name} become visible to students and parents, who are notified.`, confirmLabel: 'Announce' },
      withdraw: { title: 'Withdraw results?', message: 'These results and report cards are hidden from students and parents again.', confirmLabel: 'Withdraw', destructive: true },
    }[kind];
    if (!(await confirm(ask))) return;
    try {
      if (kind === 'pub') await pub.publishExamSchedule.mutateAsync(e.id);
      else if (kind === 'unpub') await pub.unpublishExamSchedule.mutateAsync(e.id);
      else if (kind === 'announce') await pub.announceExam.mutateAsync(e.id);
      else await pub.unpublishExam.mutateAsync(e.id);
      toast.success(kind === 'pub' ? 'Dates published.' : kind === 'unpub' ? 'Dates hidden.' : kind === 'announce' ? 'Results announced.' : 'Results withdrawn.');
    } catch (err) { toast.error(inventoryErrorMessage(err, 'Could not change this.')); }
  };
  const pubBusy = Object.values(pub).some((m) => m.isPending);

  const openExam = (e: ExamRow) => { setForm(examToForm(e)); setError(null); setEditing(e); };

  const openWizard = (k: ExamKind) => router.push({ pathname: '/(admin)/exam-wizard', params: { kind: k } } as unknown as Href);

  const header = (
    <View>
      <SegmentedTabs tabs={VIEWS} value={view} onChange={(v) => { setView(v as View3); setStatus(''); setSelecting(false); setPicked([]); }} />
      {view !== 'all' ? null : <SegmentedTabs tabs={EXAM_FILTERS} value={status} onChange={setStatus} scrollable />}
      {readOnly ? null : <>
        {view === 'tests'
          ? <View style={styles.selectBar}>
              <Button title="+ Test, one class" size="sm" style={styles.half} onPress={() => router.push('/(admin)/bulk-tests' as Href)} />
              <Button title="+ Test, several classes" size="sm" variant="outline" style={styles.half} onPress={() => openWizard('test')} />
            </View>
          : <Button title="+ New exam for all classes" size="sm" onPress={() => openWizard('exam')} />}
        {view === 'all' ? <>
          <View style={{ height: Spacing.sm }} />
          <Button title="+ One exam for one class" size="sm" variant="outline" onPress={() => { setForm(emptyExamForm()); setClassOption(null); setError(null); setEditing('new'); }} />
          <View style={{ height: Spacing.sm }} />
          {selecting ? (
            <View style={styles.selectBar}>
              <Button title="Cancel" size="sm" variant="outline" onPress={() => { setSelecting(false); setPicked([]); }} />
              <Button title={`Delete selected (${picked.length})`} size="sm" variant="danger" disabled={picked.length === 0} onPress={() => { setBulkError(null); setBulkOpen(true); }} />
            </View>
          ) : <Button title="Select exams to delete" size="sm" variant="ghost" onPress={() => setSelecting(true)} />}
        </> : null}
        <View style={{ height: Spacing.sm }} />
      </>}
    </View>
  );

  const existing = editing && editing !== 'new' ? editing : null;
  const existingIsTest = !!existing?.is_test;
  const existingIsSingle = !!existing && existing.exam_group == null; // one class: its dates are edited here

  const renderExam = (e: ExamRow) => {
    const isSingle = view !== 'all'; // a card of its own, so it is published from here
    const t = testActions(e);
    const working = workingStatusText(e);
    const dates = datesPill(e);
    return (
      <RecordCard
        icon="school-outline"
        title={e.name}
        subtitle={[e.class_name, e.exam_type_name, e.start_date ? `${day(e.start_date) || e.start_date}${e.end_date && e.end_date !== e.start_date ? ` to ${day(e.end_date) || e.end_date}` : ''}` : ''].filter(Boolean).join('  ·  ') || undefined}
        meta={[marksProgress(e), working].filter(Boolean).join('  ·  ') || undefined}
        status={isRemoved(e) ? { label: 'Removed', tone: 'neutral' } : resultsPill(e)}
        selected={selecting ? picked.includes(e.id) : undefined}
        onPress={() => { if (readOnly) setOpen(open === e.id ? null : e.id); else if (selecting) setPicked((p) => toggleId(p, e.id)); else openExam(e); }}
        footer={
          <View style={styles.footer}>
            {isRemoved(e) ? null : <View style={styles.pillRow}><StatusPill label={dates.label} tone={dates.tone} /></View>}
            {isSingle && t.noSubjects ? <Text style={styles.warn}>No subjects, so marks entry will not work. Open it to add subjects.</Text> : null}
            {isSingle && !readOnly && !selecting && t.schedule ? (
              <View style={styles.selectBar}>
                <Button title={t.schedule === 'hide' ? 'Hide dates' : 'Publish dates'} size="sm" variant="outline" style={styles.half} disabled={pubBusy}
                  onPress={() => testAction(e, t.schedule === 'hide' ? 'unpub' : 'pub')} />
                {t.results === 'withdraw'
                  ? <Button title="Withdraw results" size="sm" variant="outline" style={styles.half} disabled={pubBusy} onPress={() => testAction(e, 'withdraw')} />
                  : <Button title="Announce results" size="sm" style={styles.half} disabled={pubBusy || !t.canAnnounce} onPress={() => testAction(e, 'announce')} />}
              </View>
            ) : null}
            {isSingle && !selecting && !isRemoved(e) && !t.noSubjects ? <MarksStatusLine exam={e} canList={!readOnly} /> : null}
            {readOnly && open === e.id ? <SubjectLines examId={e.id} /> : null}
          </View>
        }
      />
    );
  };

  if (!year) return <EmptyState title="No academic year" message="Create or activate an academic year on the web first." />;

  let body: React.ReactNode;
  if (view !== 'all') {
    // Tests are mostly for one class, so that part always shows; for exams only when there are some.
    const singles = view === 'tests' || rows.length > 0 || status ? (
      <View>
        <Text style={styles.heading}>One class</Text>
        <SegmentedTabs tabs={EXAM_FILTERS} value={status} onChange={setStatus} scrollable />
        {query.isLoading ? <Skeleton />
          : query.isError && !query.data ? <ErrorState error={query.error} onRetry={() => query.refetch()} />
          : rows.length === 0 ? <EmptyState title={view === 'tests' ? 'No tests for one class' : 'No exams for one class'} message={status ? 'Nothing matches this filter.' : 'Create one with the buttons above.'} />
          : rows.map((e) => <React.Fragment key={e.id}>{renderExam(e)}</React.Fragment>)}
        {query.hasNextPage ? <Button title="Show more" size="sm" variant="outline" loading={query.isFetchingNextPage} onPress={() => query.fetchNextPage()} /> : null}
      </View>
    ) : undefined;
    body = <ExamGroupsScreen key={view} kind={kind} header={header} footer={singles} onRefresh={query.refetch} readOnly={readOnly} onOpenExam={readOnly ? undefined : (g) => openExam(g as unknown as ExamRow)} />;
  } else if (query.isLoading) {
    body = <View style={styles.content}>{header}<Skeleton /></View>;
  } else if (query.isError && !query.data) {
    body = <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  } else {
    body = (
      <AppList
        contentContainerStyle={styles.content}
        data={rows}
        keyExtractor={(e) => String(e.id)}
        refreshControl={refreshControl}
        ListHeaderComponent={header}
        onEndReached={() => query.hasNextPage && !query.isFetchingNextPage && query.fetchNextPage()}
        onEndReachedThreshold={0.5}
        ListEmptyComponent={status === 'REMOVED' ? <EmptyState title="No removed exams" message="What you delete appears here, and can be brought back." />
          : <EmptyState title="No exams" message="Create the first exam for this academic year." />}
        ListFooterComponent={query.isFetchingNextPage ? <ActivityIndicator color={Colors.primary} style={{ margin: Spacing.lg }} /> : null}
        renderItem={({ item }) => renderExam(item)}
      />
    );
  }

  return (
    <View style={styles.container}>
      {body}

      {readOnly ? null : <FormSheet visible={editing !== null} title={existing ? (existingIsTest ? 'Edit test' : 'Edit exam') : 'New exam'} onClose={() => setEditing(null)} onSubmit={save}
        submitLabel="Save" busy={actions.create.isPending || actions.update.isPending || actions.populate.isPending} error={error}>
        <Input label="Name" value={form.name} onChangeText={(v) => set('name', v)} />
        <Select label="Exam type" value={form.examType} onChange={(v) => set('examType', v)} placeholder="Choose a type"
          options={kindOptions(types.data ?? [])} />
        {existing ? <Text style={styles.sub}>Class: {existing.class_name}</Text> : (
          <Select label="Class" searchable value={classOption} onChange={(v) => pickClass(Number(v))} placeholder="Choose a class"
            options={sections.map((c) => ({ value: c.id, label: c.label }))} />
        )}
        <Select label="Term (optional)" value={form.term} onChange={(v) => set('term', v)} placeholder="No term"
          options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
        <DateField label="Start date" value={form.start} onChange={(v) => set('start', v)} />
        <DateField label="End date" value={form.end} onChange={(v) => set('end', v)} />
        {/* Results are announced only with Announce results (marks check, notifications); the server
            refuses PUBLISHED through an edit, so the choice is not offered and an announced exam is locked. */}
        {form.status === 'PUBLISHED'
          ? <Text style={styles.locked}>Results announced. To change this, use Withdraw results{existingIsSingle ? ' on its own card' : ' on the exam card'}.</Text>
          : <Select label="Status" value={form.status} onChange={(v) => set('status', v)} options={EDITABLE_STATUSES.map((s) => ({ value: s.value, label: s.label }))} />}
        <Input label="Failed subjects that fail the exam" value={form.failThreshold} onChangeText={(v) => set('failThreshold', v)} keyboardType="number-pad" />
        {existing && !isRemoved(existing) ? <Button title="Enter marks" variant="outline" size="sm" onPress={() => openShortcut(existing, '/(admin)/marks-entry')} /> : null}
        {existing && !isRemoved(existing) ? <Button title="View results" variant="outline" size="sm" onPress={() => openShortcut(existing, '/(admin)/results')} /> : null}
        {existing && !isRemoved(existing) ? (
          <ExamSubjectsEditor examId={existing.id} classObj={existing.class_obj} sessionClass={existing.session_class}
            withDates={existingIsSingle}
            onPeriod={existingIsSingle ? async (p) => {
              await actions.update.mutateAsync({ id: existing.id, data: p });
              setForm((f) => ({ ...f, start: p.start_date, end: p.end_date }));
            } : undefined} />
        ) : null}
        {existing && !isRemoved(existing) ? <Button title="Sync subjects from the class" variant="outline" size="sm" onPress={() => sync(existing)} loading={busy} disabled={busy} /> : null}
        {existing && !isRemoved(existing) ? <Button title={existingIsTest ? 'Delete test' : 'Delete exam'} variant="danger" size="sm" onPress={() => remove(existing)} /> : null}
        {existing && isRemoved(existing) ? <Button title={existingIsTest ? 'Reactivate test' : 'Reactivate exam'} size="sm" onPress={() => reactivate(existing)} loading={actions.update.isPending} /> : null}
        <View style={styles.selectBar}>
          <Button title="Exam types" size="sm" variant="ghost" onPress={() => { setEditing(null); router.push('/(admin)/exam-types' as Href); }} />
          <Button title="Grade scale" size="sm" variant="ghost" onPress={() => { setEditing(null); router.push('/(admin)/grade-scale' as Href); }} />
        </View>
      </FormSheet>}
      {readOnly ? null : <BulkDeleteSheet visible={bulkOpen} kind="exam" count={picked.length} busy={actions.bulkRemove.isPending} error={bulkError} onClose={() => setBulkOpen(false)} onConfirm={bulkDelete} />}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg, paddingBottom: Spacing.xxxl },
  selectBar: { flexDirection: 'row', gap: Spacing.sm, justifyContent: 'space-between' },
  lines: { marginTop: Spacing.sm, gap: 6 },
  line: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: Colors.border, paddingTop: 6 },
  lineName: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  sub: { fontSize: FontSize.sm, color: Colors.textSecondary, marginTop: 2 },
  footer: { gap: Spacing.xs, marginTop: Spacing.xs },
  pillRow: { flexDirection: 'row' },
  half: { flex: 1 },
  heading: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text, marginBottom: Spacing.sm },
  warn: { fontSize: FontSize.sm, color: Colors.warning },
  locked: { fontSize: FontSize.sm, color: Colors.success, marginVertical: Spacing.sm },
});
