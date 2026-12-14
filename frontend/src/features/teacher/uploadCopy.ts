import { apiFetch } from '@/lib/api'

/** Stores one student's scanned sheet for a paper, replacing any earlier one. */
export function uploadCopy(paperId: number, roll: string, file: File) {
  const body = new FormData()
  body.set('roll_no', roll)
  body.set('file', file)
  return apiFetch(`/papers/${paperId}/scanned-copies/`, { method: 'POST', body })
}
