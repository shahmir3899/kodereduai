import { Link, useParams } from 'react-router-dom'
import StudentReportView from '../../components/StudentReportView'

export default function ChildReport() {
  const { studentId } = useParams()
  return (
    <div className="space-y-4">
      <div>
        <Link to={`/parent/children/${studentId}`} className="text-sm text-blue-600 hover:text-blue-700">&larr; Back</Link>
        <h1 className="mt-1 text-xl font-bold text-gray-900">Progress Report</h1>
      </div>
      <StudentReportView studentId={Number(studentId)} />
    </div>
  )
}
