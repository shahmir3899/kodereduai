import React from 'react';
import ResultsScreen from '../../components/exams/ResultsScreen';

// A manager reads results for every class and changes nothing.
export default function ManagerResults() {
  return <ResultsScreen readOnly />;
}
