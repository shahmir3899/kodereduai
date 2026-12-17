import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import { acceptsNotModified, etagKey, rememberEtag, storedData, storedEtag } from './etagCache';
import Constants from 'expo-constants';
import {
  getAccessToken,
  getRefreshToken,
  getActiveSchoolId,
  setAccessToken,
  setRefreshToken,
  clearTokens,
} from './auth';
import { isAuthEndpoint, refreshEndsSession, tokensFromRefresh } from './sessionRules';

const extra = (Constants.expoConfig?.extra ?? {}) as Record<string, unknown>;

const APP_ENV = String(process.env.EXPO_PUBLIC_APP_ENV ?? extra.appEnv ?? 'development');
const ALLOW_INSECURE_HTTP =
  String(process.env.EXPO_PUBLIC_ALLOW_INSECURE_HTTP ?? extra.allowInsecureHttp ?? 'false').toLowerCase() === 'true';
// The env var wins so a local run can point at a local backend; app.json carries the release URL.
const API_URL = String(process.env.EXPO_PUBLIC_API_URL ?? extra.apiUrl ?? 'http://10.0.2.2:8000');

if (APP_ENV === 'production' && API_URL.startsWith('http://') && !ALLOW_INSECURE_HTTP) {
  throw new Error('Insecure API URL is blocked in production. Configure an HTTPS API URL.');
}

type EtagConfig = InternalAxiosRequestConfig & { _etagKey?: string | null; _etagSkip?: boolean };

const api = axios.create({
  baseURL: API_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 30000,
});

// Track if we're currently refreshing to avoid infinite loops
let isRefreshing = false;
let failedQueue: Array<{
  resolve: (value: unknown) => void;
  reject: (reason: unknown) => void;
}> = [];

const processQueue = (error: unknown, token: string | null = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else {
      prom.resolve(token);
    }
  });
  failedQueue = [];
};

// Logout callback — set by AuthContext
let onLogout: (() => void) | null = null;
// Only called when the server has ended the session (refresh token rejected or missing).
export function setLogoutCallback(cb: () => void) {
  onLogout = cb;
}

// Request interceptor — add auth token + school header
api.interceptors.request.use(
  async (config: InternalAxiosRequestConfig) => {
    const token = await getAccessToken();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    const schoolId = await getActiveSchoolId();
    // A call can name its own school (another branch's ledger); otherwise it is the active one.
    if (schoolId && !config.headers['X-School-ID']) {
      config.headers['X-School-ID'] = schoolId;
    }
    // A rarely-changing list we already hold: ask "changed since this tag?" (services/etagCache.ts).
    const c = config as EtagConfig;
    c._etagKey = c._etagSkip ? null : etagKey(config.method, config.url, config.params, config.headers['X-School-ID']);
    const tag = c._etagKey ? storedEtag(c._etagKey) : null;
    if (tag) {
      config.headers['If-None-Match'] = tag;
      config.validateStatus = acceptsNotModified;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor — handle 401 with token refresh
api.interceptors.response.use(
  (response) => {
    const config = response.config as EtagConfig;
    const key = config._etagKey;
    if (!key) return response;
    if (response.status === 304) {
      const kept = storedData(key);
      // The copy was dropped since the request left (cache cleared): ask again without the tag.
      if (!kept.found) {
        config._etagSkip = true;
        config.headers.delete('If-None-Match');
        config.validateStatus = undefined;
        return api(config);
      }
      return { ...response, status: 200, data: kept.data };
    }
    rememberEtag(key, response.headers?.etag as string | undefined, response.data);
    return response;
  },
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

    if (
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !isAuthEndpoint(originalRequest.url)
    ) {
      if (isRefreshing) {
        // Queue this request while refresh is in progress
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        }).then((token) => {
          originalRequest.headers.Authorization = `Bearer ${token}`;
          return api(originalRequest);
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const refreshToken = await getRefreshToken();

      if (refreshToken) {
        try {
          const response = await axios.post(`${API_URL}/api/auth/refresh/`, {
            refresh: refreshToken,
          });
          const tokens = tokensFromRefresh(response.data);
          if (!tokens) throw new Error('The refresh answer had no access token.');
          const access = tokens.access;
          await setAccessToken(access);
          // The server rotates the refresh token; keeping the new one is what slides the window.
          if (tokens.refresh) await setRefreshToken(tokens.refresh);

          processQueue(null, access);
          originalRequest.headers.Authorization = `Bearer ${access}`;
          return api(originalRequest);
        } catch (refreshError) {
          processQueue(refreshError, null);
          if (refreshEndsSession(refreshError as AxiosError)) {
            await clearTokens();
            onLogout?.();
          }
          // Otherwise the connection failed, not the session: keep the tokens and let the
          // caller's own error state show.
          return Promise.reject(refreshError);
        } finally {
          isRefreshing = false;
        }
      } else {
        // Without this reset every later 401 would queue behind a refresh that never ends.
        isRefreshing = false;
        processQueue(error, null);
        await clearTokens();
        onLogout?.();
      }
    }

    return Promise.reject(error);
  }
);

export default api;

// ─── Attendance API ──────────────────────────────────────────────────────────

export const attendanceApi = {
  // Anomalies the server finds each day (admin and principal), and the monthly register as a PDF.
  getAnomalies: (params?: Record<string, unknown>) => api.get('/api/attendance/anomalies/', { params }),
  resolveAnomaly: (id: number, data: object) => api.post(`/api/attendance/anomalies/${id}/resolve/`, data),
  downloadRegisterPdf: (params: Record<string, unknown>) =>
    api.get('/api/attendance/records/download_register_pdf/', { params, responseType: 'arraybuffer', timeout: 60000 }),
  uploadImageToStorage: (formData: FormData) =>
    api.post('/api/attendance/upload-image/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  createUpload: (data: Record<string, unknown>) =>
    api.post('/api/attendance/uploads/', data),
  confirmAttendance: (id: number, data: Record<string, unknown>) =>
    api.post(`/api/attendance/uploads/${id}/confirm/`, data),
  getPendingReviews: () =>
    api.get('/api/attendance/uploads/pending_review/'),
  getRecords: (params?: Record<string, unknown>) =>
    api.get('/api/attendance/records/', { params }),
  // Classes the signed-in teacher may mark (master classes; admins get every class).
  getMyClasses: () =>
    api.get('/api/attendance/records/my_classes/'),
  // Lightweight (student_id, date, status) rows for the register; no pagination.
  getRegisterData: (params?: Record<string, unknown>) =>
    api.get('/api/attendance/records/register_data/', { params }),
  bulkEntry: (data: Record<string, unknown>) =>
    api.post('/api/attendance/records/bulk_entry/', data),
};

// ─── LMS API ─────────────────────────────────────────────────────────────────

export const lmsApi = {
  getBooks: (params?: Record<string, unknown>) =>
    api.get('/api/lms/books/', { params }),
  // Curriculum Coverage: topics with taught, tested and planned-date state; the planned date is per year.
  getTopics: (params?: Record<string, unknown>) => api.get('/api/lms/topics/', { params }),
  setTopicPlannedDate: (topicId: number, data: { academic_year: number; planned_date: string | null }) =>
    api.post(`/api/lms/topics/${topicId}/set-planned-date/`, data),
  getBookTree: (id: number) =>
    api.get(`/api/lms/books/${id}/tree/`),
  getLessonPlans: (params?: Record<string, unknown>) => api.get('/api/lms/lesson-plans/', { params }),
  bulkCreateLessonPlans: (data: object) => api.post('/api/lms/lesson-plans/bulk_create/', data),
  // AI draft from chosen topics (uses the school's AI quota; the person edits before saving).
  generateLessonPlan: (data: object) => api.post('/api/lms/generate-lesson-plan/', data, { timeout: 90000 }),
  getBooksForClassSubject: (params?: Record<string, unknown>) => api.get('/api/lms/books/for_class_subject/', { params }),
  createLessonPlan: (data: object) => api.post('/api/lms/lesson-plans/', data),
  updateLessonPlan: (id: number, data: object) => api.patch(`/api/lms/lesson-plans/${id}/`, data),
  deleteLessonPlan: (id: number) => api.delete(`/api/lms/lesson-plans/${id}/`),
  // The learning objectives the curriculum lists for a topic, to add to a lesson plan.
  getTopicObjectives: (topicId: number) => api.get(`/api/lms/topics/${topicId}/objectives/`),
  linkLessonPlanObjectives: (id: number, objectiveIds: number[]) =>
    api.post(`/api/lms/lesson-plans/${id}/link_objectives/`, { objective_ids: objectiveIds }),
  publishLessonPlan: (id: number) => api.post(`/api/lms/lesson-plans/${id}/publish/`),
  // Both skip what is not theirs to change and say how many they did.
  bulkPublishLessonPlans: (ids: number[]) => api.post('/api/lms/lesson-plans/bulk_publish/', { ids }),
  bulkDeleteLessonPlans: (ids: number[]) => api.post('/api/lms/lesson-plans/bulk_delete/', { ids }),
  // Curriculum authoring: admin, principal, teacher and manager (CanEditCurriculum).
  createBook: (data: object) => api.post('/api/lms/books/', data),
  updateBook: (id: number, data: object) => api.patch(`/api/lms/books/${id}/`, data),
  createChapter: (data: object) => api.post('/api/lms/chapters/', data),
  updateChapter: (id: number, data: object) => api.patch(`/api/lms/chapters/${id}/`, data),
  deleteChapter: (id: number) => api.delete(`/api/lms/chapters/${id}/`),
  createTopic: (data: object) => api.post('/api/lms/topics/', data),
  updateTopic: (id: number, data: object) => api.patch(`/api/lms/topics/${id}/`, data),
  deleteTopic: (id: number) => api.delete(`/api/lms/topics/${id}/`),
  // Table-of-contents scan: photo -> background job -> text -> parsed outline -> apply.
  createTocJob: (bookId: number, form: FormData) =>
    api.post(`/api/lms/books/${bookId}/ocr_toc/`, form, { headers: { 'Content-Type': 'multipart/form-data' }, params: { async: '1' }, timeout: 120000 }),
  getTocJob: (jobId: string) => api.get(`/api/lms/toc-jobs/${jobId}/`, { timeout: 30000 }),
  parseToc: (bookId: number, data: object) => api.post(`/api/lms/books/${bookId}/parse_toc/`, data),
  applyToc: (bookId: number, data: object) => api.post(`/api/lms/books/${bookId}/apply_toc/`, data),
  deleteBook: (id: number) => api.delete(`/api/lms/books/${id}/`),
  // Contents typed or pasted: rule-based split (parse_toc, parse_toc_stream above 50 KB), or the AI outline
  // (suggest_toc reads the raw text and answers chapters, topics and a confidence). Same calls as the web.
  parseTocStream: (bookId: number, data: object) => api.post(`/api/lms/books/${bookId}/parse_toc_stream/`, data, { timeout: 120000 }),
  suggestToc: (bookId: number, data: object) => api.post(`/api/lms/books/${bookId}/suggest_toc/`, data, { timeout: 120000 }),
  getSyllabusProgress: (params?: Record<string, unknown>) => api.get('/api/lms/books/syllabus_progress/', { params }),
  // Topic content: sub-topic text and minutes, and the topic's content blocks with revisions and tags.
  updateSubtopic: (id: number, data: object) => api.patch(`/api/lms/subtopics/${id}/`, data),
  getContentBlocks: (params?: Record<string, unknown>) => api.get('/api/lms/content-blocks/', { params }),
  createContentBlock: (data: object) => api.post('/api/lms/content-blocks/', data),
  updateContentBlock: (id: number, data: object) => api.patch(`/api/lms/content-blocks/${id}/`, data),
  deleteContentBlock: (id: number) => api.delete(`/api/lms/content-blocks/${id}/`),
  getContentBlockRevisions: (id: number) => api.get(`/api/lms/content-blocks/${id}/revisions/`),
  restoreContentBlockRevision: (id: number, revisionId: number) =>
    api.post(`/api/lms/content-blocks/${id}/restore/`, {}, { params: { revision_id: revisionId } }),
  addContentBlockTag: (id: number, tagId: number, remove = false) =>
    api.post(`/api/lms/content-blocks/${id}/add_tag/`, { tag_id: tagId, ...(remove ? { remove: true } : {}) }),
  semanticSearchContentBlocks: (params?: Record<string, unknown>) => api.get('/api/lms/content-blocks/semantic_search/', { params }),
  getTags: (params?: Record<string, unknown>) => api.get('/api/lms/tags/', { params }),
  createTag: (data: object) => api.post('/api/lms/tags/', data),
  getAssignments: (params?: Record<string, unknown>) =>
    api.get('/api/lms/assignments/', { params }),
  getAssignment: (id: number) =>
    api.get(`/api/lms/assignments/${id}/`),
  createAssignment: (data: Record<string, unknown>) =>
    api.post('/api/lms/assignments/', data),
  updateAssignment: (id: number, data: Record<string, unknown>) =>
    api.patch(`/api/lms/assignments/${id}/`, data),
  deleteAssignment: (id: number) =>
    api.delete(`/api/lms/assignments/${id}/`),
  publishAssignment: (id: number) =>
    api.post(`/api/lms/assignments/${id}/publish/`),
  closeAssignment: (id: number) =>
    api.post(`/api/lms/assignments/${id}/close/`),
  getSubmissions: (params?: Record<string, unknown>) =>
    api.get('/api/lms/submissions/', { params }),
  gradeSubmission: (id: number, data: Record<string, unknown>) =>
    api.patch(`/api/lms/submissions/${id}/grade/`, data),
  returnSubmission: (id: number) =>
    api.post(`/api/lms/submissions/${id}/return/`),
};

// ─── Sessions API (academic years, session classes, enrolments, calendar) ───

export const sessionsApi = {
  // Calendar entries: events and OFF days. Writing is for admin and principal.
  getCalendarEntries: (params?: Record<string, unknown>) => api.get('/api/sessions/calendar-entries/', { params }),
  createCalendarEntry: (data: object) => api.post('/api/sessions/calendar-entries/', data),
  updateCalendarEntry: (id: number, data: object) => api.patch(`/api/sessions/calendar-entries/${id}/`, data),
  deleteCalendarEntry: (id: number) => api.delete(`/api/sessions/calendar-entries/${id}/`),
  getAcademicYears: (params?: Record<string, unknown>) =>
    api.get('/api/sessions/academic-years/', { params }),
  getSessionClasses: (params?: Record<string, unknown>) =>
    api.get('/api/sessions/session-classes/', { params }),
  createSessionClass: (data: object) => api.post('/api/sessions/session-classes/', data),
  updateSessionClass: (id: number, data: object) => api.patch(`/api/sessions/session-classes/${id}/`, data),
  deleteSessionClass: (id: number) => api.delete(`/api/sessions/session-classes/${id}/`),
  // Creates this year's sections from the master classes (existing ones are left alone).
  initializeSessionClasses: (data: object) => api.post('/api/sessions/session-classes/initialize/', data),
  // Students of this section's master class with no section this year all move into this section.
  assignUnassignedToSessionClass: (id: number) => api.post(`/api/sessions/session-classes/${id}/assign-unassigned/`),
  getEnrollments: (params?: Record<string, unknown>) =>
    api.get('/api/sessions/enrollments/', { params }),
  getTerms: (params?: Record<string, unknown>) =>
    api.get('/api/sessions/terms/', { params }),
  // Academic year and term management (admin and principal; the server refuses the rest).
  createAcademicYear: (data: object) => api.post('/api/sessions/academic-years/', data),
  updateAcademicYear: (id: number, data: object) => api.patch(`/api/sessions/academic-years/${id}/`, data),
  deleteAcademicYear: (id: number) => api.delete(`/api/sessions/academic-years/${id}/`),
  setCurrentYear: (id: number, data: object) => api.post(`/api/sessions/academic-years/${id}/set_current/`, data),
  getYearSummary: (id: number) => api.get(`/api/sessions/academic-years/${id}/summary/`),
  createTerm: (data: object) => api.post('/api/sessions/terms/', data),
  updateTerm: (id: number, data: object) => api.patch(`/api/sessions/terms/${id}/`, data),
  deleteTerm: (id: number) => api.delete(`/api/sessions/terms/${id}/`),
  importTermsPreview: (data: object) => api.post('/api/sessions/terms/import-preview/', data),
  importTermsApply: (data: object) => api.post('/api/sessions/terms/import-apply/', data),
  getCalendarMonthView: (params?: Record<string, unknown>) =>
    api.get('/api/sessions/calendar-entries/month-view/', { params }),
  // Preview (changes nothing) or apply new roll numbers for one section's students. Admin and principal only.
  renumberSection: (sessionClassId: number, data: object) => api.post(`/api/sessions/session-classes/${sessionClassId}/renumber/`, data),
  getCalendarDayStatus: (params?: Record<string, unknown>) =>
    api.get('/api/sessions/calendar-entries/day-status/', { params }),
  // Retention, attendance, fee collection and pass rate for a year, with a rule-based summary.
  getSessionHealth: (params?: Record<string, unknown>) => api.get('/api/sessions/health/', { params }),
  // The AI-written version of that summary; cached on the server, fetched after the numbers so the home never waits on it.
  getSessionHealthAISummary: (params?: Record<string, unknown>) => api.get('/api/sessions/health/ai-summary/', { params }),
};

// ─── Bootstrap API (one-request dashboards) ─────────────────────────────────

// Rule-based notices for the dashboard (the same endpoint the web home uses).
export const tasksApi = {
  getAIInsights: (params?: Record<string, unknown>) => api.get('/api/tasks/ai-insights/', { params }),
  // The signed-in person's background jobs from the last 24 hours (payslips, fee generation, report PDFs...).
  getMyTasks: () => api.get('/api/tasks/tasks/'),
  cancelTask: (celeryTaskId: string) => api.post(`/api/tasks/tasks/${celeryTaskId}/cancel/`),
};

export const bootstrapApi = {
  // sections: comma-separated, any of attendance,hr,finance,admissions,transport,library,hostel,inventory
  getAdminDashboard: (params?: Record<string, unknown>) =>
    api.get('/api/bootstrap/admin-dashboard/', { params }),
  // Admissions, departures, books, question bank and lesson plan counts. School admin and principal only.
  getLeadershipAcademicInsights: (params?: Record<string, unknown>) =>
    api.get('/api/bootstrap/leadership-academic-insights/', { params }),
  // The teacher Home in one request; each section is the answer its own endpoint gives, or null.
  getTeacherDashboard: (params?: Record<string, unknown>) =>
    api.get('/api/bootstrap/teacher-dashboard/', { params }),
};

// ─── Students API ────────────────────────────────────────────────────────────

export const studentsApi = {
  getStudents: (params?: Record<string, unknown>) =>
    api.get('/api/students/', { params }),
  getStudent: (id: number) =>
    api.get(`/api/students/${id}/`),
  createStudent: (data: Record<string, unknown>) =>
    api.post('/api/students/', data),
  updateStudent: (id: number, data: Record<string, unknown>) =>
    api.patch(`/api/students/${id}/`, data),
  // Soft delete: hides the student; the records stay and the student can be restored. The reason is required.
  deleteStudent: (id: number, reason: string) =>
    api.delete(`/api/students/${id}/`, { data: { reason } }),
  getDeletedStudents: () => api.get('/api/students/deleted/'),
  restoreStudent: (id: number, data: Record<string, unknown>) => api.post(`/api/students/${id}/restore/`, data),
  // Soft delete for up to 100 students at once; returns { deleted: ids, skipped: [{ id, name, detail }] }. Admin and principal.
  bulkDeleteStudents: (data: { student_ids: number[]; reason: string }) => api.post('/api/students/bulk_delete/', data),
  getReclassifyPreview: (id: number, params: Record<string, unknown>) => api.get(`/api/students/${id}/reclassify-preview/`, { params }),
  reclassifyStudent: (id: number, data: Record<string, unknown>) => api.post(`/api/students/${id}/reclassify/`, data),
  getDocuments: (id: number) => api.get(`/api/students/${id}/documents/`),
  deleteDocument: (id: number, docId: number) => api.delete(`/api/students/${id}/documents/${docId}/`),
  // Image-only upload: the server stores the file, makes the record and reads it ({duplicate, document}).
  scanDocument: (id: number, form: FormData) => api.post(`/api/students/${id}/documents/scan/`, form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  rescanDocument: (id: number, docId: number) => api.post(`/api/students/${id}/documents/${docId}/rescan/`),
  updateDocumentDetails: (id: number, docId: number, data: object) => api.patch(`/api/students/${id}/documents/${docId}/`, data),
  // Status and history (admin and principal): which outcomes are allowed, Graduated or Repeat, enrollment history.
  getRemovalPreview: (id: number) => api.get(`/api/students/${id}/removal-preview/`),
  setOutcome: (id: number, data: Record<string, unknown>) => api.post(`/api/students/${id}/outcome/`, data),
  // A portal login for the student (admin and principal). 400 with { error } for a taken username or an existing login.
  // Logins for several students with one shared starting password; answers with created, skipped and errors.
  bulkCreateAccounts: (data: Record<string, unknown>) => api.post('/api/students/bulk-create-accounts/', data),
  createUserAccount: (id: number, data: Record<string, unknown>) => api.post(`/api/students/${id}/create-user-account/`, data),
  getEnrollmentHistory: (id: number) => api.get(`/api/students/${id}/enrollment_history/`),
  uploadPhoto: (id: number, form: FormData) =>
    api.post(`/api/students/${id}/upload_photo/`, form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  removePhoto: (id: number) =>
    api.post(`/api/students/${id}/remove_photo/`),
  getProfileSummary: (id: number) =>
    api.get(`/api/students/${id}/profile_summary/`),
  // The risk profile the server works out for one student (fee detail left out for roles that cannot see fees).
  getAIProfile: (id: number) => api.get(`/api/students/${id}/ai-profile/`),
  // Skills and behaviour ratings recorded at an earlier branch (read-only); an empty list for a student who never moved.
  getEarlierAssessments: (id: number) => api.get(`/api/students/${id}/earlier_assessments/`),
  getAttendanceHistory: (id: number, params?: Record<string, unknown>) =>
    api.get(`/api/students/${id}/attendance_history/`, { params }),
  getFeeLedger: (id: number) =>
    api.get(`/api/students/${id}/fee_ledger/`),
  getExamResults: (id: number) =>
    api.get(`/api/students/${id}/exam_results/`),
};

// ─── Classes API ─────────────────────────────────────────────────────────────

export const classesApi = {
  getClasses: (params?: Record<string, unknown>) =>
    api.get('/api/classes/', { params }),
  // Class setup (admin and principal).
  createClass: (data: object) => api.post('/api/classes/', data),
  updateClass: (id: number, data: object) => api.patch(`/api/classes/${id}/`, data),
  deleteClass: (id: number) => api.delete(`/api/classes/${id}/`),
};

// ─── Finance API ─────────────────────────────────────────────────────────────

export const financeApi = {
  // Fee Payments
  getFeePayments: (params?: Record<string, unknown>) =>
    api.get('/api/finance/fee-payments/', { params }),
  // A4 fee vouchers (School copy | Student copy, 3 students per page) for the month.
  downloadFeeVouchers: (params: Record<string, unknown>) =>
    api.get('/api/finance/fee-payments/vouchers/', { params, responseType: 'arraybuffer', timeout: 60000 }),
  // The same vouchers as data, for the in-app preview, and the school's voucher settings (due day).
  previewFeeVouchers: (params: Record<string, unknown>) =>
    api.get('/api/finance/fee-payments/vouchers/', { params: { ...params, format: 'json' } }),
  // One batch of missing Kuickpay numbers for these vouchers; repeat until `remaining` is 0.
  issueVoucherNumbers: (params: Record<string, unknown>) =>
    api.post('/api/finance/fee-payments/voucher_numbers/', null, { params, timeout: 60000 }),
  getVoucherSettings: () => api.get('/api/finance/voucher-settings/'),
  // Admin and principal only (the server refuses everyone else); send just what changed.
  updateVoucherSettings: (data: object) => api.put('/api/finance/voucher-settings/', data),
  // A made-up voucher drawn by the real printer code with these (unsaved) settings.
  downloadSampleVoucher: (data: object) =>
    api.post('/api/finance/voucher-settings/sample/', data, { responseType: 'arraybuffer', timeout: 60000 }),
  // The server reads the QR code in the picture; the picture itself is not kept. Both return the settings.
  uploadVoucherQr: (form: FormData) =>
    api.post('/api/finance/voucher-settings/qr/', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  removeVoucherQr: (account: number) => api.delete('/api/finance/voucher-settings/qr/', { params: { account } }),
  createFeeEnrollment: (data: object) => api.post('/api/finance/fee-enrollments/', data),
  // Permanent delete of one fee record. The phone offers it only for a record with nothing paid.
  deleteFeePayment: (id: number) => api.delete(`/api/finance/fee-payments/${id}/`),
  // Many records at once. Both answer with how many they changed and any records they could not.
  bulkUpdatePayments: (data: object) => api.post('/api/finance/fee-payments/bulk_update/', data),
  bulkDeletePayments: (data: object) => api.post('/api/finance/fee-payments/bulk_delete/', data),
  recordPayment: (id: number, data: Record<string, unknown>) =>
    api.patch(`/api/finance/fee-payments/${id}/`, data),
  getAccounts: (params?: Record<string, unknown>) =>
    api.get('/api/finance/accounts/', { params }),
  // Account management (admin and principal; the server refuses the rest).
  createAccount: (data: object) => api.post('/api/finance/accounts/', data),
  // include_inactive: the server's detail lookup skips switched-off accounts unless it is set, so without it an
  // inactive account could be neither re-activated nor deleted (404).
  updateAccount: (id: number, data: object) => api.patch(`/api/finance/accounts/${id}/`, data, { params: { include_inactive: true } }),
  deleteAccount: (id: number) => api.delete(`/api/finance/accounts/${id}/`, { params: { include_inactive: true } }),
  // Category management: the same calls the web manager modals make.
  getExpenseCategories: (params?: Record<string, unknown>) => api.get('/api/finance/expense-categories/', { params }),
  createExpenseCategory: (data: object) => api.post('/api/finance/expense-categories/', data),
  updateExpenseCategory: (id: number, data: object) => api.patch(`/api/finance/expense-categories/${id}/`, data),
  deleteExpenseCategory: (id: number) => api.delete(`/api/finance/expense-categories/${id}/`),
  getIncomeCategories: (params?: Record<string, unknown>) => api.get('/api/finance/income-categories/', { params }),
  createIncomeCategory: (data: object) => api.post('/api/finance/income-categories/', data),
  updateIncomeCategory: (id: number, data: object) => api.patch(`/api/finance/income-categories/${id}/`, data),
  deleteIncomeCategory: (id: number) => api.delete(`/api/finance/income-categories/${id}/`),
  updateMonthlyCategory: (id: number, data: object) => api.patch(`/api/finance/monthly-categories/${id}/`, data),
  deleteMonthlyCategory: (id: number) => api.delete(`/api/finance/monthly-categories/${id}/`),
  getMonthlyCategorySuggestions: () => api.get('/api/finance/monthly-categories/suggestions/'),
  updateAnnualCategory: (id: number, data: object) => api.patch(`/api/finance/annual-categories/${id}/`, data),
  deleteAnnualCategory: (id: number) => api.delete(`/api/finance/annual-categories/${id}/`),
  getAnnualCategorySuggestions: () => api.get('/api/finance/annual-categories/suggestions/'),
  // Optional (enrolled-only) fees: who takes Robotics/Karate/... and from when.
  getFeeEnrollments: (params?: Record<string, unknown>) => api.get('/api/finance/fee-enrollments/', { params }),
  bulkEnrollFees: (data: object) => api.post('/api/finance/fee-enrollments/bulk_enroll/', data),
  endFeeEnrollments: (data: object) => api.post('/api/finance/fee-enrollments/end/', data),
  // The canonical summary the web Fee Overview uses: totals plus by category and by class.
  getFeeSummary: (params?: Record<string, unknown>) => api.get('/api/finance/fee-payments/fee_summary/', { params }),
  getMonthlySummary: (params?: Record<string, unknown>) =>
    api.get('/api/finance/fee-payments/monthly_summary/', { params }),
  // Admins with several schools: every school plus a combined `grand` total.
  getMonthlySummaryAll: (params?: Record<string, unknown>) =>
    api.get('/api/finance/fee-payments/monthly_summary_all/', { params }),
  // Fee record generation (admin and principal): preview first, then create real fee rows.
  previewGeneration: (params?: Record<string, unknown>) =>
    api.get('/api/finance/fee-payments/preview_generation/', { params }),
  generateMonthly: (data: object) => api.post('/api/finance/fee-payments/generate_monthly/', data),
  // Kuickpay numbers for a month's records, in batches (batch_offset), after generate_monthly.
  issueKuickpayBills: (data: object) => api.post('/api/finance/fee-payments/issue_kuickpay_bills/', data),
  generateAnnualFees: (data: object) => api.post('/api/finance/fee-payments/generate_annual_fees/', data),
  generateSingleFee: (data: object) => api.post('/api/finance/fee-payments/generate_single/', data),
  // What the fee structure gives a student for a fee type and category: { amount, source }.
  resolveFeeAmount: (params?: Record<string, unknown>) => api.get('/api/finance/fee-payments/resolve_amount/', { params }),
  // Fee structure (admin and principal write; the server replaces a class's charge per category)
  getFeeStructures: (params?: Record<string, unknown>) =>
    api.get('/api/finance/fee-structures/', { params }),
  bulkSetFeeStructures: (data: object) =>
    api.post('/api/finance/fee-structures/bulk_set/', data),
  // Stops one class charge: the server's own way of retiring a charge (is_active off); fee records already made stay as they are.
  retireFeeStructure: (id: number) => api.patch(`/api/finance/fee-structures/${id}/`, { is_active: false }),
  // Amounts for single students in one class, replacing only the students sent.
  bulkSetStudentFeeStructures: (data: object) =>
    api.post('/api/finance/fee-structures/bulk_set_students/', data),
  getMonthlyCategories: (params?: Record<string, unknown>) =>
    api.get('/api/finance/monthly-categories/', { params }),
  createMonthlyCategory: (data: object) =>
    api.post('/api/finance/monthly-categories/', data),
  getAnnualCategories: (params?: Record<string, unknown>) =>
    api.get('/api/finance/annual-categories/', { params }),
  createAnnualCategory: (data: object) =>
    api.post('/api/finance/annual-categories/', data),
  getAccountLedger: (params?: Record<string, unknown>, schoolId?: number | null) =>
    api.get('/api/finance/accounts/ledger/', { params, ...(schoolId ? { headers: { 'X-School-ID': String(schoolId) } } : {}) }),
  getAccountBalances: (params?: Record<string, unknown>) =>
    api.get('/api/finance/accounts/balances/', { params }),
  // Admins with several schools: balances grouped per school plus the organisation's shared accounts.
  getAccountBalancesAll: (params?: Record<string, unknown>) =>
    api.get('/api/finance/accounts/balances_all/', { params }),
  // Transfers between accounts and month closing (admin and principal; finance managers are read-only).
  getTransfers: (params?: Record<string, unknown>) =>
    api.get('/api/finance/transfers/', { params }),
  createTransfer: (data: object) => api.post('/api/finance/transfers/', data),
  updateTransfer: (id: number, data: object) => api.patch(`/api/finance/transfers/${id}/`, data),
  deleteTransfer: (id: number) => api.delete(`/api/finance/transfers/${id}/`),
  getClosings: () => api.get('/api/finance/accounts/closings/'),
  closeMonth: (data: { year: number; month: number; notes?: string }) =>
    api.post('/api/finance/accounts/close_month/', data),
  getRecentEntries: (params?: Record<string, unknown>) =>
    api.get('/api/finance/accounts/recent_entries/', { params }),

  // Expenses
  getExpenses: (params?: Record<string, unknown>) =>
    api.get('/api/finance/expenses/', { params }),
  createExpense: (data: Record<string, unknown>) =>
    api.post('/api/finance/expenses/', data),
  updateExpense: (id: number, data: Record<string, unknown>) =>
    api.patch(`/api/finance/expenses/${id}/`, data),
  deleteExpense: (id: number) =>
    api.delete(`/api/finance/expenses/${id}/`),

  // Other Income
  getOtherIncome: (params?: Record<string, unknown>) =>
    api.get('/api/finance/other-income/', { params }),
  createOtherIncome: (data: Record<string, unknown>) =>
    api.post('/api/finance/other-income/', data),
  updateOtherIncome: (id: number, data: Record<string, unknown>) =>
    api.patch(`/api/finance/other-income/${id}/`, data),
  // The server lets only an admin or the person who recorded the entry delete it, and refuses a closed month.
  deleteOtherIncome: (id: number) => api.delete(`/api/finance/other-income/${id}/`),

  // Reports
  getFinanceSummary: (params?: Record<string, unknown>) =>
    api.get('/api/finance/reports/', { params }),
  getMonthlyTrend: (params?: Record<string, unknown>) =>
    api.get('/api/finance/reports/', { params: { ...params, type: 'monthly_trend' } }),
  getExpenseCategorySummary: (params?: Record<string, unknown>) =>
    api.get('/api/finance/expenses/category_summary/', { params }),
  // Server-made files, read as bytes so they can be written to the phone and shared.
  exportLedgerPdf: (params?: Record<string, unknown>) =>
    api.get('/api/finance/accounts/export-ledger-pdf/', { params, responseType: 'arraybuffer' }),
  exportLedger: (params?: Record<string, unknown>) =>
    api.get('/api/finance/accounts/export-ledger/', { params, responseType: 'arraybuffer' }),

  // AI Chat
  sendChatMessage: (data: Record<string, unknown>) =>
    api.post('/api/finance/ai-chat/', data),
  getChatHistory: () =>
    api.get('/api/finance/ai-chat/'),
  clearChatHistory: () =>
    api.delete('/api/finance/ai-chat/'),
};

// ─── Reports API (server-generated PDFs, the same ones the web downloads) ─────

export const lettersApi = {
  getLetters: (params?: Record<string, unknown>) => api.get('/api/reports/custom-letters/', { params }),
  createLetter: (data: object) => api.post('/api/reports/custom-letters/', data),
  updateLetter: (id: number, data: object) => api.put(`/api/reports/custom-letters/${id}/`, data),
  deleteLetter: (id: number) => api.delete(`/api/reports/custom-letters/${id}/`),
  getTemplates: () => api.get('/api/reports/custom-letters/templates/'),
  prefill: (data: object) => api.post('/api/reports/custom-letters/prefill/', data),
  generatePdf: (data: object) => api.post('/api/reports/custom-letters/generate-pdf/', data, { responseType: 'arraybuffer' }),
  // The server writes the subject and body from a description; it answers with a template when the AI is down.
  aiDraft: (data: object) => api.post('/api/reports/custom-letters/ai-draft/', data, { timeout: 60000 }),
};

// Insight cards (admin and principal): the same four risk scans the web pages use.
export const insightsApi = {
  studentRisk: (params?: Record<string, unknown>) => api.get('/api/sessions/student-risk-score/', { params }),
  attendanceRisk: (params?: Record<string, unknown>) => api.get('/api/sessions/attendance-risk/', { params }),
  academicRisk: (params?: Record<string, unknown>) => api.get('/api/examinations/academic-risk/', { params }),
  staffRisk: (params?: Record<string, unknown>) => api.get('/api/hr/staff-risk/', { params }),
};

export const reportsApi = {
  generateInstant: (data: object) =>
    api.post('/api/reports/generate-instant/', data, { responseType: 'arraybuffer' }),
  // View-only student progress report (same data as the PDF); every role, server-scoped.
  getStudentReport: (params: Record<string, unknown>) => api.get('/api/reports/student-report/', { params }),
  // Stored reports (admin and principal only): the 50 newest, and one file by id.
  getList: () => api.get('/api/reports/list/'),
  download: (id: number) => api.get(`/api/reports/${id}/download/`, { responseType: 'arraybuffer' }),
};

// ─── Discounts and scholarships (admin and principal only) ───────────────────

export const discountApi = {
  getDiscounts: (params?: Record<string, unknown>) => api.get('/api/finance/discounts/', { params }),
  createDiscount: (data: object) => api.post('/api/finance/discounts/', data),
  updateDiscount: (id: number, data: object) => api.patch(`/api/finance/discounts/${id}/`, data),
  deleteDiscount: (id: number) => api.delete(`/api/finance/discounts/${id}/`),
  getScholarships: (params?: Record<string, unknown>) => api.get('/api/finance/scholarships/', { params }),
  createScholarship: (data: object) => api.post('/api/finance/scholarships/', data),
  updateScholarship: (id: number, data: object) => api.patch(`/api/finance/scholarships/${id}/`, data),
  deleteScholarship: (id: number) => api.delete(`/api/finance/scholarships/${id}/`),
  getStudentDiscounts: (params?: Record<string, unknown>) => api.get('/api/finance/student-discounts/', { params }),
  assignDiscount: (data: object) => api.post('/api/finance/student-discounts/', data),
  bulkAssign: (data: object) => api.post('/api/finance/student-discounts/bulk_assign/', data),
  removeStudentDiscount: (id: number) => api.delete(`/api/finance/student-discounts/${id}/`),
};

// ─── HR API ──────────────────────────────────────────────────────────────────

export const hrApi = {
  getDashboardStats: () =>
    api.get('/api/hr/staff/dashboard_stats/'),
  getStaff: (params?: Record<string, unknown>) =>
    api.get('/api/hr/staff/', { params }),
  getStaffMember: (id: number) =>
    api.get(`/api/hr/staff/${id}/`),
  // Staff directory writes (admin and principal). Delete only deactivates; reactivate undoes it.
  getNextEmployeeId: () => api.get('/api/hr/staff/next-employee-id/'),
  createStaff: (data: object) => api.post('/api/hr/staff/', data),
  updateStaff: (id: number, data: object) => api.patch(`/api/hr/staff/${id}/`, data),
  deleteStaff: (id: number) => api.delete(`/api/hr/staff/${id}/`),
  reactivateStaff: (id: number) => api.post(`/api/hr/staff/${id}/reactivate/`),
  // Staff photo (admin and principal): upload or replace, and remove.
  uploadStaffPhoto: (id: number, form: FormData) =>
    api.post(`/api/hr/staff/${id}/upload_photo/`, form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  removeStaffPhoto: (id: number) => api.post(`/api/hr/staff/${id}/remove_photo/`),
  // Sign-in accounts of staff (admin and principal): the server refuses roles above the caller's.
  createStaffAccount: (id: number, data: object) => api.post(`/api/hr/staff/${id}/create-user-account/`, data),
  linkStaffAccount: (id: number, data: object) => api.post(`/api/hr/staff/${id}/link-user-account/`, data),
  unlinkStaffAccount: (id: number) => api.post(`/api/hr/staff/${id}/unlink-user-account/`),
  updateStaffRole: (id: number, data: object) => api.post(`/api/hr/staff/${id}/update-user-role/`, data),
  bulkCreateStaffAccounts: (data: object) => api.post('/api/hr/staff/bulk-create-accounts/', data),
  getDepartments: (params?: Record<string, unknown>) => api.get('/api/hr/departments/', { params }),
  createDepartment: (data: object) => api.post('/api/hr/departments/', data),
  updateDepartment: (id: number, data: object) => api.patch(`/api/hr/departments/${id}/`, data),
  deleteDepartment: (id: number) => api.delete(`/api/hr/departments/${id}/`),
  getDesignations: (params?: Record<string, unknown>) => api.get('/api/hr/designations/', { params }),
  createDesignation: (data: object) => api.post('/api/hr/designations/', data),
  updateDesignation: (id: number, data: object) => api.patch(`/api/hr/designations/${id}/`, data),
  deleteDesignation: (id: number) => api.delete(`/api/hr/designations/${id}/`),
  createLeavePolicy: (data: object) => api.post('/api/hr/leave-policies/', data),
  updateLeavePolicy: (id: number, data: object) => api.patch(`/api/hr/leave-policies/${id}/`, data),
  deleteLeavePolicy: (id: number) => api.delete(`/api/hr/leave-policies/${id}/`),
  getQualifications: (params?: Record<string, unknown>) => api.get('/api/hr/qualifications/', { params }),
  createQualification: (data: object) => api.post('/api/hr/qualifications/', data),
  updateQualification: (id: number, data: object) => api.patch(`/api/hr/qualifications/${id}/`, data),
  deleteQualification: (id: number) => api.delete(`/api/hr/qualifications/${id}/`),
  // A document is added through scan/ (photo in, record read from it); details are edited as JSON.
  getDocuments: (params?: Record<string, unknown>) => api.get('/api/hr/documents/', { params }),
  updateDocument: (id: number, data: object) => api.patch(`/api/hr/documents/${id}/`, data),
  deleteDocument: (id: number) => api.delete(`/api/hr/documents/${id}/`),
  // Image-only upload for a staff member (staff_member + file): {duplicate, document}.
  scanDocument: (form: FormData) => api.post('/api/hr/documents/scan/', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  rescanDocument: (id: number) => api.post(`/api/hr/documents/${id}/rescan/`),
  getLeaveApplications: (params?: Record<string, unknown>) =>
    api.get('/api/hr/leave-applications/', { params }),
  getLeavePolicies: (params?: Record<string, unknown>) =>
    api.get('/api/hr/leave-policies/', { params }),
  createLeaveApplication: (data: Record<string, unknown>) =>
    api.post('/api/hr/leave-applications/', data),
  cancelLeave: (id: number) =>
    api.post(`/api/hr/leave-applications/${id}/cancel/`),
  getLeaveBalance: (staffMemberId: number) =>
    api.get('/api/hr/leave-applications/leave_balance/', { params: { staff_member: staffMemberId } }),
  getStaffAttendance: (params?: Record<string, unknown>) =>
    api.get('/api/hr/attendance/', { params }),
  getAttendanceSummary: (params?: Record<string, unknown>) =>
    api.get('/api/hr/attendance/summary/', { params }),
  // A whole month day by day with the change from the month before, and the same as a PDF.
  getStaffAttendanceMonth: (params: Record<string, unknown>) =>
    api.get('/api/hr/attendance/month/', { params }),
  exportStaffAttendanceMonth: (params: Record<string, unknown>) =>
    api.get('/api/hr/attendance/month_export/', { params, responseType: 'arraybuffer', timeout: 60000 }),
  // Admin and principal mark the whole day in one call; the server turns an OFF day into On leave.
  bulkMarkAttendance: (data: Record<string, unknown>) =>
    api.post('/api/hr/attendance/bulk_mark/', data),
  approveLeave: (id: number, data?: Record<string, unknown>) =>
    api.post(`/api/hr/leave-applications/${id}/approve/`, data),
  rejectLeave: (id: number, data?: Record<string, unknown>) =>
    api.post(`/api/hr/leave-applications/${id}/reject/`, data),
  // Own payslips only: the server scopes every non-admin role to their own record.
  getPayslips: (params?: Record<string, unknown>) =>
    api.get('/api/hr/payslips/', { params }),
  // Payroll (admin and principal): generation, approval, payment, salary structures.
  // Net pay for the last few months for every staff member, in one request (for the trend in a payslip).
  getNetPayHistory: (params?: Record<string, unknown>) => api.get('/api/hr/payslips/net_pay_history/', { params }),
  getPayrollSummary: (params?: Record<string, unknown>) =>
    api.get('/api/hr/payslips/payroll_summary/', { params }),
  generatePayslips: (data: object) => api.post('/api/hr/payslips/generate_payslips/', data),
  approvePayslip: (id: number) => api.post(`/api/hr/payslips/${id}/approve/`),
  markPayslipPaid: (id: number, data: object) => api.post(`/api/hr/payslips/${id}/mark_paid/`, data),
  deletePayslip: (id: number) => api.delete(`/api/hr/payslips/${id}/`),
  // Several at once (admin and principal): the server skips any that are in the wrong state and says how many.
  bulkApprovePayslips: (data: object) => api.post('/api/hr/payslips/bulk_approve/', data),
  bulkMarkPayslipsPaid: (data: object) => api.post('/api/hr/payslips/bulk_mark_paid/', data),
  bulkDeletePayslips: (data: object) => api.post('/api/hr/payslips/bulk_delete/', data),
  downloadPayslipPdf: (id: number) => api.get(`/api/hr/payslips/${id}/download-pdf/`, { responseType: 'arraybuffer' }),
  getAppraisals: (params?: Record<string, unknown>) => api.get('/api/hr/appraisals/', { params }),
  createAppraisal: (data: object) => api.post('/api/hr/appraisals/', data),
  updateAppraisal: (id: number, data: object) => api.patch(`/api/hr/appraisals/${id}/`, data),
  deleteAppraisal: (id: number) => api.delete(`/api/hr/appraisals/${id}/`),
  getSalaryStructures: (params?: Record<string, unknown>) => api.get('/api/hr/salary-structures/', { params }),
  createSalaryStructure: (data: object) => api.post('/api/hr/salary-structures/', data),
  updateSalaryStructure: (id: number, data: object) => api.patch(`/api/hr/salary-structures/${id}/`, data),
  deleteSalaryStructure: (id: number) => api.delete(`/api/hr/salary-structures/${id}/`),
};

// ─── Inventory API ───────────────────────────────────────────────────────────
// Admin and principal write; finance manager reads; teacher and staff only list their own assignments.

// Teacher performance report (docs/TEACHER_PERFORMANCE_PLAN.md). params: { start, end } as YYYY-MM-DD.
export const teacherPerformanceApi = {
  getReport: (params: { start: string; end: string }) => api.get('/api/hr/teacher-performance/', { params }),
  getTeacher: (staffId: number, params: { start: string; end: string }) =>
    api.get(`/api/hr/teacher-performance/${staffId}/`, { params }),
  getMine: (params: { start: string; end: string }) => api.get('/api/hr/teacher-performance/my/', { params }),
  getExplainer: () => api.get('/api/hr/teacher-performance/explainer/', { params: { include_mine: 0 } }),
  exportReport: (data: { start: string; end: string; format: 'PDF' | 'XLSX' }) =>
    api.post('/api/hr/teacher-performance/export/', data, { responseType: 'arraybuffer', timeout: 60000 }),
};

export const inventoryApi = {
  getDashboard: () => api.get('/api/inventory/dashboard/'),
  getCategories: (params?: Record<string, unknown>) => api.get('/api/inventory/categories/', { params }),
  createCategory: (data: object) => api.post('/api/inventory/categories/', data),
  getVendors: (params?: Record<string, unknown>) => api.get('/api/inventory/vendors/', { params }),
  createVendor: (data: object) => api.post('/api/inventory/vendors/', data),
  // Deletes cascade on the server: a category takes its items with it, an item its movements and assignments.
  updateCategory: (id: number, data: object) => api.patch(`/api/inventory/categories/${id}/`, data),
  deleteCategory: (id: number) => api.delete(`/api/inventory/categories/${id}/`),
  updateVendor: (id: number, data: object) => api.patch(`/api/inventory/vendors/${id}/`, data),
  deleteVendor: (id: number) => api.delete(`/api/inventory/vendors/${id}/`),
  deleteItem: (id: number) => api.delete(`/api/inventory/items/${id}/`),
  getItems: (params?: Record<string, unknown>) => api.get('/api/inventory/items/', { params }),
  createItem: (data: object) => api.post('/api/inventory/items/', data),
  updateItem: (id: number, data: object) => api.patch(`/api/inventory/items/${id}/`, data),
  getAssignments: (params?: Record<string, unknown>) => api.get('/api/inventory/assignments/', { params }),
  createAssignment: (data: object) => api.post('/api/inventory/assignments/', data),
  returnItem: (id: number, data: object) => api.post(`/api/inventory/assignments/${id}/return/`, data),
  getTransactions: (params?: Record<string, unknown>) => api.get('/api/inventory/transactions/', { params }),
  createTransaction: (data: object) => api.post('/api/inventory/transactions/', data),
  getReorderPrediction: (params?: Record<string, unknown>) => api.get('/api/inventory/reorder-prediction/', { params }),
};

// ─── Admissions API ──────────────────────────────────────────────────────────
// Admin and principal only (the web route guard; the server refuses writes to anyone else).

export const admissionsApi = {
  getEnquiries: (params?: Record<string, unknown>) => api.get('/api/admissions/enquiries/', { params }),
  getStatusCounts: () => api.get('/api/admissions/enquiries/status-counts/'),
  getEnquiry: (id: number) => api.get(`/api/admissions/enquiries/${id}/`),
  createEnquiry: (data: object) => api.post('/api/admissions/enquiries/', data),
  updateEnquiry: (id: number, data: object) => api.patch(`/api/admissions/enquiries/${id}/`, data),
  deleteEnquiry: (id: number) => api.delete(`/api/admissions/enquiries/${id}/`),
  updateStatus: (id: number, data: { status: string; note?: string }) =>
    api.patch(`/api/admissions/enquiries/${id}/update-status/`, data),
  batchConvert: (data: object) => api.post('/api/admissions/enquiries/batch-convert/', data),
  addNote: (enquiryId: number, data: object) => api.post(`/api/admissions/enquiries/${enquiryId}/notes/`, data),
  getFollowups: (type: 'today' | 'overdue') => api.get(`/api/admissions/followups/${type}/`),
  getConversionLikelihood: () => api.get('/api/admissions/conversion-likelihood/'),
};

// ─── School profile (admin and principal) ────────────────────────────────────

// Public: the front door needs them before anyone has signed in, so they send no token.
export const schoolDirectoryApi = {
  // Short timeouts: the person is waiting at the front door, and a slow server should say so.
  // The web's own public lookup; it returns the full record, so callers keep only code, name and logo.
  info: (code: string) => api.get('/api/schools/by-subdomain/', { params: { subdomain: code }, timeout: 10000 }),
  // Every active school's code, name and logo, for the name search. With the ETag of the copy the
  // phone already has, an unchanged list comes back as an empty 304.
  list: (etag?: string | null) => api.get('/api/schools/directory/', {
    timeout: 10000,
    headers: etag ? { 'If-None-Match': etag } : undefined,
    validateStatus: (s) => s === 200 || s === 304,
  }),
};

export const schoolsApi = {
  getMySchool: () => api.get('/api/schools/current/'),
  // Setup progress per module (steps done / total, with the web page that finishes each step). School admin only.
  getCompletion: () => api.get('/api/schools/completion/'),
  uploadAsset: (form: FormData) => api.post('/api/schools/upload_asset/', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  deleteAsset: (assetType: string) => api.delete('/api/schools/delete_asset/', { params: { asset_type: assetType } }),
  updateTimeZone: (timezone: string) => api.put('/api/schools/time_zone/', { timezone }),
  updateExamConfig: (data: object) => api.put('/api/schools/exam_config/', data),
  updateAttendanceConfig: (data: object) => api.put('/api/schools/attendance_config/', data),
};

export const usersApi = {
  getUsers: (params?: Record<string, unknown>) => api.get('/api/users/', { params }),
  // Users and roles of the school (admin and principal): the server refuses roles above the caller's.
  createUser: (data: object) => api.post('/api/users/', data),
  updateUser: (id: number, data: object) => api.patch(`/api/users/${id}/`, data),
  resetPassword: (id: number, data: object) => api.post(`/api/users/${id}/reset_password/`, data),
};

// ─── Academics API ───────────────────────────────────────────────────────────

export const academicsApi = {
  getClassSubjects: (params?: Record<string, unknown>) =>
    api.get('/api/academics/class-subjects/', { params }),
  getSubjects: (params?: Record<string, unknown>) =>
    api.get('/api/academics/subjects/', { params }),
  // Subjects, class subjects, class teachers and timetable editing (admin and principal write).
  createSubject: (data: object) => api.post('/api/academics/subjects/', data),
  // Several at once; the server skips a code the school already has.
  downloadTimetablePdf: (params: Record<string, unknown>) =>
    api.get('/api/academics/timetable-entries/download-pdf/', { params, responseType: 'arraybuffer' }),
  // Timetable helpers the web page uses (rule-based on the server; generation is not on the phone).
  getTimetableQualityScore: (classId: number) => api.get('/api/academics/timetable-entries/quality_score/', { params: { class_id: classId } }),
  checkTeacherConflicts: (params: Record<string, unknown>) => api.get('/api/academics/timetable-entries/teacher_conflicts/', { params }),
  suggestConflictResolution: (params: Record<string, unknown>) => api.get('/api/academics/timetable-entries/suggest_resolution/', { params }),
  suggestSubstitute: (params: Record<string, unknown>) => api.get('/api/academics/timetable-entries/suggest_substitute/', { params, timeout: 60000 }),
  splitTimetableForSections: (data: object) => api.post('/api/academics/timetable-entries/split_for_sections/', data),
  bulkCreateSubjects: (data: object) => api.post('/api/academics/subjects/bulk_create/', data),
  updateSubject: (id: number, data: object) => api.patch(`/api/academics/subjects/${id}/`, data),
  deleteSubject: (id: number) => api.delete(`/api/academics/subjects/${id}/`),
  createClassSubject: (data: object) => api.post('/api/academics/class-subjects/', data),
  updateClassSubject: (id: number, data: object) => api.patch(`/api/academics/class-subjects/${id}/`, data),
  deleteClassSubject: (id: number) => api.delete(`/api/academics/class-subjects/${id}/`),
  getClassTeachers: (params?: Record<string, unknown>) => api.get('/api/academics/class-teachers/', { params }),
  createClassTeacher: (data: object) => api.post('/api/academics/class-teachers/', data),
  updateClassTeacher: (id: number, data: object) => api.patch(`/api/academics/class-teachers/${id}/`, data),
  deleteClassTeacher: (id: number) => api.delete(`/api/academics/class-teachers/${id}/`),
  getTimetableSlots: (params?: Record<string, unknown>) => api.get('/api/academics/timetable-slots/', { params }),
  createTimetableSlot: (data: object) => api.post('/api/academics/timetable-slots/', data),
  updateTimetableSlot: (id: number, data: object) => api.patch(`/api/academics/timetable-slots/${id}/`, data),
  deleteTimetableSlot: (id: number) => api.delete(`/api/academics/timetable-slots/${id}/`),
  // Replaces one class day (or one section's override of it) with the entries sent.
  bulkSaveTimetable: (data: object) => api.post('/api/academics/timetable-entries/bulk_save/', data),
  // Drops a section's override of one day so it follows the shared timetable again.
  clearSectionTimetableDay: (data: { session_class: number; day: string }) => api.post('/api/academics/timetable-entries/clear_section_day/', data),
  getMyTimetable: (params?: Record<string, unknown>) =>
    api.get('/api/academics/timetable-entries/my_timetable/', { params }),
  getMyClassTeacherAssignments: (params?: Record<string, unknown>) =>
    api.get('/api/academics/class-teachers/my_classes/', { params }),
  getMySubjectAssignments: (params?: Record<string, unknown>) =>
    api.get('/api/academics/class-subjects/my_subject_assignments/', { params }),
  getMyStudentsAtRisk: (params?: Record<string, unknown>) =>
    api.get('/api/academics/class-teachers/my_students_at_risk/', { params }),
  getTimetableByClass: (classId: number, sessionClassId?: number | null) =>
    api.get('/api/academics/timetable-entries/by_class/', {
      params: { class_id: classId, ...(sessionClassId ? { session_class_id: sessionClassId } : {}) },
    }),
  sendChatMessage: (data: Record<string, unknown>) =>
    api.post('/api/academics/ai-chat/', data),
  getChatHistory: () =>
    api.get('/api/academics/ai-chat/'),
  clearChatHistory: () =>
    api.delete('/api/academics/ai-chat/'),
};

// ─── Examinations API ────────────────────────────────────────────────────────

export const examinationsApi = {
  getExamTypes: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/exam-types/', { params }),
  createExamType: (data: object) => api.post('/api/examinations/exam-types/', data),
  updateExamType: (id: number, data: object) => api.patch(`/api/examinations/exam-types/${id}/`, data),
  deleteExamType: (id: number) => api.delete(`/api/examinations/exam-types/${id}/`),
  getExamTypeExams: (id: number) => api.get(`/api/examinations/exam-types/${id}/exams/`),
  getGradeScales: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/grade-scales/', { params }),
  createGradeScale: (data: object) => api.post('/api/examinations/grade-scales/', data),
  updateGradeScale: (id: number, data: object) => api.patch(`/api/examinations/grade-scales/${id}/`, data),
  deleteGradeScale: (id: number) => api.delete(`/api/examinations/grade-scales/${id}/`),
  getExamSubjects: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/exam-subjects/', { params }),
  getMarks: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/marks/', { params }),
  // Marks per question: {rows, total_marks, ready}. Only for those who may enter the marks.
  getMarkingScheme: (examSubjectId: number) => api.get(`/api/examinations/exam-subjects/${examSubjectId}/marking-scheme/`),
  // Teachers: the classes and sections they teach, and the students to mark (subject teachers too).
  getMyMarksClasses: (params?: Record<string, unknown>) => api.get('/api/examinations/marks/my-classes/', { params }),
  getMarksRoster: (examSubjectId: number) => api.get(`/api/examinations/exam-subjects/${examSubjectId}/marks-roster/`),
  // 200 even when it skips rows it rejects: check `errors` in the body.
  bulkEntryMarks: (data: Record<string, unknown>) =>
    api.post('/api/examinations/marks/bulk_entry/', data),
  getExam: (id: number) => api.get(`/api/examinations/exams/${id}/`),
  getExams: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/exams/', { params }),
  // Bulk deletes (admin and principal): the server deletes the exams or groups with their subjects and marks.
  bulkDeleteExams: (ids: number[]) => api.post('/api/examinations/exams/bulk_delete/', { ids }),
  bulkDeleteExamGroups: (ids: number[]) => api.post('/api/examinations/exam-groups/bulk_delete/', { ids }),
  // Shrinks the group's exam period from either edge (the web date sheet's remove-row on the first or last day).
  updateExamGroup: (id: number, data: { start_date?: string; end_date?: string; auto_off_days?: boolean; off_after_last_paper?: boolean }) => api.patch(`/api/examinations/exam-groups/${id}/`, data),
  // One exam's subjects: marks and dates (edit), a subject added from the class, or one removed with its marks.
  createExamSubject: (data: object) => api.post('/api/examinations/exam-subjects/', data),
  updateExamSubject: (id: number, data: object) => api.patch(`/api/examinations/exam-subjects/${id}/`, data),
  deleteExamSubject: (id: number) => api.delete(`/api/examinations/exam-subjects/${id}/`),
  downloadDateSheetXlsx: (groupId: number) =>
    api.get(`/api/examinations/exam-groups/${groupId}/download-date-sheet/`, { responseType: 'arraybuffer' }),
  // Exam groups: the date sheet and publishing (admin and principal).
  getExamGroups: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/exam-groups/', { params }),
  getDateSheet: (groupId: number) => api.get(`/api/examinations/exam-groups/${groupId}/date-sheet/`),
  downloadDateSheetPdf: (groupId: number) =>
    api.get(`/api/examinations/exam-groups/${groupId}/download-date-sheet-pdf/`, { responseType: 'arraybuffer' }),
  updateDateSheet: (groupId: number, entries: object[]) =>
    api.patch(`/api/examinations/exam-groups/${groupId}/date-sheet/`, { date_sheet: entries }),
  updateDateBySubject: (groupId: number, data: { subject_id: number; exam_date: string | null }) =>
    api.post(`/api/examinations/exam-groups/${groupId}/update-date-by-subject/`, data),
  publishScheduleAll: (groupId: number) => api.post(`/api/examinations/exam-groups/${groupId}/publish-schedule-all/`),
  unpublishScheduleAll: (groupId: number) => api.post(`/api/examinations/exam-groups/${groupId}/unpublish-schedule-all/`),
  announceResultsAll: (groupId: number) => api.post(`/api/examinations/exam-groups/${groupId}/announce-results-all/`),
  unpublishResultsAll: (groupId: number) => api.post(`/api/examinations/exam-groups/${groupId}/unpublish-results-all/`),
  publishExamSchedule: (id: number) => api.post(`/api/examinations/exams/${id}/publish-schedule/`),
  unpublishExamSchedule: (id: number) => api.post(`/api/examinations/exams/${id}/unpublish-schedule/`),
  getMarksMissing: (id: number) => api.get(`/api/examinations/exams/${id}/marks-missing/`),
  announceExamResults: (id: number) => api.post(`/api/examinations/exams/${id}/announce-results/`),
  unpublishExamResults: (id: number) => api.post(`/api/examinations/exams/${id}/unpublish-results/`),
  // Exam creation (admin and principal): one exam per whole class; the date sheet wizard stays on the web.
  // Several classes at once with their date sheet, in one transaction (409 lists classes that already have it).
  previewExamOffDays: (data: object) => api.post('/api/examinations/exam-groups/off-day-preview/', data),
  wizardCreateExamGroup: (data: object) => api.post('/api/examinations/exam-groups/wizard-create/', data),
  createExam: (data: object) => api.post('/api/examinations/exams/', data),
  updateExam: (id: number, data: object) => api.patch(`/api/examinations/exams/${id}/`, data),
  deleteExam: (id: number) => api.delete(`/api/examinations/exams/${id}/`),
  populateExamSubjects: (id: number) => api.post(`/api/examinations/exams/${id}/populate-subjects/`),
  getQuestions: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/questions/', { params }),
  createQuestion: (data: object) => api.post('/api/examinations/questions/', data),
  updateQuestion: (id: number, data: object) => api.patch(`/api/examinations/questions/${id}/`, data),
  deleteQuestion: (id: number) => api.delete(`/api/examinations/questions/${id}/`),
  // Pictures on a saved question: slot is question, option_a to option_d, or answer (JPEG/PNG/WebP, 5 MB).
  uploadQuestionPicture: (id: number, form: FormData) =>
    api.post(`/api/examinations/questions/${id}/diagram/`, form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  removeQuestionPicture: (id: number, slot: string) => api.post(`/api/examinations/questions/${id}/remove_diagram/`, { slot }),
  // Questions of chosen book topics: the server wants `topics` repeated (topics=1&topics=2), as the web sends it.
  getQuestionsByTopics: (topicIds: number[], extra: Record<string, unknown> = {}) => {
    const sp = new URLSearchParams();
    topicIds.forEach((id) => sp.append('topics', String(id)));
    Object.entries(extra).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') sp.append(k, String(v)); });
    return api.get(`/api/examinations/questions/?${sp.toString()}`);
  },
  // Photo scan (block editor): every page goes up with mode=blocks and is read in the background; poll group-status.
  // Pages after the first send the group_id the first page returned. Papers and worksheets share the contract.
  uploadPaperImage: (form: FormData) => api.post('/api/examinations/paper-uploads/upload-image/', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 }),
  // A finished Word paper; poll getPaperGroupStatus(group_id, 1) for its questions.
  uploadWordPaper: (form: FormData) => api.post('/api/examinations/paper-uploads/upload-docx/', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 }),
  // A paper's questions for marks entry: GET its rows, POST {rows, exam_subjects}.
  getPaperMarking: (id: number) => api.get(`/api/examinations/exam-papers/${id}/marking/`),
  // Which subjects of an exam group (or one exam: for_exam) have a paper; refused for roles without papers.
  getExamPaperStatus: (params: { group?: number; for_exam?: number }) => api.get('/api/examinations/exam-papers/exam-status/', { params }),
  savePaperMarking: (id: number, data: object) => api.post(`/api/examinations/exam-papers/${id}/marking/`, data),
  confirmPaperUpload: (id: number, data: object) => api.post(`/api/examinations/paper-uploads/${id}/confirm/`, data),
  // Whether "Read with AI" can be used (the server remembers that Google refused it).
  getPaperAiStatus: () => api.get('/api/examinations/paper-uploads/ai-status/'),
  // Progress of a paper whose page count was declared up front; once every page is read it also carries the joined paper.
  getPaperGroupStatus: (groupId: string, totalPages: number) => api.get('/api/examinations/paper-uploads/group-status/', { params: { group_id: groupId, total_pages: totalPages }, timeout: 30000 }),
  // Search by meaning (needs a class), and subject tags on a question (add_tag, with remove). Same calls as the web.
  semanticSearchQuestions: (params?: Record<string, unknown>) => api.get('/api/examinations/questions/semantic_search/', { params }),
  addQuestionTag: (id: number, tagId: number, remove = false) =>
    api.post(`/api/examinations/questions/${id}/add_tag/`, { tag_id: tagId, ...(remove ? { remove: true } : {}) }),
  bulkDeleteExamPapers: (ids: number[]) => api.post('/api/examinations/exam-papers/bulk_delete/', { ids }),
  generatePaperDocx: (id: number) => api.get(`/api/examinations/exam-papers/${id}/generate-docx/`, { responseType: 'arraybuffer' }),
  // Published lesson plans linked to a paper, and what they cover (learning objectives, topics).
  linkPaperLessonPlans: (id: number, data: object) => api.post(`/api/examinations/exam-papers/${id}/link_lesson_plans/`, data),
  getPaperCoverage: (id: number) => api.get(`/api/examinations/exam-papers/${id}/coverage_stats/`),
  getExamPapers: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/exam-papers/', { params }),
  getExamPaper: (id: number) => api.get(`/api/examinations/exam-papers/${id}/`),
  // Per-question answers of a student on a paper (web StudentResponsePage).
  getStudentResponses: (params: { exam_paper: number; student?: number; page_size?: number }) =>
    api.get('/api/examinations/student-responses/', { params }),
  submitStudentResponses: (data: object) => api.post('/api/examinations/student-responses/', data),
  // "Create tests": one standalone test per subject of a class; preview first, then apply.
  bulkTestPreview: (data: object) => api.post('/api/examinations/exams/bulk-test-preview/', data),
  bulkTestApply: (data: object) => api.post('/api/examinations/exams/bulk-test-apply/', data),
  getExamPaperMakers: () => api.get('/api/examinations/exam-papers/makers/'),
  createExamPaper: (data: object) => api.post('/api/examinations/exam-papers/', data),
  updateExamPaper: (id: number, data: object) => api.patch(`/api/examinations/exam-papers/${id}/`, data),
  deleteExamPaper: (id: number) => api.delete(`/api/examinations/exam-papers/${id}/`),
  // Draft flow the web uses, so sections survive: ensure-draft creates the paper, autosave stores details,
  // structure and the questions in order (draft papers only).
  ensurePaperDraft: (data: object) => api.post('/api/examinations/exam-papers/ensure-draft/', data),
  autosavePaperDraft: (id: number, data: object) => api.post(`/api/examinations/exam-papers/${id}/autosave/`, data),
  // Block papers (Paper Builder v2, docs/PAPER_BUILDER_V2_PLAN.md): the same calls the web block editor makes.
  getPaperBlockTypes: () => api.get('/api/examinations/paper-blocks/'),
  // Questions made of parts (docs/QUESTION_PARTS_PHASE3.md): part kinds and built-in designs, and school designs.
  getPartKinds: () => api.get('/api/examinations/paper-parts/'),
  listQuestionDesigns: () => api.get('/api/examinations/question-designs/'),
  saveQuestionDesign: (data: { name: string; parts: unknown[]; based_on?: string }) => api.post('/api/examinations/question-designs/', data),
  renameQuestionDesign: (id: number, name: string) => api.patch(`/api/examinations/question-designs/${id}/`, { name }),
  deleteQuestionDesign: (id: number) => api.delete(`/api/examinations/question-designs/${id}/`),
  getPaperDocument: (id: number) => api.get(`/api/examinations/exam-papers/${id}/document/`),
  savePaperDocument: (id: number, document: object) => api.post(`/api/examinations/exam-papers/${id}/autosave/`, { document }),
  // embed=1: library pictures inside the page, as for printing. The browser preview's frame is sandboxed and
  // Chrome will not let it load pictures from a local API address; the phone's WebView then needs no network.
  // show: the question the page opens scrolled to (each edit loads a new preview page).
  previewPaperDocument: (id: number, document: object, show?: string | null) =>
    api.post(`/api/examinations/exam-papers/${id}/preview/`, { document }, { params: { embed: 1, ...(show ? { show } : {}) }, responseType: 'text', transformResponse: (d) => d, timeout: 60000 }),
  // embed=1: library pictures inside the page, so expo-print never makes the PDF before they load.
  getPaperPrintHtml: (id: number, embed = false) =>
    api.get(`/api/examinations/exam-papers/${id}/print-html/`, { params: embed ? { embed: 1 } : undefined, responseType: 'text', transformResponse: (d) => d, timeout: 60000 }),
  // The answer key (step 7b): only for those who may edit the paper (403 otherwise). It has no pictures to embed.
  getPaperAnswerKeyHtml: (id: number) =>
    api.get(`/api/examinations/exam-papers/${id}/print-html/`, { params: { answer_key: 1 }, responseType: 'text', transformResponse: (d) => d, timeout: 60000 }),
  getPictureCatalog: (search: string) => api.get('/api/examinations/paper-pictures/catalog/', { params: search ? { search } : undefined }),
  getPaperPictures: (params?: Record<string, unknown>) => api.get('/api/examinations/paper-pictures/', { params }),
  uploadPaperPicture: (form: FormData) => api.post('/api/examinations/paper-pictures/', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 }),
  deletePaperPicture: (id: number) => api.delete(`/api/examinations/paper-pictures/${id}/`),
  getWorksheets: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/worksheets/', { params }),
  // Worksheet authoring (same calls as the web): a draft is made first, then autosaved whole.
  getWorksheet: (id: number) => api.get(`/api/examinations/worksheets/${id}/`),
  ensureWorksheetDraft: (data: object) => api.post('/api/examinations/worksheets/ensure-draft/', data),
  autosaveWorksheetDraft: (id: number, data: object) => api.post(`/api/examinations/worksheets/${id}/autosave/`, data),
  deleteWorksheet: (id: number) => api.delete(`/api/examinations/worksheets/${id}/`),
  updateWorksheet: (id: number, data: object) => api.patch(`/api/examinations/worksheets/${id}/`, data),
  getWorksheetMakers: () => api.get('/api/examinations/worksheets/makers/'),
  duplicateWorksheet: (id: number) => api.post(`/api/examinations/worksheets/${id}/duplicate/`, {}),
  generateWorksheetDocx: (id: number) => api.get(`/api/examinations/worksheets/${id}/generate-docx/`, { responseType: 'arraybuffer' }),
  // Block worksheets (Paper Builder v2 Phase 6b): the same endpoints as block papers.
  getWorksheetDocument: (id: number) => api.get(`/api/examinations/worksheets/${id}/document/`),
  saveWorksheetDocument: (id: number, document: object) => api.post(`/api/examinations/worksheets/${id}/autosave/`, { document }),
  // show: the question the page opens scrolled to (each edit loads a new preview page).
  previewWorksheetDocument: (id: number, document: object, show?: string | null) =>
    api.post(`/api/examinations/worksheets/${id}/preview/`, { document }, { params: { embed: 1, ...(show ? { show } : {}) }, responseType: 'text', transformResponse: (d) => d, timeout: 60000 }),
  getWorksheetPrintHtml: (id: number, embed = false) =>
    api.get(`/api/examinations/worksheets/${id}/print-html/`, { params: embed ? { embed: 1 } : undefined, responseType: 'text', transformResponse: (d) => d, timeout: 60000 }),
  getWorksheetAnswerKeyHtml: (id: number) =>
    api.get(`/api/examinations/worksheets/${id}/print-html/`, { params: { answer_key: 1 }, responseType: 'text', transformResponse: (d) => d, timeout: 60000 }),
  getExamResults: (id: number, params?: Record<string, unknown>) =>
    api.get(`/api/examinations/exams/${id}/results/`, { params }),
  // One student's assessment for a month (blank shape when none yet), and its save (upsert).
  getStudentTermAssessment: (params: Record<string, unknown>) =>
    api.get('/api/examinations/student-term-assessment/', { params }),
  saveStudentTermAssessment: (data: Record<string, unknown>) =>
    api.post('/api/examinations/student-term-assessment/', data),
  getStudentTermAssessmentRoster: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/student-term-assessment/roster/', { params }),
  bulkSaveStudentTermAssessment: (data: Record<string, unknown>) =>
    api.post('/api/examinations/student-term-assessment/bulk-save/', data),
  // AI report-card comments. Generation runs on the server; start it, then poll getCommentJob.
  // A null subjectId is the student's overall comment.
  generateComments: (examId: number, force = false) =>
    api.post(`/api/examinations/exams/${examId}/generate-comments/`, { force }),
  getCommentJob: (examId: number) => api.get(`/api/examinations/exams/${examId}/comment-job/`),
  cancelCommentJob: (examId: number) => api.post(`/api/examinations/exams/${examId}/cancel-comment-job/`),
  editComment: (examId: number, body: { studentId: number; subjectId: number | null; comment: string }) =>
    api.post(`/api/examinations/exams/${examId}/edit-comment/`, { student_id: body.studentId, subject_id: body.subjectId, comment: body.comment }),
  regenerateComment: (examId: number, body: { studentId: number; subjectId: number | null }) =>
    api.post(`/api/examinations/exams/${examId}/regenerate-comment/`, { student_id: body.studentId, subject_id: body.subjectId }),
  // Drafts a teacher or principal remark from the ratings; the reply is {remark, fallback}.
  aiSuggestAssessmentRemark: (data: Record<string, unknown>) =>
    api.post('/api/examinations/student-term-assessment/ai-remark/', data),
  getReportCard: (params?: Record<string, unknown>) =>
    api.get('/api/examinations/report-card/', { params }),
  // The hand-set parts of a card (promotion, date of issue, signature captions), stored against the
  // card's main exam; the server lets admins, managers and the class teacher save them.
  saveReportCardMeta: (data: Record<string, unknown>) =>
    api.post('/api/examinations/report-card/meta/', data),
  getReportCardBulkMeta: (params: { academic_year_id: number; exam_ids: string; student_ids: string }) =>
    api.get('/api/examinations/report-card/meta/bulk/', { params }),
  saveReportCardBulkMeta: (data: Record<string, unknown>) =>
    api.post('/api/examinations/report-card/meta/bulk/', data),
};

// ─── Auth API ────────────────────────────────────────────────────────────────

export const authApi = {
  // Always answers 200, whether or not the email exists.
  requestPasswordReset: (email: string) =>
    api.post('/api/auth/password-reset/', { email }),
  // The email link's uid and token: check them, then set the new password (same calls as the web).
  validateResetToken: (uid: string, token: string) =>
    api.post('/api/auth/password-reset/validate-token/', { uid, token }),
  confirmPasswordReset: (data: { uid: string; token: string; new_password: string; confirm_password: string }) =>
    api.post('/api/auth/password-reset/confirm/', data),
  switchSchool: (schoolId: number) =>
    api.post('/api/auth/switch-school/', { school_id: schoolId }),
  updateProfile: (data: Record<string, unknown>) =>
    api.patch('/api/auth/me/', data),
  changePassword: (data: Record<string, unknown>) =>
    api.post('/api/auth/change-password/', data),
  // multipart field name is `file`; the reply is {profile_photo_url}.
  uploadProfilePhoto: (form: FormData) =>
    api.post('/api/auth/me/photo/', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 60000 }),
  removeProfilePhoto: () => api.delete('/api/auth/me/photo/'),
  registerPushToken: (data: { token: string; device_type: string }) =>
    api.post('/api/auth/register-push-token/', data),
  unregisterPushToken: (data: { token: string }) =>
    api.delete('/api/auth/unregister-push-token/', { data }),
};

// ─── Notifications API ───────────────────────────────────────────────────────

export const notificationsApi = {
  getTemplates: (params?: Record<string, unknown>) =>
    api.get('/api/notifications/templates/', { params }),
  getLogs: (params?: Record<string, unknown>) =>
    api.get('/api/notifications/logs/', { params }),
  getMyNotifications: (params?: Record<string, unknown>) =>
    api.get('/api/notifications/my/', { params }),
  getUnreadCount: () =>
    api.get('/api/notifications/unread-count/'),
  markRead: (id: number) =>
    api.post(`/api/notifications/${id}/mark-read/`),
  markAllRead: (body?: Record<string, unknown>) =>
    api.post('/api/notifications/mark-all-read/', body ?? {}),
  // One person (recipient_identifier) or a role group (broadcast), with a recipient preview first.
  send: (data: Record<string, unknown>) =>
    api.post('/api/notifications/send/', data),
  broadcast: (data: Record<string, unknown>) =>
    api.post('/api/notifications/broadcast/', data),
  previewBroadcast: (data: Record<string, unknown>) =>
    api.post('/api/notifications/broadcast/preview/', data),
  sendChatMessage: (data: Record<string, unknown>) =>
    api.post('/api/notifications/ai-chat/', data),
};

// ─── Parents API ─────────────────────────────────────────────────────────────

export const parentsApi = {
  // A one-time code that links a parent's own login to the student (admin and principal).
  generateInvite: (data: Record<string, unknown>) =>
    api.post('/api/parents/admin/generate-invite/', data),
  getStudentInvites: (studentId: number) =>
    api.get('/api/parents/admin/generate-invite/', { params: { student_id: studentId } }),
  revokeInvite: (id: number) =>
    api.delete(`/api/parents/admin/invites/${id}/`),
  // Every parent in the school with their children (admin and principal); one parent can have many children.
  // {student_id: {linked, pending}} for the whole school (admin); a missing student has neither.
  getParentStatus: () => api.get('/api/parents/admin/parent-status/'),
  // Change one parent-child link: relation and/or primary contact.
  updateLink: (linkId: number, data: { relation?: string; is_primary?: boolean }) =>
    api.patch(`/api/parents/admin/links/${linkId}/`, data),
  getParentsList: (params?: Record<string, unknown>) =>
    api.get('/api/parents/admin/parents/', { params }),
  linkChildren: (data: Record<string, unknown>) =>
    api.post('/api/parents/admin/link-children/', data),
  unlinkChild: (linkId: number) =>
    api.delete(`/api/parents/admin/unlink-child/${linkId}/`),
  getSiblingSuggestions: (params: Record<string, unknown>) =>
    api.get('/api/parents/admin/sibling-suggestions/', { params }),
  register: (data: Record<string, unknown>) =>
    api.post('/api/parents/register/', data),
  getMyChildren: () =>
    api.get('/api/parents/my-children/'),
  getChildOverview: (studentId: number) =>
    api.get(`/api/parents/children/${studentId}/overview/`),
  getChildAttendance: (studentId: number, params?: Record<string, unknown>) =>
    api.get(`/api/parents/children/${studentId}/attendance/`, { params }),
  getChildFees: (studentId: number, params?: Record<string, unknown>) =>
    api.get(`/api/parents/children/${studentId}/fees/`, { params }),
  getChildKuickpayBill: (studentId: number) =>
    api.get(`/api/parents/children/${studentId}/kuickpay-bill/`),
  getChildTimetable: (studentId: number) =>
    api.get(`/api/parents/children/${studentId}/timetable/`),
  getChildLibrary: (studentId: number) =>
    api.get(`/api/parents/children/${studentId}/library/`),
  getChildTransport: (studentId: number) =>
    api.get(`/api/parents/children/${studentId}/transport/`),
  getChildExamSchedule: (studentId: number) =>
    api.get(`/api/parents/children/${studentId}/exam-schedule/`),
  getChildExamResults: (studentId: number, params?: Record<string, unknown>) =>
    api.get(`/api/parents/children/${studentId}/exam-results/`, { params }),
  getLeaveRequests: (params?: Record<string, unknown>) =>
    api.get('/api/parents/leave-requests/', { params }),
  createLeaveRequest: (data: Record<string, unknown>) =>
    api.post('/api/parents/leave-requests/', data),
  // Cancel is the viewset's DELETE (it soft-cancels a pending request); there is no /cancel/ route.
  // Parents message teachers through /api/messaging (messagingApi), not /api/parents/messages.
  cancelLeaveRequest: (id: number) =>
    api.delete(`/api/parents/leave-requests/${id}/`),
  // Admin
  getAdminLeaveRequests: (params?: Record<string, unknown>) =>
    api.get('/api/parents/admin/leave-requests/', { params }),
  reviewLeaveRequest: (id: number, data: Record<string, unknown>) =>
    api.patch(`/api/parents/admin/leave-requests/${id}/review/`, data),
};

// ─── Student Portal API ──────────────────────────────────────────────────────

export const studentPortalApi = {
  getDashboard: () =>
    api.get('/api/students/portal/dashboard/'),
  getProfile: () =>
    api.get('/api/students/portal/profile/'),
  getAttendance: (params?: Record<string, unknown>) =>
    api.get('/api/students/portal/attendance/', { params }),
  getFees: (params?: Record<string, unknown>) =>
    api.get('/api/students/portal/fees/', { params }),
  getKuickpayBill: () =>
    api.get('/api/students/portal/kuickpay-bill/'),
  getTimetable: () =>
    api.get('/api/students/portal/timetable/'),
  getExamSchedule: () =>
    api.get('/api/students/portal/exam-schedule/'),
  getExamResults: (params?: Record<string, unknown>) =>
    api.get('/api/students/portal/results/', { params }),
  getAssignments: (params?: Record<string, unknown>) =>
    api.get('/api/students/portal/assignments/', { params }),
  // The backend has no /<id>/submit/ route: the id goes in the body of the list URL.
  submitAssignment: (id: number, data: Record<string, unknown>) =>
    api.post('/api/students/portal/assignments/', { ...data, assignment_id: id }),
  getLibrary: () =>
    api.get('/api/students/portal/library/'),
  getTransport: () =>
    api.get('/api/students/portal/transport/'),
  getStudyHelperHistory: () =>
    api.get('/api/students/portal/study-helper/'),
  sendStudyHelperMessage: (data: Record<string, unknown>) =>
    api.post('/api/students/portal/study-helper/', data),
  clearStudyHelperHistory: () =>
    api.delete('/api/students/portal/study-helper/'),
};

// ─── Transport API ───────────────────────────────────────────────────────────

export const transportApi = {
  getDashboardStats: () =>
    api.get('/api/transport/dashboard/'),
  getRoutes: (params?: Record<string, unknown>) =>
    api.get('/api/transport/routes/', { params }),
  getMyVehicle: () =>
    api.get('/api/transport/vehicles/my/'),
  getStops: (params?: Record<string, unknown>) =>
    api.get('/api/transport/stops/', { params }),
  // Routes and stops (admin and principal): the server refuses everyone else and deleting what is in use.
  createRoute: (data: object) => api.post('/api/transport/routes/', data),
  updateRoute: (id: number, data: object) => api.patch(`/api/transport/routes/${id}/`, data),
  deleteRoute: (id: number) => api.delete(`/api/transport/routes/${id}/`),
  duplicateRoute: (id: number) => api.post(`/api/transport/routes/${id}/duplicate/`),
  createStop: (data: object) => api.post('/api/transport/stops/', data),
  updateStop: (id: number, data: object) => api.patch(`/api/transport/stops/${id}/`, data),
  deleteStop: (id: number) => api.delete(`/api/transport/stops/${id}/`),
  getAssignments: (params?: Record<string, unknown>) => api.get('/api/transport/assignments/', { params }),
  // Vehicles, student transport and boarding (admin and principal write; others read).
  getVehicles: (params?: Record<string, unknown>) => api.get('/api/transport/vehicles/', { params }),
  createVehicle: (data: object) => api.post('/api/transport/vehicles/', data),
  updateVehicle: (id: number, data: object) => api.patch(`/api/transport/vehicles/${id}/`, data),
  deleteVehicle: (id: number) => api.delete(`/api/transport/vehicles/${id}/`),
  createAssignment: (data: object) => api.post('/api/transport/assignments/', data),
  deleteAssignment: (id: number) => api.delete(`/api/transport/assignments/${id}/`),
  bulkAssign: (data: object) => api.post('/api/transport/assignments/bulk_assign/', data),
  getAttendance: (params?: Record<string, unknown>) => api.get('/api/transport/attendance/', { params }),
  bulkMarkAttendance: (data: object) => api.post('/api/transport/attendance/bulk_mark/', data),
  // Parents follow the route's bus (the legacy journey/track/ is the student's own sharing).
  trackStudent: (studentId: number) =>
    api.get(`/api/transport/route-journey/track/${studentId}/`),
  // Route Journey (driver/admin)
  startRouteJourney: (data: { journey_type: string; latitude?: number; longitude?: number; route_id?: number }) =>
    api.post('/api/transport/route-journey/start/', data),
  endRouteJourney: (data: { journey_id: number }) =>
    api.post('/api/transport/route-journey/end/', data),
  updateRouteJourney: (data: { journey_id: number; latitude: number; longitude: number; accuracy: number; speed?: number | null; battery_level?: number | null }) =>
    api.post('/api/transport/route-journey/update/', data),
  getActiveRouteJourneys: () =>
    api.get('/api/transport/route-journey/active/'),
  getRouteJourneyHistory: (params?: Record<string, unknown>) =>
    api.get('/api/transport/route-journey/history/', { params }),
};

// ─── Library API ─────────────────────────────────────────────────────────────

export const libraryApi = {
  getStats: () => api.get('/api/library/stats/'),
  // Catalog (admin and principal write; the server refuses everyone else)
  getBooks: (params?: Record<string, unknown>) => api.get('/api/library/books/', { params }),
  createBook: (data: object) => api.post('/api/library/books/', data),
  updateBook: (id: number, data: object) => api.patch(`/api/library/books/${id}/`, data),
  deleteBook: (id: number) => api.delete(`/api/library/books/${id}/`),
  getCategories: (params?: Record<string, unknown>) => api.get('/api/library/categories/', { params }),
  createCategory: (data: object) => api.post('/api/library/categories/', data),
  updateCategory: (id: number, data: object) => api.patch(`/api/library/categories/${id}/`, data),
  deleteCategory: (id: number) => api.delete(`/api/library/categories/${id}/`),
  // Issue and return
  getIssues: (params?: Record<string, unknown>) => api.get('/api/library/issues/', { params }),
  createIssue: (data: object) => api.post('/api/library/issues/', data),
  returnBook: (id: number) => api.post(`/api/library/issues/${id}/return_book/`, {}),
  getOverdue: (params?: Record<string, unknown>) => api.get('/api/library/issues/overdue/', { params }),
  getConfig: () => api.get('/api/library/config/'),
  updateConfig: (data: object) => api.patch('/api/library/config/', data),
  searchStudents: (params?: Record<string, unknown>) => api.get('/api/students/', { params }),
  searchStaff: (params?: Record<string, unknown>) => api.get('/api/hr/staff/', { params }),
};

// ─── Hostel API ──────────────────────────────────────────────────────────────

export const hostelApi = {
  getDashboard: () => api.get('/api/hostel/dashboard/'),
  // Hostels and rooms (admin and principal)
  getHostels: (params?: Record<string, unknown>) => api.get('/api/hostel/hostels/', { params }),
  createHostel: (data: object) => api.post('/api/hostel/hostels/', data),
  updateHostel: (id: number, data: object) => api.patch(`/api/hostel/hostels/${id}/`, data),
  deleteHostel: (id: number) => api.delete(`/api/hostel/hostels/${id}/`),
  getRooms: (params?: Record<string, unknown>) => api.get('/api/hostel/rooms/', { params }),
  createRoom: (data: object) => api.post('/api/hostel/rooms/', data),
  updateRoom: (id: number, data: object) => api.patch(`/api/hostel/rooms/${id}/`, data),
  deleteRoom: (id: number) => api.delete(`/api/hostel/rooms/${id}/`),
  // Which student sleeps where
  getAllocations: (params?: Record<string, unknown>) => api.get('/api/hostel/allocations/', { params }),
  createAllocation: (data: object) => api.post('/api/hostel/allocations/', data),
  vacateAllocation: (id: number) => api.patch(`/api/hostel/allocations/${id}/vacate/`),
  // Gate passes
  getGatePasses: (params?: Record<string, unknown>) => api.get('/api/hostel/gate-passes/', { params }),
  createGatePass: (data: object) => api.post('/api/hostel/gate-passes/', data),
  approveGatePass: (id: number, data?: Record<string, unknown>) => api.patch(`/api/hostel/gate-passes/${id}/approve/`, data),
  rejectGatePass: (id: number, data?: Record<string, unknown>) => api.patch(`/api/hostel/gate-passes/${id}/reject/`, data),
  checkoutGatePass: (id: number) => api.patch(`/api/hostel/gate-passes/${id}/checkout/`),
  returnGatePass: (id: number) => api.patch(`/api/hostel/gate-passes/${id}/return/`),
  searchStudents: (params?: Record<string, unknown>) => api.get('/api/students/', { params }),
};

// Face Attendance (Camera-Based)
export const faceAttendanceApi = {
  uploadImage: (formData: FormData) =>
    api.post('/api/face-attendance/upload-image/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  createSession: (data: Record<string, unknown>) =>
    api.post('/api/face-attendance/sessions/', data),
  getSession: (id: string) =>
    api.get(`/api/face-attendance/sessions/${id}/`),
  confirmSession: (id: string, data: Record<string, unknown>) =>
    api.post(`/api/face-attendance/sessions/${id}/confirm/`, data),
  reprocessSession: (id: string) =>
    api.post(`/api/face-attendance/sessions/${id}/reprocess/`),
  enrollFace: (data: Record<string, unknown>) =>
    api.post('/api/face-attendance/enroll/', data),
  getEnrollments: (params?: Record<string, unknown>) =>
    api.get('/api/face-attendance/enrollments/', { params }),
  deleteEnrollment: (id: number) =>
    api.delete(`/api/face-attendance/enrollments/${id}/`),
  // Every student of a class with how many photos they have and whether that is enough.
  getEnrollmentCoverage: (params?: Record<string, unknown>) =>
    api.get('/api/face-attendance/enrollments/coverage/', { params }),
  // A photo is processed in the background; its outcome (or the server's reason for refusing it) is here.
  getTask: (taskId: string) =>
    api.get(`/api/tasks/tasks/${taskId}/`),
};

// ─── Messaging API (staff <-> staff/admin threads; parents use /api/parents/messages) ───

export const messagingApi = {
  getThreads: () => api.get('/api/messaging/threads/'),
  getThread: (id: string) => api.get(`/api/messaging/threads/${id}/`),
  createThread: (data: { recipient_user_id: number; message: string; subject?: string; student_id?: number; message_type?: string }) =>
    api.post('/api/messaging/threads/', data),
  reply: (id: string, message: string) =>
    api.post(`/api/messaging/threads/${id}/reply/`, { message }),
  getRecipients: () => api.get('/api/messaging/recipients/'),
  getUnreadCount: () => api.get('/api/messaging/unread-count/'),
};

// ─── Student exits: leaving, transfer and re-admission (admin and principal) ───
// A case is started, its clearance checklist worked, then it is finalized or cancelled. Finalize does a
// lot of work on the server (about half a minute against the remote database), so it waits longer.

export const studentExitsApi = {
  getExits: (params?: Record<string, unknown>) => api.get('/api/student-exits/', { params }),
  startExit: (data: object) => api.post('/api/student-exits/', data),
  updateExit: (id: number, data: object) => api.patch(`/api/student-exits/${id}/`, data),
  refreshExit: (id: number) => api.post(`/api/student-exits/${id}/refresh/`),
  waiveItem: (id: number, kind: string, data: object) => api.post(`/api/student-exits/${id}/items/${kind}/waive/`, data),
  unwaiveItem: (id: number, kind: string) => api.post(`/api/student-exits/${id}/items/${kind}/unwaive/`),
  carryItem: (id: number, kind: string) => api.post(`/api/student-exits/${id}/items/${kind}/carry/`),
  finalizeExit: (id: number) => api.post(`/api/student-exits/${id}/finalize/`, {}, { timeout: 120000 }),
  cancelExit: (id: number, data: object) => api.post(`/api/student-exits/${id}/cancel/`, data),
  // Other active branches of this school's organization: where a student can transfer to.
  getDestinations: () => api.get('/api/student-exits/destinations/'),
  // Classes of a branch for the academic year covering the leaving date, with the rolls already taken in each.
  getDestinationClasses: (params: { school: number; leaving_date: string }) => api.get('/api/student-exits/destination-classes/', { params }),
  readmit: (data: object) => api.post('/api/student-exits/readmit/', data),
};
