import { useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { questionPaperApi } from '../services/api'

/** aiOff: Google refused the paper reading AI lately (no credit), so "Read with AI" is grey. Unknown counts as on. */
export function usePaperAiOff() {
  const queryClient = useQueryClient()
  const { data } = useQuery({
    queryKey: ['paperAiStatus'],
    queryFn: () => questionPaperApi.getPaperAiStatus(),
    staleTime: 0,
    refetchInterval: 5 * 60 * 1000,
  })
  const recheckAi = useCallback(() => queryClient.invalidateQueries({ queryKey: ['paperAiStatus'] }), [queryClient])
  return { aiOff: data?.data?.available === false, recheckAi }
}
