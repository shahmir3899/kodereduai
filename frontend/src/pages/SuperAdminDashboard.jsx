import { useState } from 'react'
import PageHeader from '../components/ui/PageHeader'
import { useConfirmModal } from '../components/ConfirmModal'
import OverviewTab from './admin/OverviewTab'
import SchoolsTab from './admin/SchoolsTab'
import UsersTab from './admin/UsersTab'
import OrganizationsTab from './admin/OrganizationsTab'
import MembershipsTab from './admin/MembershipsTab'
import ActivityTab from './admin/ActivityTab'
import KuickpayTab from './admin/KuickpayTab'

const TABS = [
  { key: 'overview', label: 'Overview', Component: OverviewTab },
  { key: 'schools', label: 'Schools', Component: SchoolsTab },
  { key: 'users', label: 'Users', Component: UsersTab },
  { key: 'organizations', label: 'Organizations', Component: OrganizationsTab },
  { key: 'memberships', label: 'Memberships', Component: MembershipsTab },
  { key: 'activity', label: 'Activity', Component: ActivityTab },
  { key: 'kuickpay', label: 'Kuickpay', Component: KuickpayTab },
]

export default function SuperAdminDashboard() {
  const { confirm, ConfirmModalRoot } = useConfirmModal()
  const [activeTab, setActiveTab] = useState('overview')
  // A tab mounts (and fetches) the first time it is opened, then stays mounted but hidden,
  // so its search, page and sort survive switching tabs without every tab loading up front.
  const [opened, setOpened] = useState(() => new Set(['overview']))

  const open = (key) => {
    setActiveTab(key)
    setOpened((prev) => (prev.has(key) ? prev : new Set(prev).add(key)))
  }

  return (
    <div>
      <PageHeader title="Platform Administration" subtitle="Manage schools, users, and organizations" className="mb-6" />

      <div className="border-b border-gray-200 mb-6">
        <nav className="-mb-px flex space-x-4 sm:space-x-8 overflow-x-auto">
          {TABS.map((tab) => (
            <button
              key={tab.key}
              onClick={() => open(tab.key)}
              className={`py-2 px-1 border-b-2 font-medium text-sm whitespace-nowrap ${
                activeTab === tab.key
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>
      </div>

      {TABS.filter((tab) => opened.has(tab.key)).map(({ key, Component }) => (
        <div key={key} hidden={activeTab !== key}>
          <Component confirm={confirm} />
        </div>
      ))}

      <ConfirmModalRoot />
    </div>
  )
}
