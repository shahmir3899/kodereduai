import React, { useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, StyleSheet } from 'react-native';
import { useRouter, type Href } from 'expo-router';
import { useExamGroups, useGroupBulkRemove, useGroupPublishing } from '../../hooks/useExamGroups';
import { useRefreshControl } from '../../hooks/useRefreshControl';
import { useRefreshOnFocus } from '../../hooks/useRefreshOnFocus';
import {
  announceLabel, canAnnounce, groupProgress, marksCompleteLine, partialResultsText, progressText, progressTone, resultsReplyText, scheduleReplyText, weightText,
  type ExamGroupRow, type GroupExam,
} from '../../services/examGroups';
import type { ExamKind } from '../../services/examKind';
import { inventoryErrorMessage } from '../../services/inventory';
import { examinationsApi } from '../../services/api';
import { dateSheetFileName, dateSheetXlsxFileName } from '../../services/pdfDownloads';
import { shareReportFile } from '../../services/reportShare';
import { bulkDeleteDone, toggleId } from '../../services/examsAdmin';
import { usePdfShare } from '../../hooks/usePdfShare';
import Button from '../ui/Button';
import Card from '../ui/Card';
import QueryBoundary from '../ui/QueryBoundary';
import StatusPill from '../ui/StatusPill';
import { useToast } from '../ui/Toast';
import { confirm } from '../ui/confirm';
import BulkDeleteSheet from './BulkDeleteSheet';
import ExamPapersSheet from './ExamPapersSheet';
import MarksStatusLine from './MarksStatusLine';
import { Colors, FontSize, Spacing, GlyphSize } from '../../constants/colors';

interface Props {
  // Shown above the groups when this list is the Exams tab of the Exams screen.
  header?: React.ReactNode;
  // The manager's view: the server refuses every exam write for that role.
  readOnly?: boolean;
  // Tap a class inside a group to open that class exam (its Edit sheet on the Exams screen).
  onOpenExam?: (exam: GroupExam) => void;
  // Only the exams, or only the tests. Without it, both.
  kind?: ExamKind;
  // Shown under the groups: the ones for a single class. It then also says when there is nothing.
  footer?: React.ReactNode;
  onRefresh?: () => Promise<unknown>;
}

// Exam groups of the active year: edit the date sheet and publish the schedule or the results, for the
// whole group or one class. Port of the Exams page on the web. Writes are admin and principal only.
export default function ExamGroupsScreen({ header, readOnly = false, onOpenExam, kind, footer, onRefresh }: Props = {}) {
  const q = useExamGroups(kind);
  useRefreshOnFocus('examGroups');
  const toast = useToast();
  const remove = useGroupBulkRemove();
  const refreshControl = useRefreshControl(q.refetch, ...(onRefresh ? [onRefresh] : []));
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const [sheet, setSheet] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const bulkDelete = async () => {
    setError(null);
    try {
      const res = await remove.mutateAsync(picked);
      toast.success(bulkDeleteDone('group', res.data as { deleted_count?: number }, picked.length));
      setSheet(false); setSelecting(false); setPicked([]);
    } catch (e) { setError(inventoryErrorMessage(e, 'Could not delete the exam groups.')); }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content} refreshControl={refreshControl}>
      {header}
      {readOnly ? null : (q.data?.length ?? 0) > 0 ? (selecting ? (
        <View style={styles.pair}>
          <Button title="Cancel" size="sm" variant="outline" style={styles.half} onPress={() => { setSelecting(false); setPicked([]); }} />
          <Button title={`Delete selected (${picked.length})`} size="sm" variant="danger" style={styles.half} disabled={picked.length === 0} onPress={() => { setError(null); setSheet(true); }} />
        </View>
      ) : <Button title={kind === 'test' ? 'Select tests to delete' : 'Select exams to delete'} size="sm" variant="ghost" onPress={() => setSelecting(true)} />) : null}
      {footer && q.data?.length === 0 ? null : <QueryBoundary query={q} emptyTitle={kind === 'exam' ? 'No exams' : 'No exam groups'} emptyMessage="Create exams for several classes first; they are grouped together.">
        {(groups) => groups.map((g) => (
          <View key={g.id}>
            {selecting ? (
              <TouchableOpacity accessibilityRole="checkbox" accessibilityState={{ checked: picked.includes(g.id) }} onPress={() => setPicked((p) => toggleId(p, g.id))} style={styles.pickRow}>
                <Text style={styles.tick}>{picked.includes(g.id) ? '☑' : '☐'}</Text>
                <Text style={styles.pickText}>Select {g.name}</Text>
              </TouchableOpacity>
            ) : null}
            <GroupCard group={g} readOnly={readOnly} onOpenExam={onOpenExam} />
          </View>
        ))}
      </QueryBoundary>}
      {footer}
      <BulkDeleteSheet visible={sheet} kind="group" count={picked.length} busy={remove.isPending} error={error} onClose={() => setSheet(false)} onConfirm={bulkDelete} />
    </ScrollView>
  );
}

function GroupCard({ group, readOnly, onOpenExam }: { group: ExamGroupRow; readOnly: boolean; onOpenExam?: (exam: GroupExam) => void }) {
  const router = useRouter();
  const toast = useToast();
  const pub = useGroupPublishing();
  const pdf = usePdfShare();
  const [open, setOpen] = useState(false);
  const [xlsx, setXlsx] = useState(false);
  const [papers, setPapers] = useState(false);
  const exams = group.exams ?? [];
  const p = groupProgress(exams);
  const marksLine = marksCompleteLine(exams);
  const partial = partialResultsText(exams);
  const weight = weightText(group.exam_type_weight);

  const fail = (e: unknown, fallback: string) => toast.error(inventoryErrorMessage(e, fallback));

  const schedule = async (publishing: boolean) => {
    if (!(await confirm({
      title: publishing ? 'Publish the schedule?' : 'Hide the schedule?',
      message: publishing ? `Students, parents and teachers of every class in ${group.name} will see the dates and get a notification.` : 'The dates are hidden from students and parents again.',
      confirmLabel: publishing ? 'Publish' : 'Hide',
    }))) return;
    try {
      const r = await (publishing ? pub.publishSchedule : pub.unpublishSchedule).mutateAsync(group.id);
      toast.success(scheduleReplyText(r.data, publishing));
    } catch (e) { fail(e, 'Could not change the schedule.'); }
  };

  const results = async (announcing: boolean) => {
    if (!(await confirm({
      title: announcing ? 'Announce results?' : 'Withdraw results?',
      message: announcing
        ? 'Classes with every mark entered are announced and parents and students are notified. Classes still missing marks are skipped.'
        : 'Results and report cards are hidden from students and parents again.',
      confirmLabel: announcing ? 'Announce' : 'Withdraw', destructive: !announcing,
    }))) return;
    try {
      const r = await (announcing ? pub.announceResults : pub.unpublishResults).mutateAsync(group.id);
      const { text, partial } = resultsReplyText(r.data, announcing);
      if (partial) toast.show(text, 'info'); else toast.success(text);
    } catch (e) { fail(e, 'Could not change the results.'); }
  };

  const oneExam = async (exam: GroupExam, kind: 'pub' | 'unpub' | 'announce' | 'withdraw') => {
    // One tap here used to notify every parent of the class. Same questions as a single exam's card.
    const name = exam.class_name ?? 'this class';
    const ask = {
      pub: { title: 'Publish the dates?', message: `Students, parents and teachers of ${name} will see the exam dates and get a notification.`, confirmLabel: 'Publish' },
      unpub: { title: 'Hide the dates?', message: `The exam dates of ${name} are hidden from students and parents again.`, confirmLabel: 'Hide' },
      announce: { title: 'Announce results?', message: `Results of ${name} (all subjects) become visible to students and parents, who are notified.`, confirmLabel: 'Announce' },
      withdraw: { title: 'Withdraw results?', message: `Results and report cards of ${name} are hidden from students and parents again.`, confirmLabel: 'Withdraw', destructive: true },
    }[kind];
    if (!(await confirm(ask))) return;
    try {
      if (kind === 'pub') await pub.publishExamSchedule.mutateAsync(exam.id);
      else if (kind === 'unpub') await pub.unpublishExamSchedule.mutateAsync(exam.id);
      else if (kind === 'announce') await pub.announceExam.mutateAsync(exam.id);
      else await pub.unpublishExam.mutateAsync(exam.id);
      toast.success('Done.');
    } catch (e) { fail(e, 'Could not change this class.'); }
  };

  const busy = Object.values(pub).some((m) => m.isPending);

  return (
    <Card style={styles.card}>
      <Text style={styles.name}>{group.name}</Text>
      <Text style={styles.sub}>{[[group.exam_type_name, weight].filter(Boolean).join(' '), group.term_name, `${group.classes_count || exams.length} class${(group.classes_count || exams.length) === 1 ? '' : 'es'}`, group.start_date && group.end_date ? `${group.start_date} to ${group.end_date}` : null].filter(Boolean).join('  ·  ')}</Text>
      <View style={styles.pills}>
        <StatusPill label={progressText('Dates', p.schedule, 'published', 'not published')} tone={progressTone(p.schedule)} />
        <StatusPill label={progressText('Results', p.results, 'announced', 'not announced')} tone={progressTone(p.results)} />
      </View>
      {partial ? <Text style={styles.partial}>{partial}</Text> : null}
      {marksLine ? <Text style={[styles.marksLine, { color: marksLine.tone === 'success' ? Colors.success : Colors.warning }]}>{marksLine.text}</Text> : null}

      {readOnly ? null : <Button title="Edit date sheet" size="sm" variant="outline" onPress={() => router.push({ pathname: '/(admin)/date-sheet', params: { groupId: String(group.id) } } as unknown as Href)} />}
      <Button title="Papers" size="sm" variant="outline" style={{ marginTop: Spacing.sm }} onPress={() => setPapers(true)} />
      <Button title="Date sheet PDF" size="sm" variant="outline" loading={pdf.busy} disabled={pdf.busy}
        onPress={() => pdf.share(() => examinationsApi.downloadDateSheetPdf(group.id) as Promise<{ data: ArrayBuffer }>, dateSheetFileName(group.name))} />
      <Button title="Date sheet Excel" size="sm" variant="outline" loading={xlsx} disabled={xlsx}
        onPress={async () => {
          setXlsx(true);
          try { await shareReportFile(() => examinationsApi.downloadDateSheetXlsx(group.id) as Promise<{ data: ArrayBuffer }>, dateSheetXlsxFileName(group.name), 'xlsx'); }
          catch (e) { fail(e, 'Could not make the Excel file.'); }
          finally { setXlsx(false); }
        }} />
      {readOnly ? null : <>
        <View style={styles.pair}>
          <Button title={p.schedule.done > 0 && p.schedule.done < p.schedule.total ? 'Publish remaining dates' : 'Publish dates'} size="sm" style={styles.half} onPress={() => schedule(true)} disabled={busy || p.schedule.done === p.schedule.total} />
          <Button title="Hide dates" size="sm" variant="secondary" style={styles.half} onPress={() => schedule(false)} disabled={busy || p.schedule.done === 0} />
        </View>
        <Button title={announceLabel(exams)} size="sm" onPress={() => results(true)} disabled={busy || !exams.some(canAnnounce)} />
        <Button title="Withdraw results" size="sm" variant="danger" onPress={() => results(false)} disabled={busy || p.results.done === 0} />
      </>}
      <ExamPapersSheet groupId={group.id} groupName={group.name} visible={papers} onClose={() => setPapers(false)} />

      <TouchableOpacity accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => setOpen((o) => !o)} style={styles.toggle}>
        <Text style={styles.toggleText}>{open ? 'Hide classes' : `Classes (${exams.length})`}</Text>
      </TouchableOpacity>
      {open ? exams.map((e) => (
        <View key={e.id} style={styles.examRow}>
          <TouchableOpacity style={styles.who} disabled={!onOpenExam} accessibilityRole="button" accessibilityLabel={`Open ${e.class_name ?? 'class'} exam`} onPress={() => onOpenExam?.(e)}>
            <Text style={[styles.examName, onOpenExam ? { color: Colors.primary } : null]}>{e.class_name ?? 'Class'}{onOpenExam ? '  ›' : ''}</Text>
            <Text style={styles.sub}>{`${e.schedule_published_at ? 'Dates published' : 'Dates hidden'}  ·  ${e.status === 'PUBLISHED' ? 'Results announced' : 'Results not announced'}`}</Text>
          </TouchableOpacity>
          <MarksStatusLine exam={e} canList={!readOnly} />
          {readOnly ? null : <View style={styles.rowActions}>
            <Button title={e.schedule_published_at ? 'Hide' : 'Publish'} size="sm" variant="outline" disabled={busy} onPress={() => oneExam(e, e.schedule_published_at ? 'unpub' : 'pub')} />
            {e.status === 'PUBLISHED'
              ? <Button title="Withdraw" size="sm" variant="outline" disabled={busy} onPress={() => oneExam(e, 'withdraw')} />
              : <Button title="Announce" size="sm" variant="outline" disabled={busy || !canAnnounce(e)} onPress={() => oneExam(e, 'announce')} />}
          </View>}
        </View>
      )) : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg, paddingBottom: Spacing.xxxl, gap: Spacing.md },
  card: { gap: Spacing.sm },
  pickRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, minHeight: 44 },
  tick: { fontSize: GlyphSize.md, color: Colors.primary },
  pickText: { fontSize: FontSize.sm, color: Colors.text },
  name: { fontSize: FontSize.lg, fontWeight: '700', color: Colors.text },
  sub: { fontSize: FontSize.sm, color: Colors.textSecondary },
  pills: { gap: Spacing.xs, alignItems: 'flex-start' },
  partial: { fontSize: FontSize.sm, color: Colors.warning, backgroundColor: Colors.warningLight, padding: Spacing.sm, borderRadius: 8 },
  marksLine: { fontSize: FontSize.sm },
  pair: { flexDirection: 'row', gap: Spacing.sm },
  half: { flex: 1 },
  toggle: { minHeight: 44, justifyContent: 'center' },
  toggleText: { color: Colors.primary, fontWeight: '600', fontSize: FontSize.sm },
  examRow: { borderTopWidth: 1, borderTopColor: Colors.borderLight, paddingTop: Spacing.sm, gap: Spacing.xs },
  who: { flex: 1 },
  examName: { fontSize: FontSize.md, fontWeight: '600', color: Colors.text },
  rowActions: { flexDirection: 'row', gap: Spacing.sm },
});
