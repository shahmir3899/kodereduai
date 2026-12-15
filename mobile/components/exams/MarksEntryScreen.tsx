import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { parseShortcut } from '../../services/examsAdmin';
import {
  View, Text, FlatList, ScrollView, TextInput, Switch, TouchableOpacity, KeyboardAvoidingView, Platform, StyleSheet,
} from 'react-native';
import { useLocalSearchParams, useNavigation } from 'expo-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { examinationsApi, studentsApi } from '../../services/api';
import { listOf } from '../../services/academicYear';
import {
  buildMarkRows, buildMarksPayload, changedRows, describeRejected, examsForSection, inferSubjectId, isDirty, resultOf,
  rosterParams, setAbsent, setMarks, setRemarks, summarize, validateRows,
  type ExamLite, type ExamSubjectLite, type MarkRow, type RosterStudent, type SavedMark,
} from '../../services/marksEntry';
import {
  keepQuestionMarks, losingMessage, questionHint, questionMarksPayload, questionState, rowsLosingQuestionMarks,
  savedByQuestion, savedByTotal, setQuestionMark, unsavedQuestionRows, type MarkingScheme,
} from '../../services/questionMarks';
import type { ClassOption } from '../../services/attendanceEntry';
import { examShortcutParams } from '../../services/examsAdmin';
import { day } from '../../services/dates';
import ExamResultsBar from './ExamResultsBar';
import { useAttendanceClassOptions } from '../../hooks/useAcademicYear';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import { kindOptions } from '../../services/examKind';
import { fetchActiveExamTypes } from '../../hooks/useExamsAdmin';
import { refreshAfterMarks } from '../../hooks/useExamGroups';
import Select from '../ui/Select';
import Button from '../ui/Button';
import Skeleton from '../ui/Skeleton';
import ErrorState from '../ui/ErrorState';
import EmptyState from '../ui/EmptyState';
import { shortList, useToast } from '../ui/Toast';
import { confirm } from '../ui/confirm';
import SegmentedTabs from '../ui/SegmentedTabs';
import QuestionMarksCard from './QuestionMarksCard';
import ScopeBadge from '../teacher/ScopeBadge';
import { useTeacherScope } from '../../hooks/useTeacher';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

interface SaveResult { created?: number; updated?: number; errors?: Array<{ student_id?: number; error?: string }> }

interface Props {
  // Teachers pass the sections they are assigned to; admins leave it out and get every class.
  classOptions?: ClassOption[];
}

// Same flow as the web's Marks Entry page: class, exam type, exam, subject, then a marks grid
// saved in one request; or, for a subject with a marking scheme, one student's questions at a time, saved as you move on.
// Needs a connection to save (no offline writes).
export default function MarksEntryScreen({ classOptions }: Props) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const scope = useTeacherScope();
  const navigation = useNavigation();
  const { year, options, isLoading: classesLoading } = useAttendanceClassOptions(classOptions, { lockToCurrent: false });
  const yearId = year.current?.id ?? null;

  const [classId, setClassId] = useState<number | null>(null);
  const [typeId, setTypeId] = useState<number | null>(null);
  const [examId, setExamId] = useState<number | null>(null);
  const [subjectId, setSubjectId] = useState<number | null>(null);
  const [rows, setRows] = useState<MarkRow[]>([]);
  const [baseline, setBaseline] = useState<MarkRow[]>([]);
  const [openRemarks, setOpenRemarks] = useState<Set<number>>(new Set());
  const [totalOnly, setTotalOnly] = useState(false);
  const [typingId, setTypingId] = useState<number | null>(null);
  const [studentIndex, setStudentIndex] = useState(0);
  const scroller = useRef<ScrollView>(null);
  const cardTop = useRef(0);
  const subjectIdRef = useRef<number | null>(null);
  subjectIdRef.current = subjectId;
  const rowsRef = useRef<MarkRow[]>([]);
  const baselineRef = useRef<MarkRow[]>([]);
  const appliedKey = useRef('');
  rowsRef.current = rows;
  baselineRef.current = baseline;

  // Opened from an exam (Exams or the teacher's Home, Enter marks): start on that class, type and exam. The tab stays
  // open, so each tap carries its own `at`; a link with the exam alone has its class and type looked up.
  const params = useLocalSearchParams<{ class?: string; exam?: string; type?: string; at?: string }>();
  const shortcutKey = params.exam ? `${params.exam}|${params.at ?? ''}` : '';
  const given = parseShortcut(params);
  const linkedQ = useScopedQuery('exams', ['one', given.examId], async () =>
    (await examinationsApi.getExam(given.examId!)).data as ExamLite & { exam_type: number },
  { enabled: given.examId != null && given.classId == null });
  const linked = given.classId == null && linkedQ.data
    ? examShortcutParams({ ...linkedQ.data, session_class: linkedQ.data.session_class ?? null }, options) : null;
  const shortcut = linked ? parseShortcut(linked) : given;
  const shortcutApplied = useRef('');
  useEffect(() => {
    if (!shortcutKey || shortcutApplied.current === shortcutKey || options.length === 0 || shortcut.classId == null) return;
    if (!options.some((o) => o.id === shortcut.classId)) return;
    shortcutApplied.current = shortcutKey;
    discardOk().then((ok) => {
      if (!ok) return;
      reset('class');
      setClassId(shortcut.classId);
      setTypeId(shortcut.typeId);
      setExamId(shortcut.examId);
    });
  }, [shortcutKey, options, shortcut.classId, shortcut.typeId, shortcut.examId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Another session chosen in the header has other classes and exams.
  const shownYear = useRef(yearId);
  useEffect(() => {
    if (shownYear.current === yearId) return;
    const first = shownYear.current == null;
    shownYear.current = yearId;
    if (first) return;
    reset('class');
    setClassId(null);
  }, [yearId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Teachers get their first section pre-selected, as on the web.
  useEffect(() => {
    if (classOptions && classOptions.length > 0 && classId == null) setClassId(classOptions[0].id);
  }, [classOptions, classId]);

  const option = options.find((o) => o.id === classId) ?? null;
  const masterClassId = option ? (option.classObj ?? option.id) : null;

  const types = useScopedQuery('examTypes', [], fetchActiveExamTypes, { staleTime: 5 * 60_000 });

  const examsQ = useScopedQuery('marksExams', [yearId, masterClassId, typeId], async () =>
    listOf<ExamLite>((await examinationsApi.getExams({
      academic_year: yearId || undefined, class_obj: masterClassId || undefined, exam_type: typeId || undefined, include_marks_status: true, page_size: 9999,
    })).data),
  { enabled: !!typeId && !!masterClassId, staleTime: 60_000 });
  const exams = useMemo(
    () => examsForSection(examsQ.data ?? [], option?.id ?? null, !!option?.isSession),
    [examsQ.data, option],
  );
  const exam = exams.find((e) => e.id === examId) ?? null;

  const subjectsQ = useScopedQuery('examSubjects', [examId], async () =>
    listOf<ExamSubjectLite>((await examinationsApi.getExamSubjects({ exam: examId, page_size: 9999 })).data),
  { enabled: !!examId });
  const subjects = subjectsQ.data ?? [];
  const subject = subjects.find((s) => s.id === subjectId) ?? null;
  const total = Number(subject?.total_marks ?? 0);
  const passing = Number(subject?.passing_marks ?? 0);

  // A one-subject exam preselects its subject; otherwise try the subject named in the exam title.
  useEffect(() => {
    if (!examId || subjectId != null || subjects.length === 0) return;
    const inferred = inferSubjectId(exam?.name, subjects);
    if (inferred) setSubjectId(inferred);
  }, [examId, subjectId, subjects, exam?.name]);

  // Fresh on every open: marks must not come from a minute-old cache.
  const savedQ = useScopedQuery('examMarks', [subjectId], async () =>
    listOf<SavedMark>((await examinationsApi.getMarks({ exam_subject: subjectId, page_size: 9999 })).data),
  { enabled: !!subjectId, staleTime: 0 });

  // Teachers (classOptions given) ask for the subject's own list: the students list shows a subject teacher nobody.
  const rosterQ = useScopedQuery('marksRoster', [examId, classOptions ? subjectId : null], async () =>
    listOf<RosterStudent>((await (classOptions ? examinationsApi.getMarksRoster(subjectId!) : studentsApi.getStudents(rosterParams(exam!)))).data),
  { enabled: !!exam && !!subjectId, staleTime: 0 });

  // Marks by question: open once the subject's questions add up to its total.
  const hasScheme = !!subject?.has_marking_scheme;
  const schemeQ = useScopedQuery('markingScheme', [subjectId], async () =>
    (await examinationsApi.getMarkingScheme(subjectId!)).data as MarkingScheme,
  { enabled: !!subjectId && hasScheme, staleTime: 0 });
  const scheme = hasScheme ? schemeQ.data : undefined;
  const questions = scheme?.rows ?? [];
  const byQuestion = !!scheme?.ready && !totalOnly;

  // Build the grid once per subject, and again when fresher data arrives, but never over marks
  // the user has already typed.
  const key = `${subjectId}`;
  useEffect(() => {
    if (!subjectId || !savedQ.data || !rosterQ.data) return;
    if (appliedKey.current === key && isDirty(rowsRef.current, baselineRef.current)) return;
    const next = buildMarkRows(rosterQ.data, savedQ.data);
    appliedKey.current = key;
    setRows(next);
    setBaseline(next);
  }, [key, subjectId, savedQ.data, rosterQ.data]);

  const dirty = isDirty(rows, baseline);
  const savedRow = useMemo(() => new Map(baseline.map((r) => [r.studentId, r])), [baseline]);
  const errors = useMemo(() => validateRows(rows, total), [rows, total]);
  const errorCount = Object.keys(errors).length;
  const stats = useMemo(() => summarize(rows, passing), [rows, passing]);

  const discardOk = useCallback(async () => {
    if (!isDirty(rowsRef.current, baselineRef.current)) return true;
    return confirm({ title: 'Discard changes?', message: 'You have marks that are not saved.', confirmLabel: 'Discard', destructive: true });
  }, []);

  // Back button / swipe with unsaved marks.
  useEffect(() => {
    return navigation.addListener('beforeRemove', (e) => {
      if (!isDirty(rowsRef.current, baselineRef.current)) return;
      e.preventDefault();
      confirm({ title: 'Leave without saving?', message: 'Your marks will be lost.', confirmLabel: 'Leave', destructive: true })
        .then((ok) => ok && navigation.dispatch(e.data.action));
    });
  }, [navigation]);

  const reset = (from: 'class' | 'type' | 'exam' | 'subject') => {
    if (from === 'class' || from === 'type') setExamId(null);
    if (from !== 'subject') setSubjectId(null);
    setRows([]);
    setBaseline([]);
    setOpenRemarks(new Set());
    setTotalOnly(false);
    setStudentIndex(0);
    appliedKey.current = '';
  };
  const pick = async (from: 'class' | 'type' | 'exam' | 'subject', id: number) => {
    if (!(await discardOk())) return;
    reset(from);
    if (from === 'class') setClassId(id);
    else if (from === 'type') setTypeId(id);
    else if (from === 'exam') setExamId(id);
    else setSubjectId(id);
  };

  // What the server now holds becomes the baseline. Rejected rows keep what was typed but stay unsaved, so Save stays
  // available for them; so does anything typed while the request was on its way.
  const applySaved = (forSubject: number, sent: MarkRow[], res: SaveResult, saved: (row: MarkRow, base: MarkRow) => MarkRow) => {
    if (subjectIdRef.current !== forSubject) return;
    const rejected = new Set((res.errors ?? []).map((e) => e.student_id));
    const base = new Map(baselineRef.current.map((r) => [r.studentId, r]));
    const done = new Map(sent.filter((r) => !rejected.has(r.studentId))
      .map((r) => [r.studentId, { sent: r, saved: saved(r, base.get(r.studentId) ?? r) }]));
    baselineRef.current = baselineRef.current.map((r) => done.get(r.studentId)?.saved ?? r);
    setBaseline(baselineRef.current);
    setRows((now) => now.map((r) => {
      const d = done.get(r.studentId);
      if (!d) return r;
      // In the question view the total is not typed, so it always follows the server.
      return r === d.sent ? d.saved : byQuestion ? { ...r, marks: d.saved.marks } : r;
    }));
  };
  const onSaveError = (error: any) => {
    if (!error?.response) toast.error('No connection. Check your internet and try again.');
    else toast.error(error.response?.data?.detail || 'Could not save marks.');
  };
  const showRejected = (res: SaveResult, sent: MarkRow[]) => {
    const rejected = res.errors ?? [];
    if (rejected.length > 0) toast.error(`${rejected.length} row(s) not saved:\n${shortList(describeRejected(rejected, sent))}`);
    return rejected.length > 0;
  };

  const save = useMutation({
    mutationFn: async () => {
      const sent = changedRows(rowsRef.current, baselineRef.current);
      const res = (await examinationsApi.bulkEntryMarks(buildMarksPayload(subjectId!, sent))).data as SaveResult;
      return { forSubject: subjectId!, sent, res };
    },
    onSuccess: ({ forSubject, sent, res }) => {
      applySaved(forSubject, sent, res, savedByTotal);
      queryClient.invalidateQueries({ queryKey: ['examMarks'] });
      refreshAfterMarks(queryClient);
      if (!showRejected(res, sent)) toast.success(`Saved: ${res.created ?? 0} added, ${res.updated ?? 0} updated.`);
    },
    onError: onSaveError,
  });

  // One at a time (scope), so a quick Next, Previous, Next cannot land out of order. Each save takes everything not yet
  // saved, so a student whose save failed goes again with the next one.
  const saveQuestions = useMutation({
    scope: { id: 'question-marks' },
    mutationFn: async ({ forSubject }: { forSubject: number; last: boolean }) => {
      if (subjectIdRef.current !== forSubject) return null;
      const sent = unsavedQuestionRows(rowsRef.current, baselineRef.current, questions);
      if (sent.length === 0) return null;
      const res = (await examinationsApi.bulkEntryMarks(questionMarksPayload(forSubject, sent, questions))).data as SaveResult;
      return { sent, res };
    },
    onSuccess: (done, { forSubject, last }) => {
      if (done) {
        applySaved(forSubject, done.sent, done.res, (row, base) => savedByQuestion(row, base, questions));
        // Only marked old: fetching the whole class again after every student would be wasted data.
        queryClient.invalidateQueries({ queryKey: ['examMarks'], refetchType: 'none' });
        refreshAfterMarks(queryClient, !last);
        if (showRejected(done.res, done.sent)) {
          schemeQ.refetch(); // the questions may have been changed on the website meanwhile
          return;
        }
      }
      if (last) toast.success('Marks saved.');
    },
    onError: onSaveError,
  });

  const saveTotals = async () => {
    const losing = rowsLosingQuestionMarks(rows, baseline);
    if (losing.length > 0) {
      const ok = await confirm({
        title: 'Delete question marks?', message: losingMessage(losing, baseline),
        confirmLabel: 'Delete and save totals', cancelLabel: 'Keep question marks', destructive: true,
      });
      if (!ok) {
        setRows((now) => keepQuestionMarks(now, losing, baselineRef.current));
        toast.show('Question marks kept, with the old totals. Nothing was saved.', 'info');
        return;
      }
    }
    save.mutate();
  };

  // Saves by question only mark the exam's counts old; the last mark of a subject may be the one Announce waits for.
  const allIn = rows.length > 0 && summarize(baseline, passing).missing === 0;
  useEffect(() => {
    if (allIn) void queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] === 'marksExams' });
  }, [allIn, queryClient]);

  const changeMode = async (next: boolean) => {
    if (next === totalOnly || !(await discardOk())) return;
    setRows(baselineRef.current);
    setTotalOnly(next);
  };

  const shownIndex = Math.min(studentIndex, rows.length - 1);
  const student = byQuestion ? rows[shownIndex] : undefined;
  const unsaved = byQuestion ? unsavedQuestionRows(rows, baseline, questions).length : 0;
  const goTo = (index: number) => {
    if (!student || !subjectId) return;
    if (!student.isAbsent && questionState(student, questions).invalid) {
      toast.error(`Correct the marks of ${student.name} first.`);
      return;
    }
    const last = index >= rows.length;
    if (unsaved > 0 || last) saveQuestions.mutate({ forSubject: subjectId, last });
    if (last) return;
    setStudentIndex(index);
    scroller.current?.scrollTo({ y: Math.max(0, cardTop.current - Spacing.sm), animated: false });
  };

  if (classesLoading) return <Skeleton />;
  if (!year.current) return <EmptyState title="No academic session" message="Set a current academic year on the web app first." />;
  if (options.length === 0) return <EmptyState title="No classes" message="There are no classes to show." />;

  const loadingGrid = !!subjectId && (savedQ.isLoading || rosterQ.isLoading || (hasScheme && schemeQ.isLoading));
  const gridFailed = !!subjectId && rows.length === 0 && (savedQ.isError || rosterQ.isError);

  const header = (
    <View>
      <Select label="Class" value={classId} options={options.map((o) => ({ value: o.id, label: o.label }))}
        onChange={(id) => pick('class', id)} placeholder="Select a class" />
      <Select label="Exam type" value={typeId} options={kindOptions(types.data ?? [])}
        onChange={(id) => pick('type', id)} placeholder="Select exam type" disabled={!option} />
      <Select label="Exam" value={examId} options={kindOptions(exams)}
        onChange={(id) => pick('exam', id)} placeholder={typeId && !examsQ.isLoading && exams.length === 0 ? 'No exams for this class' : 'Select exam'}
        disabled={!typeId} />
      <Select label="Subject" value={subjectId} options={subjects.map((s) => ({ value: s.id, label: `${s.subject_name} (${s.total_marks})` }))}
        onChange={(id) => pick('subject', id)} placeholder={examId && !subjectsQ.isLoading && subjects.length === 0 ? 'No subjects added to this exam' : 'Select subject'}
        disabled={!examId} />

      {year.isPast ? <Text style={styles.note}>You are entering marks for {year.current?.name}, not the current session.</Text> : null}
      {exam ? <ExamResultsBar exam={exam} unsaved={dirty} canAnnounce={!classOptions} onChanged={() => { void examsQ.refetch(); }} /> : null}
      {exam && subject ? <ScopeBadge scope={scope.classify(exam.class_obj, subject.subject)} /> : null}
      {scheme && !scheme.ready ? (
        <Text style={styles.note}>The questions of this paper do not add up to the exam total of {scheme.total_marks}, so marks by question are not open yet. Fix it on the website: Marks Entry, Edit questions.</Text>
      ) : null}
      {hasScheme && schemeQ.isError && !scheme ? (
        <Text style={styles.note}>The questions could not be loaded, so only totals can be entered now.</Text>
      ) : null}
      {scheme?.ready && rows.length > 0 ? (
        <SegmentedTabs value={totalOnly ? 'total' : 'question'} onChange={(v) => changeMode(v === 'total')}
          tabs={[{ value: 'question', label: 'By question' }, { value: 'total', label: 'Total only' }]} />
      ) : null}
      {subject && rows.length > 0 ? (
        <View style={styles.info}>
          <Text style={styles.infoText}>Total <Text style={styles.bold}>{subject.total_marks}</Text>  ·  Passing <Text style={styles.bold}>{subject.passing_marks}</Text>{subject.exam_date ? `  ·  ${day(subject.exam_date) || subject.exam_date}` : ''}</Text>
          <Text style={styles.infoSub}>
            {stats.entered} entered  ·  {stats.absent} absent  ·  {stats.missing} to do{stats.failing > 0 ? `  ·  ${stats.failing} failing` : ''}
          </Text>
        </View>
      ) : null}
    </View>
  );

  return (
    <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      {student && !loadingGrid ? (
        <ScrollView ref={scroller} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          {header}
          <View onLayout={(e) => { cardTop.current = e.nativeEvent.layout.y; }}>
            <QuestionMarksCard
              rows={rows} index={shownIndex} questions={questions} total={total} passing={passing}
              savedTotal={baseline.find((r) => r.studentId === student.studentId)?.marks ?? ''}
              onGo={goTo}
              onMark={(k, text) => setRows((r) => setQuestionMark(r, student.studentId, k, text))}
              onAbsent={(v) => setRows((r) => setAbsent(r, student.studentId, v))}
              onRemarks={(text) => setRows((r) => setRemarks(r, student.studentId, text))}
            />
            <Text style={styles.state} accessibilityLiveRegion="polite">
              {saveQuestions.isPending ? 'Saving…' : unsaved > 0 ? `Not saved yet. ${shownIndex === rows.length - 1 ? 'Save' : 'Next'} saves it.` : 'Everything is saved.'}
            </Text>
          </View>
        </ScrollView>
      ) : (
        <FlatList
          data={subjectId && !loadingGrid && !gridFailed ? rows : []}
          keyExtractor={(r) => String(r.studentId)}
          contentContainerStyle={styles.content}
          keyboardShouldPersistTaps="handled"
          ListHeaderComponent={header}
          ListEmptyComponent={
            !subjectId ? <EmptyState title="Pick a subject" message="Choose a class, exam type, exam and subject to enter marks." />
              : loadingGrid ? <Skeleton />
              : gridFailed ? <ErrorState onRetry={() => { savedQ.refetch(); rosterQ.refetch(); }} />
              : <EmptyState title="No students" message="No students are enrolled for this exam." />
          }
          renderItem={({ item }) => {
            // A lone dot is the start of ".5", so it is not called wrong until the person leaves the box.
            const error = typingId === item.studentId && item.marks === '.' ? undefined : errors[item.studentId];
            const hint = questionHint(savedRow.get(item.studentId));
            const result = resultOf(item, passing);
            const remarksOpen = openRemarks.has(item.studentId) || item.remarks !== '';
            return (
              <View style={[styles.row, item.isAbsent && styles.rowAbsent]}>
                <View style={styles.top}>
                  <View style={styles.who}>
                    <Text style={styles.name} numberOfLines={1}>{item.name}</Text>
                    {item.roll ? <Text style={styles.roll}>Roll {item.roll}</Text> : null}
                  </View>
                  <TextInput
                    style={[styles.input, error ? styles.inputError : null, item.isAbsent && styles.inputOff,
                      result === 'fail' && styles.fail, result === 'pass' && styles.pass]}
                    value={item.marks}
                    editable={!item.isAbsent}
                    onChangeText={(t) => setRows((r) => setMarks(r, item.studentId, t.replace(',', '.')))}
                    keyboardType="decimal-pad"
                    placeholder={item.isAbsent ? 'Abs' : '—'}
                    placeholderTextColor={Colors.textTertiary}
                    onFocus={() => setTypingId(item.studentId)}
                    onBlur={() => setTypingId((id) => (id === item.studentId ? null : id))}
                    maxLength={7}
                    selectTextOnFocus
                    accessibilityLabel={`Marks for ${item.name}`}
                  />
                  <View style={styles.absent}>
                    <Text style={styles.absentLabel}>Absent</Text>
                    <Switch value={item.isAbsent} onValueChange={(v) => setRows((r) => setAbsent(r, item.studentId, v))}
                      trackColor={{ true: Colors.error, false: Colors.border }} />
                  </View>
                </View>
                {error ? <Text style={styles.error}>{error}</Text> : null}
                {hint ? <Text style={styles.roll}>{hint}</Text> : null}
                {remarksOpen ? (
                  <TextInput
                    style={styles.remarks}
                    value={item.remarks}
                    onChangeText={(t) => setRows((r) => setRemarks(r, item.studentId, t))}
                    placeholder="Remarks"
                    placeholderTextColor={Colors.textTertiary}
                  />
                ) : (
                  <TouchableOpacity accessibilityRole="button" onPress={() => setOpenRemarks((s) => new Set(s).add(item.studentId))}>
                    <Text style={styles.addRemarks}>+ Remarks</Text>
                  </TouchableOpacity>
                )}
              </View>
            );
          }}
        />
      )}

      {student && !loadingGrid ? (
        <View style={[styles.footer, styles.footerRow]}>
          <Button title="Previous" variant="outline" size="lg" style={styles.flex} disabled={shownIndex === 0} onPress={() => goTo(shownIndex - 1)} />
          <Button title={shownIndex === rows.length - 1 ? 'Save' : 'Next'} size="lg" style={styles.flex} onPress={() => goTo(shownIndex + 1)} />
        </View>
      ) : subject && rows.length > 0 && !loadingGrid ? (
        <View style={styles.footer}>
          <Button
            title={errorCount > 0 ? `Fix ${errorCount} mark${errorCount === 1 ? '' : 's'} to save` : 'Save marks'}
            onPress={saveTotals}
            loading={save.isPending}
            disabled={!dirty || errorCount > 0}
            fullWidth
            size="lg"
          />
        </View>
      ) : null}
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg, paddingBottom: 110 },
  info: { backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.md },
  infoText: { fontSize: FontSize.sm, color: Colors.text },
  bold: { fontWeight: '700' },
  infoSub: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
  row: { backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.sm },
  rowAbsent: { backgroundColor: Colors.errorLight },
  top: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  who: { flex: 1 },
  name: { fontSize: FontSize.md, color: Colors.text, fontWeight: '500' },
  roll: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
  input: {
    width: 72, textAlign: 'center', fontSize: FontSize.md, fontWeight: '600', color: Colors.text,
    borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md, paddingVertical: Spacing.sm, backgroundColor: Colors.surface,
  },
  inputError: { borderColor: Colors.error },
  inputOff: { backgroundColor: Colors.surfaceSecondary },
  pass: { color: Colors.success },
  fail: { color: Colors.error },
  absent: { alignItems: 'center' },
  absentLabel: { fontSize: FontSize.xxs, color: Colors.textSecondary },
  error: { fontSize: FontSize.xs, color: Colors.error, marginTop: Spacing.xs },
  addRemarks: { fontSize: FontSize.xs, color: Colors.primary, marginTop: Spacing.xs },
  remarks: {
    marginTop: Spacing.sm, borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.md,
    paddingHorizontal: Spacing.md, paddingVertical: Spacing.sm, fontSize: FontSize.sm, color: Colors.text,
  },
  note: { fontSize: FontSize.sm, color: Colors.warningText, backgroundColor: Colors.warningLight, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.md },
  state: { fontSize: FontSize.xs, color: Colors.textSecondary, textAlign: 'center' },
  flex: { flex: 1 },
  footerRow: { flexDirection: 'row', gap: Spacing.sm },
  footer: {
    position: 'absolute', left: 0, right: 0, bottom: 0, padding: Spacing.lg, backgroundColor: Colors.surface,
    borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: Colors.border,
  },
});
