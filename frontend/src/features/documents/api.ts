import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'

import type {
  DataSource,
  DocBrief,
  DocFull,
  DocumentKind,
  Project,
  ProjectListItem,
  Readiness,
  RunDetail,
  RunSummary,
  SourceRecords,
  StudioMeta,
} from './types'

export const keys = {
  meta: ['documents', 'meta'] as const,
  projects: ['documents', 'projects'] as const,
  project: (id: number) => ['documents', 'project', id] as const,
  readiness: (id: number) => ['documents', 'readiness', id] as const,
  source: (id: number, offset: number, search: string) => ['documents', 'source', id, offset, search] as const,
  run: (id: number) => ['documents', 'run', id] as const,
  runDocs: (id: number, ids: string) => ['documents', 'run-docs', id, ids] as const,
  runs: (projectId: number) => ['documents', 'runs', projectId] as const,
}

export const assetUrl = (id: number) => `/api/documents/assets/${id}/`

/**
 * The studio's writes go to the server one at a time. Autosave, uploads and
 * link edits can otherwise overlap, and SQLite rejects a second concurrent
 * write instead of waiting for it; one queue also keeps revisions in order.
 */
let writes: Promise<unknown> = Promise.resolve()
function serial<T>(run: () => Promise<T>): Promise<T> {
  const next = writes.then(run, run)
  writes = next.catch(() => undefined)
  return next
}

export function useStudioMeta() {
  return useQuery({
    queryKey: keys.meta,
    queryFn: ({ signal }) => apiFetch<StudioMeta>('/documents/meta/', { signal }),
    staleTime: 5 * 60_000,
  })
}

export function useProjects() {
  return useQuery({
    queryKey: keys.projects,
    queryFn: ({ signal }) => apiFetch<ProjectListItem[]>('/documents/projects/', { signal }),
  })
}

export function useProject(id: number) {
  return useQuery({
    queryKey: keys.project(id),
    queryFn: ({ signal }) => apiFetch<Project>(`/documents/projects/${id}/`, { signal }),
    staleTime: Infinity,
  })
}

export function useReadiness(id: number, revision: number | undefined) {
  return useQuery({
    queryKey: [...keys.readiness(id), revision],
    queryFn: ({ signal }) => apiFetch<Readiness>(`/documents/projects/${id}/readiness/`, { signal }),
    enabled: revision !== undefined,
    placeholderData: (previous) => previous,
  })
}

export function useSourceRecords(id: number | null, offset: number, search: string) {
  return useQuery({
    queryKey: keys.source(id ?? 0, offset, search),
    queryFn: ({ signal }) =>
      apiFetch<SourceRecords>(`/documents/sources/${id}/`, { signal, query: { offset, limit: 50, search } }),
    enabled: id !== null,
    placeholderData: (previous) => previous,
  })
}

export function useRun(id: number | null) {
  return useQuery({
    queryKey: keys.run(id ?? 0),
    queryFn: ({ signal }) => apiFetch<RunDetail>(`/documents/runs/${id}/`, { signal }),
    enabled: id !== null,
  })
}

export function useRuns(projectId: number) {
  return useQuery({
    queryKey: keys.runs(projectId),
    queryFn: ({ signal }) => apiFetch<RunSummary[]>(`/documents/projects/${projectId}/runs/`, { signal }),
  })
}

export function useRunDocuments(runId: number | null, ids: number[] | 'all', enabled = true) {
  const idsKey = ids === 'all' ? 'all' : ids.join(',')
  return useQuery({
    queryKey: keys.runDocs(runId ?? 0, idsKey),
    queryFn: ({ signal }) =>
      apiFetch<DocFull[]>(`/documents/runs/${runId}/documents/`, {
        signal,
        query: ids === 'all' ? {} : { ids: idsKey },
      }),
    enabled: runId !== null && enabled && (ids === 'all' || ids.length > 0),
    placeholderData: (previous) => previous,
  })
}

export function useCreateProject() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { name: string; kind: DocumentKind; starter?: string }) =>
      apiFetch<Project>('/documents/projects/', { method: 'POST', body }),
    onSuccess: (project) => {
      client.setQueryData(keys.project(project.id), project)
      void client.invalidateQueries({ queryKey: keys.projects })
    },
  })
}

export function useDuplicateProject() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => apiFetch<Project>(`/documents/projects/${id}/duplicate/`, { method: 'POST' }),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.projects }),
  })
}

export function useDeleteProject() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => apiFetch<void>(`/documents/projects/${id}/`, { method: 'DELETE' }),
    onSuccess: () => void client.invalidateQueries({ queryKey: keys.projects }),
  })
}

/** Writes a fresh project into the cache after any change that returns one. */
export function useProjectCache(id: number) {
  const client = useQueryClient()
  return (project: Project) => {
    client.setQueryData(keys.project(id), project)
    void client.invalidateQueries({ queryKey: keys.readiness(id) })
    void client.invalidateQueries({ queryKey: keys.projects })
  }
}

export function patchProject(id: number, body: Record<string, unknown>) {
  return serial(() =>
    apiFetch<Project | { revision: number; updated_at: string }>(`/documents/projects/${id}/`, {
      method: 'PATCH',
      body,
    }),
  )
}

export function uploadSource(projectId: number, files: File[]) {
  const form = new FormData()
  for (const file of files) form.append('files', file)
  return serial(() =>
    apiFetch<{ source: DataSource; project: Project }>(`/documents/projects/${projectId}/sources/`, {
      method: 'POST',
      body: form,
    }),
  )
}

export function addSchoolSource(projectId: number, dataset: string, params: Record<string, unknown>) {
  return serial(() =>
    apiFetch<{ source: DataSource; project: Project }>(`/documents/projects/${projectId}/sources/`, {
      method: 'POST',
      body: { dataset, params },
    }),
  )
}

export function replaceSource(sourceId: number, files: File[]) {
  const form = new FormData()
  for (const file of files) form.append('files', file)
  return serial(() =>
    apiFetch<{ source: DataSource; project: Project }>(`/documents/sources/${sourceId}/replace/`, {
      method: 'POST',
      body: form,
    }),
  )
}

export function updateSource(sourceId: number, body: Record<string, unknown>) {
  return serial(() =>
    apiFetch<{ source: DataSource; project: Project }>(`/documents/sources/${sourceId}/`, {
      method: 'PATCH',
      body,
    }),
  )
}

export function deleteSource(sourceId: number) {
  return serial(() =>
    apiFetch<Project>(`/documents/sources/${sourceId}/`, { method: 'DELETE' }),
  )
}

export function updateSourceCell(sourceId: number, row: number, column: string, value: unknown) {
  return serial(() =>
    apiFetch<{ source: DataSource; project: Project }>(`/documents/sources/${sourceId}/cell/`, {
      method: 'PATCH',
      body: { row, column, value },
    }),
  )
}

export interface ErpSyncResult {
  dry_run: boolean
  target: 'students' | 'subject_marks'
  updated: number
  created: number
  unchanged: number
  skipped: number
  changes: { id: string; field: string; before: string; after: string }[]
  warnings: string[]
  refreshed_sources: string[]
  project: Project
}

export function syncToErp(
  projectId: number,
  body: {
    source_id: number
    target: 'students' | 'subject_marks'
    mapping: Record<string, string>
    term_id?: number | null
    dry_run: boolean
  },
) {
  return serial(() =>
    apiFetch<ErpSyncResult>(`/documents/projects/${projectId}/sync-erp/`, {
      method: 'POST',
      body,
    }),
  )
}

export function uploadAsset(projectId: number, file: File) {
  const form = new FormData()
  form.append('file', file)
  return serial(() =>
    apiFetch<{ id: number; width: number; height: number; name: string }>(
      `/documents/projects/${projectId}/assets/`,
      { method: 'POST', body: form },
    ),
  )
}

export function importTemplate(projectId: number, file: File, mode: 'editable' | 'appearance') {
  const form = new FormData()
  form.append('file', file)
  form.append('mode', mode)
  return serial(() =>
    apiFetch<Project>(`/documents/projects/${projectId}/import-template/`, { method: 'POST', body: form }),
  )
}

export function applyStarter(projectId: number, starter: string) {
  return serial(() =>
    apiFetch<Project>(`/documents/projects/${projectId}/starter/`, { method: 'POST', body: { starter } }),
  )
}

export function generate(projectId: number) {
  return serial(() =>
    apiFetch<RunSummary>(`/documents/projects/${projectId}/generate/`, { method: 'POST' }),
  )
}

export function approveRun(runId: number, body: { approved?: boolean; ready_only?: boolean }) {
  return serial(() =>
    apiFetch<RunSummary>(`/documents/runs/${runId}/approve/`, { method: 'POST', body }),
  )
}

export function excludeDocument(docId: number, excluded: boolean) {
  return serial(() =>
    apiFetch<DocBrief>(`/documents/documents/${docId}/exclude/`, { method: 'POST', body: { excluded } }),
  )
}

export function runDiscrepancyCheck(runId: number) {
  return serial(() =>
    apiFetch<RunSummary>(`/documents/runs/${runId}/review/`, { method: 'POST' }),
  )
}

export function approveDocument(docId: number, approved: boolean) {
  return serial(() =>
    apiFetch<DocBrief>(`/documents/documents/${docId}/approve/`, { method: 'POST', body: { approved } }),
  )
}

export interface PreviewResponse {
  total: number
  index: number
  draft: null | {
    index: number
    identity: string
    title: string
    status: DocFull['status']
    values: DocFull['values']
    issues: DocFull['issues']
    attributes: DocFull['attributes']
  }
}

export function previewRecord(projectId: number, template: unknown, index: number, signal?: AbortSignal) {
  return apiFetch<PreviewResponse>(`/documents/projects/${projectId}/preview/`, {
    method: 'POST',
    body: { template, index },
    signal,
  })
}
