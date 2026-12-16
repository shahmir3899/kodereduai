import React from 'react';
import ReportCardScreen from '../../components/exams/ReportCardScreen';
import { useClassOptionsForYear } from '../../hooks/useAcademicYear';

// A manager views report cards and downloads them, one at a time or the whole class, and changes nothing.
export default function ManagerReportCards() {
  return <ReportCardScreen useClassOptions={useClassOptionsForYear} canBulk readOnly />;
}
