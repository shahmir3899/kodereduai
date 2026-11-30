import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import Modal from '../../../components/ui/Modal'
import Button from '../../../components/ui/Button'
import { questionPaperApi } from '../../../services/api'
import { useToast } from '../../../components/Toast'
import { stripContent } from './partsDocument'

/** Names a question's design and saves it for the whole school (its parts and size, not what they say). */
export default function SaveDesignDialog({ open, onClose, block, partKinds }) {
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const queryClient = useQueryClient()
  const { showSuccess } = useToast()
  const save = useMutation({
    mutationFn: () => questionPaperApi.saveDesign({
      name: name.trim(),
      parts: stripContent(block?.data?.parts, partKinds),
      based_on: block?.design || '',
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['questionDesigns'] })
      showSuccess(`“${name.trim()}” is saved. Every teacher in this school can start from it.`)
      setName('')
      setError('')
      onClose()
    },
    onError: (err) => {
      const body = err?.response?.data
      setError(body?.name?.[0] || body?.parts?.[0] || body?.error || 'The design could not be saved. Please try again.')
    },
  })
  if (!open) return null
  return (
    <Modal open onClose={onClose} title="Save this design for the school" size="md">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (name.trim()) save.mutate() }}>
        <label className="block">
          <span className="block text-sm font-medium text-gray-700 mb-1">Name</span>
          <input autoFocus dir="auto" value={name} maxLength={120} onChange={(e) => { setName(e.target.value); setError('') }}
            placeholder="e.g. Urdu letter joining, 5 rows"
            className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent" />
        </label>
        <p className="text-xs text-gray-500">The parts, their settings and how many there are are saved. What they say, answers and pictures are not.</p>
        {error && <p className="text-sm text-red-700">{error}</p>}
        <div className="flex justify-end gap-2">
          {/* type="button": Button defaults to submit, and Enter in the name box would "press" Cancel first. */}
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={save.isPending} disabled={!name.trim()}>Save design</Button>
        </div>
      </form>
    </Modal>
  )
}
