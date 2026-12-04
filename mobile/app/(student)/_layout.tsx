import React from 'react';
import PersonaTabs, { type TabSpec } from '../../components/nav/PersonaTabs';

const TABS: TabSpec[] = [
  { name: 'dashboard', title: 'Home', icon: 'home-outline' },
  { name: 'schedule', title: 'Schedule', icon: 'calendar-outline' },
  { name: 'assignments', title: 'Tasks', icon: 'create-outline', stack: true },
  { name: 'results', title: 'Results', icon: 'ribbon-outline' },
  { name: 'more', title: 'More', icon: 'menu-outline' },
];

// Opened from More or the Home screen; no tab of their own.
const HIDDEN = ['report', 'my-profile', 'attendance', 'fees', 'exam-schedule', 'library', 'transport', 'ai-helper', 'profile', 'inbox', 'change-password'];

const TITLES: Record<string, string> = {
  report: 'My Report',
  'my-profile': 'My Profile',
  attendance: 'Attendance',
  fees: 'Fees',
  'exam-schedule': 'Exam Schedule',
  library: 'Library',
  transport: 'Transport',
  'ai-helper': 'AI Study Helper',
  profile: 'My Profile',
  inbox: 'Notifications',
  'change-password': 'Change Password',
};

export default function StudentLayout() {
  return <PersonaTabs persona="student" tabs={TABS} hidden={HIDDEN} titles={TITLES} />;
}
