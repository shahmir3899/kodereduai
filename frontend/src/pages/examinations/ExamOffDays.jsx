import { useQuery } from '@tanstack/react-query'
import { examinationsApi } from '../../services/api'

const formatDate = (iso) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })

/** The two off-day settings of an exam, as tick boxes. Shared by the wizard and the date sheet. */
export function OffDaySwitches({ auto, after, onChange, disabled = false }) {
  return (
    <div className="space-y-2 text-sm text-gray-700">
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-0.5 rounded border-gray-300" checked={auto} disabled={disabled}
          onChange={(e) => onChange({ auto_off_days: e.target.checked })} />
        <span>
          Mark classes off on days between their papers
          <span className="block text-xs text-gray-500">Attendance shows N/A for those classes only. Staff are not affected.</span>
        </span>
      </label>
      {auto && (
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-0.5 rounded border-gray-300" checked={after} disabled={disabled}
            onChange={(e) => onChange({ off_after_last_paper: e.target.checked })} />
          <span>Also off after a class finishes its last paper, until the exam ends</span>
        </label>
      )}
    </div>
  )
}

/** Wizard preview step: the switches plus the off days this date sheet will make, day by day. */
export default function ExamOffDays({ request, auto, after, onChange }) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['examOffDayPreview', request],
    queryFn: () => examinationsApi.previewExamOffDays(request),
  })
  const preview = data?.data
  // Until the admin chooses, the exam type decides: monthly tests run alongside normal lessons.
  const isAuto = auto ?? preview?.suggested ?? false

  const byDate = {}
  ;[...(preview?.between || []), ...(after ? preview?.after || [] : [])].forEach(({ date, sections }) => {
    byDate[date] = [...(byDate[date] || []), ...sections]
  })
  const days = Object.keys(byDate).sort()

  return (
    <div>
      <h3 className="text-sm font-semibold text-gray-700 mb-2">Off Days</h3>
      <OffDaySwitches auto={isAuto} after={after} onChange={onChange} disabled={isLoading} />
      {isAuto && (
        <div className="mt-3 space-y-1 max-h-40 overflow-y-auto">
          {isLoading && <p className="text-xs text-gray-500">Working out the off days...</p>}
          {isError && <p className="text-xs text-red-600">The off days could not be previewed. They will still be added.</p>}
          {preview && days.length === 0 && <p className="text-xs text-gray-500">No off days: no class has a free day between its papers.</p>}
          {days.map((date) => (
            <div key={date} className="flex flex-col gap-0.5 py-1.5 px-3 bg-gray-50 rounded text-sm sm:flex-row sm:justify-between sm:gap-3">
              <span className="font-medium text-gray-800 whitespace-nowrap">{formatDate(date)}</span>
              <span className="text-xs text-gray-600 sm:text-right">{byDate[date].join(', ')} off</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
