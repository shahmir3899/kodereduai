import React, { useEffect, useRef, useState } from 'react';
import { View, Text, ScrollView, StyleSheet, TouchableOpacity } from 'react-native';
import { router, useLocalSearchParams, useNavigation, type Href } from 'expo-router';
import { useAcademicYear, useAttendanceClassOptions } from '../../hooks/useAcademicYear';
import { useFeeCategories } from '../../hooks/useFeeStructure';
import { useBatchedMonthlyGeneration, useDuplicateRecord, useGenerationActions, useGenerationPreview, useResolvedFee } from '../../hooks/useFeeGeneration';
import { useAccounts } from '../../hooks/useFees';
import { PAYMENT_METHODS } from '../../services/feeCollect';
import {
  buildBulkPayload, buildSinglePayload, CONFLICTS, confirmText, duplicateCheckParams, duplicateText, emptyBulkForm, emptySingleForm, MONTH_NAMES, nextStudentForm, parseGenerateParams, previewParams,
  previewStudentLine, previewText, perFeeLines, receivedAmount, resultText, singleResultText, skippedText, structureField, studentVoucherParams, validateBulk, validateSingle, yearOptions,
  type BulkForm, type GenerateStart, type SingleForm,
} from '../../services/feeGeneration';
import { annualDoneProgress, billScope, missingNumbersText, monthLabel, type GenProgress, type MonthlyPayload } from '../../services/feeGenerationBatches';
import { voucherParams } from '../../services/feeVouchers';
import { inventoryErrorMessage } from '../../services/inventory';
import SegmentedTabs from '../ui/SegmentedTabs';
import Select from '../ui/Select';
import MultiSelect from '../ui/MultiSelect';
import Button from '../ui/Button';
import Card from '../ui/Card';
import EmptyState from '../ui/EmptyState';
import { useToast } from '../ui/Toast';
import { confirm } from '../ui/confirm';
import StudentPicker from './StudentPicker';
import GenerationProgressCard from './GenerationProgressCard';
import VoucherSheet from './VoucherSheet';
import DateField from '../ui/DateField';
import Input from '../ui/Input';
import { BorderRadius, Colors, FontSize, Spacing } from '../../constants/colors';

type Mode = 'bulk' | 'single';
const ALL = -1;

// Create fee records from the fee structure, for a class or the whole school, or for one student.
// Admin and principal only. A bulk run is previewed first and confirmed with the counts; paid
// records are never changed by the server whichever option is chosen.
export default function FeeGenerationScreen() {
  // Opened from Fee Collection: start on its month, year and class, or on one student (read once).
  const params = useLocalSearchParams<Record<string, string>>();
  const [start] = useState<GenerateStart>(() => parseGenerateParams(params));
  const [mode, setMode] = useState<Mode>(start.mode);
  const { current: year } = useAcademicYear();
  if (!year) return <EmptyState title="No academic year" message="Create or activate an academic year on the web first." />;
  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
      <SegmentedTabs tabs={[{ value: 'bulk', label: 'A class or school' }, { value: 'single', label: 'One student' }]} value={mode} onChange={setMode} />
      {/* Both stay mounted: leaving the bulk tab mid-run must not stop the run or lose the form. */}
      <View style={mode === 'bulk' ? null : styles.hidden}><Bulk academicYearId={year.id} start={start} /></View>
      <View style={mode === 'single' ? null : styles.hidden}><Single academicYearId={year.id} start={start} /></View>
    </ScrollView>
  );
}

function withStart<T extends { month: number; year: number }>(form: T, start: GenerateStart): T {
  return { ...form, ...(start.month ? { month: start.month } : {}), ...(start.year ? { year: start.year } : {}) };
}

function Bulk({ academicYearId, start }: { academicYearId: number; start: GenerateStart }) {
  const toast = useToast();
  const navigation = useNavigation();
  const actions = useGenerationActions();
  const batched = useBatchedMonthlyGeneration();
  const options = useAttendanceClassOptions().options;
  const [f, setF] = useState<BulkForm>(() => ({ ...withStart(emptyBulkForm(), start), classOption: start.mode === 'bulk' ? start.classOption : null }));
  const categories = useFeeCategories(f.kind);
  const option = options.find((o) => o.id === f.classOption);
  const preview = useGenerationPreview(previewParams(f, option, academicYearId), f.categories.length > 0);
  const [error, setError] = useState<string | null>(null);
  const [annualDone, setAnnualDone] = useState<GenProgress | null>(null);
  const [showStudents, setShowStudents] = useState(false);
  const [vouchersOpen, setVouchersOpen] = useState(false);
  // The month, year and scope of the last run, so the done panel's buttons match what was generated
  // even if the form is changed afterwards.
  const [ran, setRan] = useState<{ kind: BulkForm['kind']; month: number; year: number; classOption: number | null } | null>(null);
  const set = <K extends keyof BulkForm>(k: K, v: BulkForm[K]) => setF((x) => ({ ...x, [k]: v }));
  const running = batched.isRunning || actions.annual.isPending;
  const progress = batched.progress.phase !== 'idle' ? batched.progress : annualDone;
  const panelOpen = !!progress && progress.phase !== 'idle';

  // Leaving mid-run stops it (nothing on the server carries on), so ask first.
  const runningRef = useRef(running);
  runningRef.current = running;
  useEffect(() => navigation.addListener('beforeRemove', (e) => {
    if (!runningRef.current) return;
    e.preventDefault();
    confirm({
      title: 'Stop generating?',
      message: 'Fee generation is still running. Leaving stops it; what is done so far is kept and you can run it again later.',
      confirmLabel: 'Leave', destructive: true,
    }).then((ok) => ok && navigation.dispatch(e.data.action));
  }), [navigation]);

  const monthlyPayload = (): MonthlyPayload => buildBulkPayload(f, option, academicYearId) as MonthlyPayload;

  const run = async () => {
    const problem = validateBulk(f, preview.data);
    if (problem) return setError(problem);
    setError(null);
    const ok = await confirm({ title: 'Generate fee records?', message: confirmText(f, option?.label ?? '', preview.data!), confirmLabel: 'Generate' });
    if (!ok) return;
    setRan({ kind: f.kind, month: f.month, year: f.year, classOption: f.classOption });
    if (f.kind === 'MONTHLY') {
      batched.trigger(monthlyPayload());
      return;
    }
    // Annual stays one request, as on the web.
    try {
      const res = await actions.annual.mutateAsync(buildBulkPayload(f, option, academicYearId));
      if (res.status === 202 || res.data?.result?.created == null) toast.success(resultText(res.status, res.data));
      else setAnnualDone(annualDoneProgress(res.data.result));
    } catch (e) {
      setError(inventoryErrorMessage(e, 'Could not generate the records.'));
    }
  };

  // Records already exist but some have no Kuickpay number: step 2 only, records untouched.
  const issueMissing = () => {
    setRan({ kind: 'MONTHLY', month: f.month, year: f.year, classOption: f.classOption });
    batched.issueOnly(billScope(monthlyPayload()));
  };

  const finish = () => {
    batched.reset();
    setAnnualDone(null);
    setRan(null);
    setShowStudents(false);
    setF((x) => ({ ...emptyBulkForm(), kind: x.kind }));
  };

  const ranOption = ran ? options.find((o) => o.id === ran.classOption) : undefined;
  const monthlyRun = ran?.kind === 'MONTHLY';
  const missing = f.kind === 'MONTHLY' && !panelOpen ? preview.data?.missing_kuickpay_numbers ?? 0 : 0;
  const skipped = preview.data ? skippedText(preview.data) : null;
  const students = f.kind === 'ANNUAL' ? preview.data?.students ?? [] : [];
  const openCollection = () => {
    if (!ran) return;
    router.push({
      pathname: '/(admin)/finance/fee-collection',
      params: { ...(monthlyRun ? { month: ran.month } : {}), year: ran.year, ...(ran.classOption ? { class: ran.classOption } : {}) },
    } as Href);
  };

  return (
    <View style={styles.gap}>
      <SegmentedTabs tabs={[{ value: 'MONTHLY', label: 'Monthly' }, { value: 'ANNUAL', label: 'Annual' }]} value={f.kind}
        onChange={(k) => { if (!panelOpen) setF((x) => ({ ...x, kind: k, categories: [] })); }} />
      {f.kind === 'MONTHLY' ? (
        <Select label="Month" value={f.month} onChange={(v) => set('month', v)} options={MONTH_NAMES.map((m, i) => ({ value: i + 1, label: m }))} disabled={panelOpen} />
      ) : null}
      <Select label="Year" value={f.year} onChange={(v) => set('year', v)} options={yearOptions().map((y) => ({ value: y, label: String(y) }))} disabled={panelOpen} />
      <Select label="Class" searchable value={f.classOption ?? ALL} onChange={(v) => set('classOption', v === ALL ? null : v)} disabled={panelOpen}
        options={[{ value: ALL, label: 'Every class' }, ...options.map((o) => ({ value: o.id, label: o.label }))]} />
      <MultiSelect
        label={f.kind === 'MONTHLY' ? 'Monthly categories' : 'Annual categories'} values={f.categories} placeholder="Choose categories"
        options={(categories.data ?? []).map((c) => ({ value: c.id, label: c.name }))}
        onToggle={(id) => { if (!panelOpen) setF((x) => ({ ...x, categories: x.categories.includes(id) ? x.categories.filter((c) => c !== id) : [...x.categories, id] })); }}
        hint={(categories.data ?? []).length === 0 ? 'No categories yet. Add them under Fee setup first.' : undefined}
      />
      <Select label="If a record already exists" value={f.conflict} onChange={(v) => set('conflict', v)} options={CONFLICTS.map((c) => ({ value: c.value, label: c.label }))} disabled={panelOpen} />
      <Text style={styles.hint}>{CONFLICTS.find((c) => c.value === f.conflict)?.hint}</Text>

      {f.categories.length > 0 && !panelOpen ? (
        <Card>
          <Text style={styles.title}>Preview</Text>
          <Text style={styles.body}>{preview.isLoading || preview.isFetching ? 'Checking…' : preview.isError ? 'Could not load the preview.' : preview.data ? previewText(preview.data, false) : ''}</Text>
          {preview.data && !preview.isFetching ? (
            <>
              {skipped ? <Text style={styles.warn}>{skipped}</Text> : null}
              {perFeeLines(preview.data).map((line) => <Text key={line} style={styles.hint}>• {line}</Text>)}
              {students.length > 0 ? (
                <TouchableOpacity accessibilityRole="button" onPress={() => setShowStudents((v) => !v)} hitSlop={8}>
                  <Text style={styles.link}>{showStudents ? 'Hide students' : `Show students${preview.data.has_more ? ' (first 50)' : ''}`}</Text>
                </TouchableOpacity>
              ) : null}
              {showStudents ? students.map((st, i) => <Text key={`${st.student_id}-${i}`} style={styles.hint}>{previewStudentLine(st)}</Text>) : null}
            </>
          ) : null}
        </Card>
      ) : null}

      {missing > 0 ? (
        <View style={styles.amberCard}>
          <Text style={styles.amberTitle}>{missingNumbersText(missing, f.month, f.year)}</Text>
          <Text style={styles.amberText}>Issue them now without touching the fee records. Generating also fills them in after creating records.</Text>
          <Button title="Issue missing numbers" size="sm" variant="secondary" onPress={issueMissing} style={styles.amberBtn} />
        </View>
      ) : null}

      {error ? <Text style={styles.error} accessibilityRole="alert">{error}</Text> : null}
      {!panelOpen ? (
        <Button title="Generate records" onPress={run} loading={running} disabled={running || preview.isFetching || f.categories.length === 0} />
      ) : null}

      {progress && panelOpen ? (
        <GenerationProgressCard
          progress={progress}
          onRetry={batched.retry}
          printLabel={ran ? monthLabel(ran.month, ran.year) : ''}
          onPrintVouchers={monthlyRun ? () => setVouchersOpen(true) : undefined}
          onOpenCollection={ran ? openCollection : undefined}
          onDone={finish}
        />
      ) : null}
      {ran && monthlyRun ? (
        <VoucherSheet visible={vouchersOpen} onClose={() => setVouchersOpen(false)} month={ran.month} year={ran.year} canEditSettings
          params={voucherParams({ month: ran.month, year: ran.year, shown: [], selectedIds: [], filtered: false, option: ranOption ?? null, academicYearId })} />
      ) : null}
    </View>
  );
}

function Single({ academicYearId, start }: { academicYearId: number; start: GenerateStart }) {
  const toast = useToast();
  const actions = useGenerationActions();
  const classOptions = useAttendanceClassOptions().options;
  const [f, setF] = useState<SingleForm>(() => ({ ...withStart(emptySingleForm(), start), student: start.student }));
  // Picking a class first lists its students in roll order; "Every class" searches the whole school.
  const [classOption, setClassOption] = useState<number | null>(start.mode === 'single' ? start.classOption : null);
  const [studentName, setStudentName] = useState<string | null>(start.studentName);
  const option = classOptions.find((o) => o.id === classOption) ?? null;
  const categories = useFeeCategories(f.kind);
  const [error, setError] = useState<string | null>(null);
  // What was just generated, for the result card (B4).
  const [done, setDone] = useState<{ text: string; student: number; name: string | null; kind: SingleForm['kind']; month: number; year: number } | null>(null);
  const [vouchersOpen, setVouchersOpen] = useState(false);
  const set = <K extends keyof SingleForm>(k: K, v: SingleForm[K]) => { setDone(null); setF((x) => ({ ...x, [k]: v })); };
  const resolved = useResolvedFee(f.student, f.kind, f.category, academicYearId);
  const duplicate = useDuplicateRecord(duplicateCheckParams(f));
  const accounts = useAccounts();
  const activeAccounts = (accounts.data ?? []).filter((a) => a.is_active !== false);
  // undefined while loading, null when the structure has no fee, else the amount.
  const structureAmount = resolved.data ? resolved.data.amount : undefined;
  const field = structureField(structureAmount, resolved.data?.source, !!f.student && !!f.category && resolved.isLoading);
  const categoryName = (categories.data ?? []).find((c) => c.id === f.category)?.name ?? null;
  const received = receivedAmount(f);

  const run = async () => {
    const problem = validateSingle(f, structureAmount);
    if (problem) return setError(problem);
    setError(null);
    try {
      const res = await actions.single.mutateAsync(buildSinglePayload(f, academicYearId));
      const text = singleResultText(res.data, received);
      toast.success(text);
      setDone({ text, student: f.student!, name: studentName, kind: f.kind, month: f.month, year: f.year });
      if (res.data?.created) setF((x) => ({ ...x, received: '', notes: '' }));
    } catch (e) {
      // A protected conflict (409) comes with the server's own explanation, which is the useful part.
      const serverMessage = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
      setError(serverMessage ?? inventoryErrorMessage(e, 'Could not generate the record. Check the student has a fee set for this category.'));
    }
  };

  const another = () => {
    setDone(null);
    setStudentName(null);
    setF((x) => nextStudentForm(x));
  };

  return (
    <View style={styles.gap}>
      <Select label="Class" searchable value={classOption ?? ALL}
        onChange={(v) => { setDone(null); setClassOption(v === ALL ? null : v); setStudentName(null); setF((x) => ({ ...x, student: null })); }}
        options={[{ value: ALL, label: 'Every class (search the whole school)' }, ...classOptions.map((o) => ({ value: o.id, label: o.label }))]} />
      <StudentPicker value={f.student} classOption={option} initialName={studentName}
        onChange={(id, name) => { setStudentName(name); set('student', id); }} />
      <SegmentedTabs tabs={[{ value: 'MONTHLY', label: 'Monthly' }, { value: 'ANNUAL', label: 'Annual' }]} value={f.kind}
        onChange={(k) => { setDone(null); setF((x) => ({ ...x, kind: k, category: null })); }} />
      {f.kind === 'MONTHLY' ? (
        <Select label="Month" value={f.month} onChange={(v) => set('month', v)} options={MONTH_NAMES.map((m, i) => ({ value: i + 1, label: m }))} />
      ) : null}
      <Select label="Year" value={f.year} onChange={(v) => set('year', v)} options={yearOptions().map((y) => ({ value: y, label: String(y) }))} />
      <Select label="Category" value={f.category} onChange={(v) => set('category', v)} placeholder="Choose a category" options={(categories.data ?? []).map((c) => ({ value: c.id, label: c.name }))} />

      {duplicate.data && !done ? (
        <View style={styles.amberCard}>
          <Text style={styles.amberTitle}>{duplicateText(f, categoryName)}</Text>
          <Text style={styles.amberText}>Choose below what happens to it: keep it, update it, or delete and recreate it.</Text>
        </View>
      ) : null}
      <Select label="If a record already exists" value={f.conflict} onChange={(v) => set('conflict', v)} options={CONFLICTS.map((c) => ({ value: c.value, label: c.label }))} />
      <Text style={styles.hint}>{CONFLICTS.find((c) => c.value === f.conflict)?.hint}</Text>

      {f.student && f.category ? (
        <View>
          <Input label="Fee from structure" value={resolved.isError ? 'Could not check the fee' : field.value} editable={false} accessibilityState={{ disabled: true }} />
          {field.source ? <Text style={styles.hint}>{field.source}</Text> : null}
          {field.missing ? <Text style={styles.warn}>No fee is set for this student and category. Set it in Fee setup first.</Text> : null}
          {f.kind === 'MONTHLY' && !field.missing ? <Text style={styles.hint}>A monthly record also adds any balance carried from the month before.</Text> : null}
        </View>
      ) : null}
      <Input label="Amount received now (optional)" value={f.received} onChangeText={(v) => set('received', v)} keyboardType="decimal-pad" placeholder="0" />
      {received > 0 ? (
        <>
          <Select label="Account *" value={f.account} onChange={(v) => set('account', v)} placeholder={accounts.isLoading ? 'Loading...' : 'Select account'}
            options={activeAccounts.map((a) => ({ value: a.id, label: a.name }))} />
          <Select label="Method" value={f.method} onChange={(v) => set('method', String(v))} options={PAYMENT_METHODS.map((m) => ({ value: m.value, label: m.label }))} />
          <DateField label="Payment date *" value={f.paidDate} onChange={(v) => set('paidDate', v)} maximumDate={new Date()} />
        </>
      ) : null}
      <Input label="Notes (optional)" value={f.notes} onChangeText={(v) => set('notes', v)} multiline />
      {error ? <Text style={styles.error} accessibilityRole="alert">{error}</Text> : null}
      {done ? (
        <Card>
          <Text style={styles.title}>{done.name ? `${done.name}: ` : ''}{done.text}</Text>
          <View style={styles.resultButtons}>
            {done.kind === 'MONTHLY' ? <Button title="Print voucher" variant="outline" onPress={() => setVouchersOpen(true)} /> : null}
            <Button title="Generate another" onPress={another} />
          </View>
        </Card>
      ) : (
        <Button title="Generate record" onPress={run} loading={actions.single.isPending} disabled={actions.single.isPending || (!!f.student && !!f.category && resolved.isLoading)} />
      )}
      {done && done.kind === 'MONTHLY' ? (
        <VoucherSheet visible={vouchersOpen} onClose={() => setVouchersOpen(false)} month={done.month} year={done.year} canEditSettings
          params={studentVoucherParams(done.student, done.month, done.year, academicYearId)} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg, paddingBottom: Spacing.xxxl },
  gap: { gap: Spacing.sm },
  hidden: { display: 'none' },
  hint: { fontSize: FontSize.xs, color: Colors.textSecondary },
  title: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text, marginBottom: 4 },
  body: { fontSize: FontSize.sm, color: Colors.text },
  error: { color: Colors.error, fontSize: FontSize.sm },
  warn: { fontSize: FontSize.xs, color: Colors.warningText, marginTop: 4 },
  link: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600', marginTop: Spacing.xs },
  amberCard: { backgroundColor: Colors.warningLight, borderRadius: BorderRadius.md, padding: Spacing.md },
  amberTitle: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.warningText },
  amberText: { fontSize: FontSize.xs, color: Colors.warningText, marginTop: 2 },
  amberBtn: { marginTop: Spacing.sm, alignSelf: 'flex-start' },
  resultButtons: { gap: Spacing.sm, marginTop: Spacing.sm },
});
