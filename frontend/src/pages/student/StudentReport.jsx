import { useQuery } from '@tanstack/react-query'
import { studentPortalApi } from '../../services/api'
import StudentReportView from '../../components/StudentReportView'

export default function StudentReport() {
  const { data, isLoading } = useQuery({
    queryKey: ['studentPortalProfile'],
    queryFn: () => studentPortalApi.getProfile().then((r) => r.data?.student),
  })
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold text-gray-900">My Report</h1>
      {isLoading ? (
        <div className="py-10 text-center text-sm text-gray-500">Loading...</div>
      ) : data?.id ? (
        <StudentReportView studentId={data.id} studentName={data.name} />
      ) : (
        <div className="py-10 text-center text-sm text-gray-500">Your student profile is not linked yet.</div>
      )}
    </div>
  )
}
