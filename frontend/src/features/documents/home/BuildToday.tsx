import { useState } from 'react'
import type { ComponentType } from 'react'
import { ArrowRight, ArrowUp, Copy, FolderOpen, MoreHorizontal, Sparkles, Trash2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router'

import { ErrorAlert } from '@/components/common'
import { Menu } from '@/components/ui/overlay'
import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

import { useDeleteProject, useDuplicateProject, useProjects } from '../api'
import { TemplateThumbnail } from '../render/DocumentPage'
import type { DocumentKind, ProjectListItem } from '../types'
import { AdmitCardIllustration, IdCardIllustration, ResultIllustration } from './Illustrations'
import { KIND_COPY } from './kinds'
import { NewProjectDialog } from './NewProjectDialog'

/** Roles the server lets into the document studio. */
export const STUDIO_ROLES = new Set(['principal', 'admin', 'class_teacher'])

const CARDS: {
  kind: DocumentKind
  title: string
  text: string
  art: ComponentType
  tint: string
  glow: string
  accent: string
}[] = [
  {
    kind: 'id_card',
    title: 'ID Cards',
    text: 'Photo identity cards for a section, a batch or the whole institution.',
    art: IdCardIllustration,
    tint: 'from-indigo-50 via-white to-violet-50',
    glow: 'bg-indigo-300/40',
    accent: 'text-indigo-700',
  },
  {
    kind: 'admit_card',
    title: 'Admit Cards',
    text: 'Examination admit cards with candidate details and the timetable.',
    art: AdmitCardIllustration,
    tint: 'from-teal-50 via-white to-emerald-50',
    glow: 'bg-teal-300/40',
    accent: 'text-teal-700',
  },
  {
    kind: 'result',
    title: 'Results',
    text: 'Grade cards and marksheets from subject-wise marks, with totals and grades.',
    art: ResultIllustration,
    tint: 'from-amber-50 via-white to-orange-50',
    glow: 'bg-amber-300/40',
    accent: 'text-amber-700',
  },
]

/** The "What to build today?" section: start a document project or reopen one. */
export function BuildToday({ compact = false, recent = true }: { compact?: boolean; recent?: boolean }) {
  const user = useCurrentUser()
  const [creating, setCreating] = useState<{ kind: DocumentKind; name: string } | null>(null)
  const [prompt, setPrompt] = useState('')
  const [promptKind, setPromptKind] = useState<DocumentKind>('id_card')
  const firstName = user.full_name.split(' ')[0] || user.username

  return (
    <section aria-labelledby="build-today" className="relative isolate overflow-hidden rounded-3xl border bg-card px-5 py-8 sm:px-10 sm:py-10">
      <div className="pointer-events-none absolute -top-24 -left-16 -z-10 size-80 rounded-full bg-indigo-200/50 blur-3xl" />
      <div className="pointer-events-none absolute -right-10 -bottom-32 -z-10 size-96 rounded-full bg-rose-100/60 blur-3xl" />
      <div className="pointer-events-none absolute top-10 right-1/3 -z-10 size-64 rounded-full bg-sky-100/70 blur-3xl" />

      <div className="mx-auto max-w-5xl">
        <p className="flex items-center gap-1.5 text-sm font-medium text-muted-foreground">
          <Sparkles className="size-4 text-violet-500" aria-hidden /> Document studio
        </p>
        <h2 id="build-today" className="mt-2 text-3xl font-semibold tracking-tight sm:text-5xl">
          <span className="bg-gradient-to-r from-indigo-600 via-violet-500 to-rose-500 bg-clip-text text-transparent">
            Hello, {firstName}.
          </span>
          <span className="block text-slate-400">What to build today?</span>
        </h2>

        <form
          className="mt-7 flex flex-col gap-2 rounded-[1.75rem] border bg-background/90 p-2 shadow-[0_8px_30px_-12px_rgba(79,70,229,0.25)] backdrop-blur sm:flex-row sm:items-center"
          onSubmit={(e) => {
            e.preventDefault()
            setCreating({ kind: promptKind, name: prompt.trim() })
          }}
        >
          <label htmlFor="new-project-prompt" className="sr-only">
            Name a new document project
          </label>
          <input
            id="new-project-prompt"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={`Name your project, e.g. “${KIND_COPY[promptKind].examples[0]}”`}
            className="h-11 min-w-0 flex-1 bg-transparent px-4 text-base outline-none placeholder:text-muted-foreground/70"
            maxLength={160}
          />
          <div className="flex items-center gap-1 px-1" role="radiogroup" aria-label="Document type">
            {CARDS.map((c) => (
              <button
                key={c.kind}
                type="button"
                role="radio"
                aria-checked={promptKind === c.kind}
                onClick={() => setPromptKind(c.kind)}
                className={cn(
                  'rounded-full px-3 py-1.5 text-sm transition-colors',
                  promptKind === c.kind ? 'bg-primary/10 font-medium text-primary' : 'text-muted-foreground hover:bg-muted',
                )}
              >
                {c.title}
              </button>
            ))}
            <button
              type="submit"
              className="ml-1 flex size-10 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-md transition-transform hover:scale-105"
              aria-label="Create project"
            >
              <ArrowUp className="size-5" />
            </button>
          </div>
        </form>

        <div className="mt-6 grid gap-4 sm:grid-cols-3">
          {CARDS.map((card) => (
            <button
              key={card.kind}
              type="button"
              onClick={() => setCreating({ kind: card.kind, name: '' })}
              className={cn(
                'group relative flex flex-col overflow-hidden rounded-2xl border bg-gradient-to-br p-4 text-left transition-all duration-300 hover:-translate-y-1 hover:shadow-xl hover:shadow-indigo-500/10 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none',
                card.tint,
              )}
            >
              <div className={cn('pointer-events-none absolute -top-10 -right-10 size-32 rounded-full opacity-0 blur-2xl transition-opacity duration-500 group-hover:opacity-100', card.glow)} />
              <div className={cn('mx-auto w-full transition-transform duration-500 group-hover:scale-[1.04]', compact ? 'h-28' : 'h-36')}>
                <card.art />
              </div>
              <div className="mt-3 flex items-center justify-between gap-2">
                <h3 className="text-base font-semibold">{card.title}</h3>
                <span className={cn('flex items-center gap-1 text-sm font-medium opacity-70 transition-all group-hover:gap-2 group-hover:opacity-100', card.accent)}>
                  Create <ArrowRight className="size-4" />
                </span>
              </div>
              <p className="mt-1 text-sm text-muted-foreground">{card.text}</p>
            </button>
          ))}
        </div>

        {recent && <RecentProjects limit={compact ? 4 : 8} />}
      </div>

      <NewProjectDialog
        key={creating ? `${creating.kind}-${creating.name}` : 'closed'}
        kind={creating?.kind ?? null}
        initialName={creating?.name}
        onClose={() => setCreating(null)}
      />
    </section>
  )
}

function RecentProjects({ limit }: { limit: number }) {
  const projects = useProjects()
  if (projects.isPending) {
    return (
      <div className="mt-8 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-20 rounded-xl" />
        ))}
      </div>
    )
  }
  if (projects.error) return <div className="mt-6"><ErrorAlert error={projects.error} /></div>
  const list = projects.data ?? []
  if (list.length === 0) return null
  return (
    <div className="mt-8">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-medium text-muted-foreground">Recent projects</h3>
        <Link to="/documents" className="text-sm font-medium text-primary hover:underline">
          All projects ({list.length})
        </Link>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {list.slice(0, limit).map((p) => (
          <ProjectCard key={p.id} project={p} />
        ))}
      </div>
    </div>
  )
}

export function ProjectCard({ project, large = false }: { project: ProjectListItem; large?: boolean }) {
  const navigate = useNavigate()
  const duplicate = useDuplicateProject()
  const remove = useDeleteProject()
  const run = project.latest_run
  const page = project.template?.page
  return (
    <div
      className={cn(
        'group relative flex items-center gap-3 rounded-xl border bg-background/80 p-2.5 transition-all hover:border-primary/30 hover:shadow-md',
        large && 'flex-col items-stretch p-0',
      )}
    >
      <Link
        to={`/studio/${project.id}`}
        className={cn(
          'flex shrink-0 items-center justify-center overflow-hidden rounded-lg bg-[linear-gradient(135deg,#eef2ff,#f8fafc)]',
          large ? 'h-44 rounded-b-none' : 'size-14',
        )}
        aria-label={`Open ${project.name}`}
      >
        {page && (
          <div className="overflow-hidden rounded-[3px] shadow-sm ring-1 ring-black/5">
            <TemplateThumbnail
              template={project.template}
              width={large ? Math.min(220, (150 * page.width) / page.height) : Math.min(46, (46 * page.width) / page.height)}
            />
          </div>
        )}
      </Link>
      <div className={cn('min-w-0 flex-1', large && 'px-3 pb-3')}>
        <Link to={`/studio/${project.id}`} className="block truncate text-sm font-medium hover:underline">
          {project.name}
        </Link>
        <div className="mt-0.5 truncate text-xs text-muted-foreground">
          {project.kind_label} · {run ? `${run.summary.total} generated` : `${project.source_count} source${project.source_count === 1 ? '' : 's'}`}
        </div>
        {large && <div className="mt-1 text-xs text-muted-foreground">Edited {formatDateTime(project.updated_at)}</div>}
      </div>
      <div className={cn(large && 'absolute top-2 right-2 rounded-lg bg-background/90 shadow-sm')}>
        <Menu
          label={`Actions for ${project.name}`}
          trigger={<MoreHorizontal className="size-4" />}
          items={[
            { label: 'Open', icon: <FolderOpen />, onSelect: () => navigate(`/studio/${project.id}`) },
            {
              label: 'Duplicate',
              icon: <Copy />,
              onSelect: () => duplicate.mutate(project.id, { onSuccess: (copy) => navigate(`/studio/${copy.id}`) }),
            },
            ...(run ? [{ label: 'Open drafts', icon: <ArrowRight />, onSelect: () => navigate(`/studio/${project.id}/drafts`) }] : []),
            {
              label: 'Delete',
              icon: <Trash2 />,
              danger: true,
              onSelect: () => {
                if (window.confirm(`Delete “${project.name}”? Its sources and generated documents are deleted too.`)) {
                  remove.mutate(project.id)
                }
              },
            },
          ]}
        />
      </div>
    </div>
  )
}
