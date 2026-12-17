import { DEFAULT_SCHOOL_TIME_ZONE, TIME_ZONE_CHOICES } from '../utils/schoolTime'
import { useState } from 'react'
import Field from '../components/ui/Field'
import { TONE } from '../components/ui/statusTones'
import PageHeader from '../components/ui/PageHeader'
import LoadingState from '../components/ui/LoadingState'
import { PasswordInput } from '../components'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { schoolsApi, usersApi } from '../services/api'
import { useAuth } from '../contexts/AuthContext'
import { getErrorMessage } from '../utils/errorUtils'
import { useConfirmModal } from '../components/ConfirmModal'
import { useToast } from '../components/Toast'
import Spinner from '../components/ui/Spinner'
import Button from '../components/ui/Button'
import ResetPasswordModal from './settings/ResetPasswordModal'
import FinanceSettingsTab from './settings/FinanceSettingsTab'
import { useEscapeKey } from '../hooks/useEscapeKey'
import { usePasswordPolicy } from '../hooks/usePasswordPolicy'
import { RecordCard, CardGrid, ViewToggle } from '../components/cards'
import { useViewPreference } from '../hooks/useViewPreference'

export default function SettingsPage() {
  const queryClient = useQueryClient()
  const { isSchoolAdmin, isSuperAdmin, getAllowableRoles, refreshUser, roleConfig, isModuleEnabled } = useAuth()
  const { confirm, ConfirmModalRoot } = useConfirmModal()
  const { showError, showSuccess } = useToast()
  const { validate: validatePassword } = usePasswordPolicy()
  const canManageUsers = isSchoolAdmin && !isSuperAdmin
  const canManageFinanceSettings = isSchoolAdmin && isModuleEnabled('finance')
  const [searchParams, setSearchParams] = useSearchParams()
  const [view, setView] = useViewPreference('settings-users')

  const getInitialTab = () => {
    const tab = searchParams.get('tab')
    if (tab === 'profile') return 'profile'
    if (tab === 'users' && canManageUsers) return 'users'
    if (tab === 'finance' && canManageFinanceSettings) return 'finance'
    return 'profile'
  }
  const initialTab = getInitialTab()
  const [activeTab, setActiveTab] = useState(initialTab)

  const handleTabChange = (tab) => {
    setActiveTab(tab)
    if (['profile', 'users', 'finance'].includes(tab)) {
      setSearchParams({ tab })
    } else {
      setSearchParams({})
    }
  }

  // School Profile State
  const [uploadingLogo, setUploadingLogo] = useState(false)
  const [uploadingLetterhead, setUploadingLetterhead] = useState(false)
  const [logoPreview, setLogoPreview] = useState(null)
  const [letterheadPreview, setLetterheadPreview] = useState(null)

  // --- Users State ---
  const [showUserModal, setShowUserModal] = useState(false)
  const [editingUser, setEditingUser] = useState(null)
  const [resetUser, setResetUser] = useState(null)
  const [userSearch, setUserSearch] = useState('')
  const [userRoleFilter, setUserRoleFilter] = useState('')
  const EMPTY_USER_FORM = { username: '', email: '', password: '', confirm_password: '', first_name: '', last_name: '', role: 'STAFF', phone: '', can_manage_finance: false }
  const [userForm, setUserForm] = useState(EMPTY_USER_FORM)
  const [userError, setUserError] = useState('')

  // --- School Profile Queries ---
  const { data: schoolData, isLoading: schoolLoading } = useQuery({
    queryKey: ['currentSchool'],
    queryFn: () => schoolsApi.getMySchool(),
    enabled: activeTab === 'profile',
  })
  const school = schoolData?.data

  const uploadAssetMutation = useMutation({
    mutationFn: ({ file, assetType }) => schoolsApi.uploadAsset(file, assetType),
    onSuccess: (_, { assetType }) => {
      queryClient.invalidateQueries({ queryKey: ['currentSchool'] })
      if (assetType === 'logo') {
        setLogoPreview(null)
        setUploadingLogo(false)
      } else {
        setLetterheadPreview(null)
        setUploadingLetterhead(false)
      }
    },
    onError: (_, { assetType }) => {
      if (assetType === 'logo') setUploadingLogo(false)
      else setUploadingLetterhead(false)
    },
  })

  const deleteAssetMutation = useMutation({
    mutationFn: (assetType) => schoolsApi.deleteAsset(assetType),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['currentSchool'] }),
  })

  const [commentDraft, setCommentDraft] = useState(null)
  const timeZoneMutation = useMutation({
    mutationFn: (zone) => schoolsApi.updateTimeZone(zone),
    onSuccess: async () => {
      // The login payload carries the zone every page reads "today" from.
      await refreshUser?.()
      queryClient.invalidateQueries({ queryKey: ['currentSchool'] })
      showSuccess('Time zone updated')
    },
    onError: (err) => showError(err.response?.data?.error || 'Could not change the time zone'),
  })

  const examConfigMutation = useMutation({
    mutationFn: (data) => schoolsApi.updateExamConfig(data),
    onSuccess: (_res, vars) => {
      queryClient.invalidateQueries({ queryKey: ['currentSchool'] })
      setCommentDraft(null)
      if ('weighted_average_enabled' in vars) {
        showSuccess(vars.weighted_average_enabled ? 'Weighted average turned on' : 'Weighted average turned off')
      }
    },
    onError: (err) => showError(err.response?.data?.error || 'Could not save the exam setting'),
  })
  const commentSettings = {
    comment_tone: commentDraft?.comment_tone ?? school?.exam_config?.comment_tone ?? 'warm',
    comment_length: commentDraft?.comment_length ?? school?.exam_config?.comment_length ?? 'standard',
    comment_phrases: commentDraft?.comment_phrases ?? school?.exam_config?.comment_phrases ?? '',
  }
  const updateCommentSetting = (key, value) => setCommentDraft(prev => ({ ...(prev || {}), [key]: value }))

  const [riskThresholdInput, setRiskThresholdInput] = useState(null)
  const attendanceConfigMutation = useMutation({
    mutationFn: (data) => schoolsApi.updateAttendanceConfig(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['currentSchool'] })
      setRiskThresholdInput(null)
    },
  })

  const handleAssetUpload = (e, assetType) => {
    const file = e.target.files?.[0]
    if (!file) return
    const allowed = ['image/jpeg', 'image/png', 'image/webp', 'image/svg+xml']
    if (!allowed.includes(file.type)) {
      showError('Please upload a JPG, PNG, WebP, or SVG file.')
      return
    }
    if (file.size > 5 * 1024 * 1024) {
      showError('File must be under 5MB.')
      return
    }
    const previewUrl = URL.createObjectURL(file)
    if (assetType === 'logo') {
      setLogoPreview(previewUrl)
      setUploadingLogo(true)
    } else {
      setLetterheadPreview(previewUrl)
      setUploadingLetterhead(true)
    }
    uploadAssetMutation.mutate({ file, assetType })
  }

  // --- Users Queries & Mutations ---
  const { data: usersData, isLoading: usersLoading } = useQuery({
    queryKey: ['schoolUsers'],
    queryFn: () => usersApi.getUsers({ page_size: 9999 }),
    enabled: canManageUsers && activeTab === 'users',
  })

  const rawUsers = usersData?.data?.results || usersData?.data || []
  const allowableRoles = canManageUsers ? getAllowableRoles() : []

  const filteredUsers = rawUsers.filter(u => {
    const matchesSearch = !userSearch ||
      u.username?.toLowerCase().includes(userSearch.toLowerCase()) ||
      u.first_name?.toLowerCase().includes(userSearch.toLowerCase()) ||
      u.last_name?.toLowerCase().includes(userSearch.toLowerCase()) ||
      u.email?.toLowerCase().includes(userSearch.toLowerCase())
    const matchesRole = !userRoleFilter || u.role === userRoleFilter
    return matchesSearch && matchesRole
  })

  const createUserMutation = useMutation({
    mutationFn: (data) => usersApi.createUser(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['schoolUsers'] })
      showSuccess('User created successfully')
      closeUserModal()
    },
    onError: (error) => setUserError(getErrorMessage(error, 'Failed to create user')),
  })

  const updateUserMutation = useMutation({
    mutationFn: ({ id, data }) => usersApi.updateUser(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['schoolUsers'] })
      showSuccess('User updated successfully')
      closeUserModal()
    },
    onError: (error) => setUserError(getErrorMessage(error, 'Failed to update user')),
  })

  const toggleUserActiveMutation = useMutation({
    mutationFn: ({ id, is_active }) => usersApi.updateUser(id, { is_active }),
    onSuccess: (_res, { is_active }) => {
      queryClient.invalidateQueries({ queryKey: ['schoolUsers'] })
      showSuccess(is_active ? 'User activated' : 'User deactivated')
    },
    onError: (error) => showError(getErrorMessage(error, 'Failed to update user status')),
  })

  const closeUserModal = () => {
    setShowUserModal(false)
    setEditingUser(null)
    setUserForm(EMPTY_USER_FORM)
    setUserError('')
  }

  useEscapeKey(closeUserModal, showUserModal)

  const openEditUser = (user) => {
    setEditingUser(user)
    setUserForm({
      username: user.username,
      email: user.email || '',
      password: '',
      confirm_password: '',
      first_name: user.first_name || '',
      last_name: user.last_name || '',
      role: user.role,
      phone: user.phone || '',
      can_manage_finance: !!user.can_manage_finance,
    })
    setUserError('')
    setShowUserModal(true)
  }

  const handleUserSubmit = (e) => {
    e.preventDefault()
    setUserError('')
    if (!editingUser) {
      if (!userForm.username || !userForm.password) {
        setUserError('Username and password are required.')
        return
      }
      const pwdError = validatePassword(userForm.password, userForm.confirm_password)
      if (pwdError) {
        setUserError(pwdError)
        return
      }
      createUserMutation.mutate(userForm)
    } else {
      const { password, confirm_password, username, ...updateData } = userForm
      updateUserMutation.mutate({ id: editingUser.id, data: updateData })
    }
  }

  // Labels/colors for every role that can appear in a school's user list
  // (badge rendering falls back to the raw code for anything missing here,
  // so SUPER_ADMIN stays mapped in case a legacy user.school_id row ever
  // surfaces one — it's just excluded from the filter dropdown below,
  // since Super Admin isn't a role that's assignable or filterable at the
  // school level).
  // Labels come from the backend role list (core/roles.py), not a copy kept here.
  const ROLE_LABELS = Object.fromEntries((roleConfig?.roles || []).map((r) => [r.value, r.label]))

  const ROLE_COLORS = {
    SUPER_ADMIN: TONE.danger,
    SCHOOL_ADMIN: TONE.accent,
    PRINCIPAL: TONE.indigo,
    MANAGER: TONE.orange,
    TEACHER: TONE.success,
    STAFF: TONE.neutral,
    DRIVER: TONE.teal,
    STUDENT: TONE.info,
    PARENT: TONE.warning,
  }

  // Role filter dropdown is school-scoped — Super Admin is a platform-level
  // role, never assignable or meaningfully filterable from inside a school.
  const FILTERABLE_ROLES = Object.entries(ROLE_LABELS).filter(([value]) => value !== 'SUPER_ADMIN')

  return (
    <div>
      <PageHeader title="Settings" subtitle="School profile and user settings" className="mb-6" />

      {/* Tabs */}
      <div className="border-b border-gray-200 mb-6">
        <nav className="flex space-x-4 sm:space-x-8 overflow-x-auto">
          <button
            onClick={() => handleTabChange('profile')}
            className={`py-4 px-1 border-b-2 font-medium text-sm whitespace-nowrap ${
              activeTab === 'profile'
                ? 'border-primary-600 text-primary-600'
                : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
            }`}
          >
            School Profile
          </button>
          {canManageUsers && (
            <button
              onClick={() => handleTabChange('users')}
              className={`py-4 px-1 border-b-2 font-medium text-sm whitespace-nowrap ${
                activeTab === 'users'
                  ? 'border-primary-600 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              }`}
            >
              Users
            </button>
          )}
          {canManageFinanceSettings && (
            <button
              onClick={() => handleTabChange('finance')}
              className={`py-4 px-1 border-b-2 font-medium text-sm whitespace-nowrap ${
                activeTab === 'finance'
                  ? 'border-primary-600 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              }`}
            >
              Finance
            </button>
          )}
        </nav>
      </div>

      {activeTab === 'finance' && canManageFinanceSettings && <FinanceSettingsTab />}

      {/* School Profile Tab */}
      {activeTab === 'profile' && (
        <div className="space-y-6">
          {schoolLoading ? (
            <div className="card text-center py-8">
              <Spinner size="md" className="mx-auto" />
            </div>
          ) : school ? (
            <>
              {/* School Info */}
              <div className="card">
                <h3 className="font-medium text-gray-900 mb-4">School Information</h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
                  <div><span className="text-gray-500">Name:</span> <span className="font-medium">{school.name}</span></div>
                  <div><span className="text-gray-500">Subdomain:</span> <span className="font-medium">{school.subdomain}</span></div>
                  <div><span className="text-gray-500">Email:</span> <span className="font-medium">{school.contact_email || '-'}</span></div>
                  <div><span className="text-gray-500">Phone:</span> <span className="font-medium">{school.contact_phone || '-'}</span></div>
                  {school.address && (
                    <div className="sm:col-span-2"><span className="text-gray-500">Address:</span> <span className="font-medium">{school.address}</span></div>
                  )}
                  <div className="sm:col-span-2 flex flex-wrap items-center gap-2">
                    <label htmlFor="school-time-zone" className="text-gray-500">Time zone:</label>
                    {isSchoolAdmin && !isSuperAdmin ? (
                      <select
                        id="school-time-zone"
                        className="text-sm border-gray-300 rounded-lg"
                        value={school.timezone || DEFAULT_SCHOOL_TIME_ZONE}
                        disabled={timeZoneMutation.isPending}
                        onChange={(e) => timeZoneMutation.mutate(e.target.value)}
                      >
                        {[...new Set([school.timezone || DEFAULT_SCHOOL_TIME_ZONE, ...TIME_ZONE_CHOICES])].map((zone) => (
                          <option key={zone} value={zone}>{zone}</option>
                        ))}
                      </select>
                    ) : (
                      <span className="font-medium">{school.timezone || DEFAULT_SCHOOL_TIME_ZONE}</span>
                    )}
                    <span className="text-xs text-gray-400">Dates such as "today" follow this clock.</span>
                  </div>
                </div>
              </div>

              {/* Logo Upload */}
              <div className="card">
                <h3 className="font-medium text-gray-900 mb-1">School Logo</h3>
                <p className="text-sm text-gray-500 mb-4">Used in reports, receipts, and the school header. Recommended: square image, at least 200x200px.</p>
                <div className="flex items-start gap-6">
                  <div className="w-32 h-32 border-2 border-dashed border-gray-300 rounded-lg flex items-center justify-center overflow-hidden bg-gray-50 flex-shrink-0">
                    {(logoPreview || school.logo) ? (
                      <img src={logoPreview || school.logo} alt="School logo" className="w-full h-full object-contain" />
                    ) : (
                      <span className="text-gray-400 text-xs text-center px-2">No logo uploaded</span>
                    )}
                  </div>
                  <div className="flex flex-col gap-2">
                    <label className={`px-4 py-2 rounded-lg text-sm cursor-pointer inline-block text-center ${uploadingLogo ? 'bg-gray-400 cursor-not-allowed text-white' : 'bg-primary-600 text-white hover:bg-primary-700'}`}>
                      {uploadingLogo ? 'Uploading...' : 'Upload Logo'}
                      <input
                        type="file"
                        accept="image/jpeg,image/png,image/webp,image/svg+xml"
                        onChange={(e) => handleAssetUpload(e, 'logo')}
                        className="hidden"
                        disabled={uploadingLogo}
                      />
                    </label>
                    {school.logo && !uploadingLogo && (
                      <button
                        onClick={async () => { const ok = await confirm({ title: 'Remove Logo', message: 'Remove the school logo?' }); if (ok) deleteAssetMutation.mutate('logo') }}
                        disabled={deleteAssetMutation.isPending}
                        className="px-4 py-2 border border-red-300 text-red-600 rounded-lg hover:bg-red-50 text-sm"
                      >
                        {deleteAssetMutation.isPending ? 'Removing...' : 'Remove'}
                      </button>
                    )}
                    <p className="text-xs text-gray-400">JPG, PNG, WebP, or SVG. Max 5MB.</p>
                    {uploadAssetMutation.isError && uploadAssetMutation.variables?.assetType === 'logo' && (
                      <p className="text-sm text-red-600">{getErrorMessage(uploadAssetMutation.error, 'Failed to upload logo')}</p>
                    )}
                  </div>
                </div>
              </div>

              {/* Letterhead Upload */}
              <div className="card">
                <h3 className="font-medium text-gray-900 mb-1">Letterhead</h3>
                <p className="text-sm text-gray-500 mb-4">Used as the header on official documents and report cards. Recommended: wide image (e.g. 800x150px).</p>
                <div className="space-y-4">
                  <div className="w-full max-w-lg border-2 border-dashed border-gray-300 rounded-lg overflow-hidden bg-gray-50" style={{ minHeight: '80px' }}>
                    {(letterheadPreview || school.letterhead_url) ? (
                      <img src={letterheadPreview || school.letterhead_url} alt="Letterhead" className="w-full h-auto object-contain" />
                    ) : (
                      <div className="flex items-center justify-center h-20">
                        <span className="text-gray-400 text-xs">No letterhead uploaded</span>
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-3">
                    <label className={`px-4 py-2 rounded-lg text-sm cursor-pointer ${uploadingLetterhead ? 'bg-gray-400 cursor-not-allowed text-white' : 'bg-primary-600 text-white hover:bg-primary-700'}`}>
                      {uploadingLetterhead ? 'Uploading...' : 'Upload Letterhead'}
                      <input
                        type="file"
                        accept="image/jpeg,image/png,image/webp,image/svg+xml"
                        onChange={(e) => handleAssetUpload(e, 'letterhead')}
                        className="hidden"
                        disabled={uploadingLetterhead}
                      />
                    </label>
                    {school.letterhead_url && !uploadingLetterhead && (
                      <button
                        onClick={async () => { const ok = await confirm({ title: 'Remove Letterhead', message: 'Remove the letterhead?' }); if (ok) deleteAssetMutation.mutate('letterhead') }}
                        disabled={deleteAssetMutation.isPending}
                        className="px-4 py-2 border border-red-300 text-red-600 rounded-lg hover:bg-red-50 text-sm"
                      >
                        {deleteAssetMutation.isPending ? 'Removing...' : 'Remove'}
                      </button>
                    )}
                    <p className="text-xs text-gray-400">JPG, PNG, WebP, or SVG. Max 5MB.</p>
                  </div>
                  {uploadAssetMutation.isError && uploadAssetMutation.variables?.assetType === 'letterhead' && (
                    <p className="text-sm text-red-600">{getErrorMessage(uploadAssetMutation.error, 'Failed to upload letterhead')}</p>
                  )}
                </div>
              </div>

              {/* Examination Settings */}
              <div className="card">
                <h3 className="font-medium text-gray-900 mb-1">Examination Settings</h3>
                <p className="text-sm text-gray-500 mb-4">Configure how exam scores are calculated across multiple exam types.</p>
                <div className="flex items-center justify-between gap-4">
                  <div className="flex-1">
                    <p className="text-sm font-medium text-gray-700">Weighted Average</p>
                    <p className="text-xs text-gray-500 mt-0.5">
                      When enabled, each exam type's contribution to the final score is scaled by its weight
                      (e.g., Mid-term 30%, Final 70%). When disabled, simple averaging is used.
                    </p>
                  </div>
                  <button
                    onClick={() => examConfigMutation.mutate({
                      weighted_average_enabled: !school?.exam_config?.weighted_average_enabled
                    })}
                    disabled={examConfigMutation.isPending}
                    className={`relative inline-flex h-6 w-11 flex-shrink-0 items-center rounded-full transition-colors ${
                      school?.exam_config?.weighted_average_enabled
                        ? 'bg-primary-600' : 'bg-gray-300'
                    }`}
                  >
                    <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                      school?.exam_config?.weighted_average_enabled ? 'translate-x-6' : 'translate-x-1'
                    }`} />
                  </button>
                </div>
                <div className="mt-5 pt-4 border-t border-gray-100">
                  <p className="text-sm font-medium text-gray-700">Report Card Comments (AI)</p>
                  <p className="text-xs text-gray-500 mt-0.5 mb-3">
                    How the automatic report card comments are written. Comments already generated are not changed; use Regenerate on the Results page.
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-500 mb-1">Tone</label>
                      <select
                        value={commentSettings.comment_tone}
                        onChange={e => updateCommentSetting('comment_tone', e.target.value)}
                        className="input w-full text-sm"
                      >
                        <option value="warm">Warm and encouraging</option>
                        <option value="formal">Formal and professional</option>
                        <option value="brief">Brief and factual</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-500 mb-1">Length (per subject)</label>
                      <select
                        value={commentSettings.comment_length}
                        onChange={e => updateCommentSetting('comment_length', e.target.value)}
                        className="input w-full text-sm"
                      >
                        <option value="short">Short (1 sentence)</option>
                        <option value="standard">Standard (2 sentences)</option>
                        <option value="detailed">Detailed (3 sentences)</option>
                      </select>
                    </div>
                  </div>
                  <div className="mt-3">
                    <label className="block text-xs font-medium text-gray-500 mb-1">School guidance (optional)</label>
                    <textarea
                      value={commentSettings.comment_phrases}
                      onChange={e => updateCommentSetting('comment_phrases', e.target.value)}
                      rows={2}
                      maxLength={300}
                      placeholder="e.g. Address parents as guardians. Use British spelling. End with a wish for the next term."
                      className="input w-full text-sm"
                    />
                    <p className="text-[11px] text-gray-400 mt-0.5">{commentSettings.comment_phrases.length}/300 characters. The AI follows this as long as it does not break its accuracy rules.</p>
                  </div>
                  <button
                    onClick={() => examConfigMutation.mutate(commentSettings)}
                    disabled={!commentDraft || examConfigMutation.isPending}
                    className="btn btn-primary text-sm mt-3 disabled:opacity-50"
                  >
                    {examConfigMutation.isPending ? 'Saving...' : 'Save Comment Settings'}
                  </button>
                </div>
                {examConfigMutation.isError && (
                  <p className="text-sm text-red-600 mt-2">{getErrorMessage(examConfigMutation.error, 'Failed to update exam config')}</p>
                )}
              </div>

              {/* Attendance Risk Predictor Settings */}
              <div className="card">
                <h3 className="font-medium text-gray-900 mb-1">Attendance Risk Predictor</h3>
                <p className="text-sm text-gray-500 mb-4">
                  Students at or below this attendance percentage are flagged as at-risk on the dashboard.
                </p>
                <div className="flex items-center gap-3">
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="1"
                    className="input-field w-24"
                    value={riskThresholdInput ?? school?.attendance_config?.risk_threshold ?? 75}
                    onChange={(e) => setRiskThresholdInput(e.target.value)}
                  />
                  <span className="text-sm text-gray-500">%</span>
                  <button
                    onClick={() => attendanceConfigMutation.mutate({
                      risk_threshold: Number(riskThresholdInput ?? school?.attendance_config?.risk_threshold ?? 75)
                    })}
                    disabled={attendanceConfigMutation.isPending || riskThresholdInput === null}
                    className="btn-secondary"
                  >
                    Save
                  </button>
                </div>
                {attendanceConfigMutation.isError && (
                  <p className="text-sm text-red-600 mt-2">{getErrorMessage(attendanceConfigMutation.error, 'Failed to update attendance config')}</p>
                )}
              </div>
            </>
          ) : (
            <div className="card text-center py-8 text-gray-500">No school data available.</div>
          )}
        </div>
      )}

      {/* Users Tab */}
      {activeTab === 'users' && canManageUsers && (
        <div className="space-y-6">
          {/* Actions */}
          <div className="flex flex-col sm:flex-row gap-3 sm:items-center sm:justify-between">
            <div className="flex flex-col sm:flex-row gap-2 flex-1">
              <input
                type="text"
                placeholder="Search by name, username, or email..."
                value={userSearch}
                onChange={(e) => setUserSearch(e.target.value)}
                className="input flex-1"
              />
              <select
                value={userRoleFilter}
                onChange={(e) => setUserRoleFilter(e.target.value)}
                className="input w-full sm:w-40"
              >
                <option value="">All Roles</option>
                {FILTERABLE_ROLES.map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </div>
            <Button
              onClick={() => { setUserForm({ ...EMPTY_USER_FORM }); setEditingUser(null); setUserError(''); setShowUserModal(true) }}
              className="whitespace-nowrap"
            >
              Add User
            </Button>
          </div>

          {/* User List */}
          <div className="card">
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-medium text-gray-900">School Users ({filteredUsers.length})</h3>
              {!usersLoading && filteredUsers.length > 0 && <ViewToggle view={view} onChange={setView} />}
            </div>
            {usersLoading ? (
              <LoadingState label="Loading..." />
            ) : filteredUsers.length === 0 ? (
              <div className="text-center py-8">
                <p className="text-gray-500 mb-2">No users found</p>
                <p className="text-sm text-gray-400">Click "Add User" to create a new user</p>
              </div>
            ) : view === 'cards' ? (
              <CardGrid>
                {filteredUsers.map((u) => (
                  <RecordCard
                    key={u.id}
                    title={u.first_name || u.last_name ? `${u.first_name} ${u.last_name}`.trim() : u.username}
                    meta={u.email || `@${u.username}`}
                    status={
                      <span className={`px-2 py-0.5 rounded text-xs font-medium whitespace-nowrap ${ROLE_COLORS[u.role] || TONE.neutral}`}>
                        {ROLE_LABELS[u.role] || u.role}
                      </span>
                    }
                    fields={[
                      {
                        label: 'Status',
                        value: (
                          <span className={`px-2 py-0.5 rounded text-xs font-medium ${u.is_active ? TONE.success : TONE.neutral}`}>
                            {u.is_active ? 'Active' : 'Inactive'}
                          </span>
                        ),
                      },
                    ]}
                    actions={allowableRoles.includes(u.role) ? [
                      { label: 'Edit', tone: 'primary', onClick: () => openEditUser(u) },
                      { label: 'Reset Password', tone: 'primary', onClick: () => setResetUser(u) },
                      { label: u.is_active ? 'Deactivate' : 'Activate', tone: u.is_active ? 'danger' : 'success', onClick: () => toggleUserActiveMutation.mutate({ id: u.id, is_active: !u.is_active }) },
                    ] : []}
                  />
                ))}
              </CardGrid>
            ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-gray-200">
                    <thead className="bg-gray-50">
                      <tr>
                        <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">User</th>
                        <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Email</th>
                        <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Role</th>
                        <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Status</th>
                        <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {filteredUsers.map((u) => (
                        <tr key={u.id}>
                          <td className="px-4 py-3">
                            <div className="text-sm font-medium text-gray-900">{u.first_name || u.last_name ? `${u.first_name} ${u.last_name}`.trim() : u.username}</div>
                            <div className="text-xs text-gray-500">@{u.username}</div>
                          </td>
                          <td className="px-4 py-3 text-sm text-gray-600">{u.email || '-'}</td>
                          <td className="px-4 py-3 text-center">
                            <span className={`px-2 py-0.5 rounded text-xs font-medium ${ROLE_COLORS[u.role] || TONE.neutral}`}>
                              {ROLE_LABELS[u.role] || u.role}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <span className={`px-2 py-0.5 rounded text-xs font-medium ${u.is_active ? TONE.success : TONE.neutral}`}>
                              {u.is_active ? 'Active' : 'Inactive'}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-center">
                            {allowableRoles.includes(u.role) ? (
                              <>
                                <button onClick={() => openEditUser(u)} className="text-sm text-primary-600 hover:underline mr-3">Edit</button>
                                <button onClick={() => setResetUser(u)} className="text-sm text-primary-600 hover:underline mr-3">Reset Password</button>
                                <button
                                  onClick={() => toggleUserActiveMutation.mutate({ id: u.id, is_active: !u.is_active })}
                                  className={`text-sm ${u.is_active ? 'text-red-600' : 'text-green-600'} hover:underline`}
                                >
                                  {u.is_active ? 'Deactivate' : 'Activate'}
                                </button>
                              </>
                            ) : (
                              <span className="text-xs text-gray-400">-</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
            )}
          </div>
        </div>
      )}

      {/* Add/Edit User Modal */}
      {showUserModal && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="bg-white rounded-lg shadow-xl w-full max-w-md max-h-[90vh] overflow-y-auto">
            <div className="p-6">
              <h3 className="text-lg font-semibold mb-4">{editingUser ? 'Edit User' : 'Add User'}</h3>
              <form onSubmit={handleUserSubmit} className="space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <Field label="First Name">
<input type="text" value={userForm.first_name} onChange={(e) => setUserForm(f => ({ ...f, first_name: e.target.value }))} className="input-field" placeholder="First name" />
</Field>
                  <Field label="Last Name">
<input type="text" value={userForm.last_name} onChange={(e) => setUserForm(f => ({ ...f, last_name: e.target.value }))} className="input-field" placeholder="Last name" />
</Field>
                </div>
                <Field label="Username" required>
<input type="text" value={userForm.username} onChange={(e) => setUserForm(f => ({ ...f, username: e.target.value }))} className="input-field" required disabled={!!editingUser} placeholder="Username for login" />
</Field>
                <Field label="Email">
<input type="email" value={userForm.email} onChange={(e) => setUserForm(f => ({ ...f, email: e.target.value }))} className="input-field" placeholder="Email address" />
</Field>
                {!editingUser && (
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="label">Password *</label>
                      <PasswordInput value={userForm.password} onChange={(e) => setUserForm(f => ({ ...f, password: e.target.value }))} className="input-field" required placeholder="Min 8 characters" />
                    </div>
                    <div>
                      <label className="label">Confirm Password *</label>
                      <PasswordInput value={userForm.confirm_password} onChange={(e) => setUserForm(f => ({ ...f, confirm_password: e.target.value }))} className="input-field" required placeholder="Confirm" />
                    </div>
                  </div>
                )}
                <Field label="Role" required>
<select value={userForm.role} onChange={(e) => setUserForm(f => ({ ...f, role: e.target.value }))} className="input-field" required>
                    {allowableRoles.map(role => (
                      <option key={role} value={role}>{ROLE_LABELS[role] || role}</option>
                    ))}
                  </select>
</Field>
                {userForm.role === 'MANAGER' && (
                  <label className="flex items-center gap-2 text-sm text-gray-700">
                    <input type="checkbox" checked={!!userForm.can_manage_finance} onChange={(e) => setUserForm(f => ({ ...f, can_manage_finance: e.target.checked }))} />
                    Can manage finance and fees
                  </label>
                )}
                <Field label="Phone">
<input type="text" value={userForm.phone} onChange={(e) => setUserForm(f => ({ ...f, phone: e.target.value }))} className="input-field" placeholder="Phone number" />
</Field>
                {userError && <p className="text-sm text-red-600">{userError}</p>}
                <div className="flex gap-3 pt-2">
                  <Button variant="secondary" type="button" onClick={closeUserModal} className="flex-1">Cancel</Button>
                  <Button type="submit" disabled={createUserMutation.isPending || updateUserMutation.isPending} className="flex-1">
                    {(createUserMutation.isPending || updateUserMutation.isPending) ? 'Saving...' : editingUser ? 'Update' : 'Create User'}
                  </Button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}

      {resetUser && <ResetPasswordModal user={resetUser} onClose={() => setResetUser(null)} />}

      <ConfirmModalRoot />
    </div>
  )
}
