import { useState } from 'react'
import { FileStack, Search } from 'lucide-react'

import { ErrorAlert, PageHeader } from '@/components/common'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { useProjects } from '../api'
import type { DocumentKind } from '../types'
import { BuildToday, ProjectCard } from './BuildToday'

const FILTERS: { value: DocumentKind | ''; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'id_card', label: 'ID cards' },
  { value: 'admit_card', label: 'Admit cards' },
  { value: 'result', label: 'Results' },
]

export function DocumentsPage() {
  const projects = useProjects()
  const [kind, setKind] = useState<DocumentKind | ''>('')
  const [search, setSearch] = useState('')
  const list = (projects.data ?? []).filter(
    (p) => (!kind || p.kind === kind) && (!search || p.name.toLowerCase().includes(search.toLowerCase())),
  )
  return (
    <div className="grid gap-8">
      <BuildToday compact recent={false} />
      <div className="grid gap-4">
        <PageHeader
          title="All document projects"
          description="Reopen a workspace to edit its design, data or links, duplicate it for a new batch, or regenerate."
          actions={
            <div className="flex items-center gap-2">
              <div className="flex rounded-lg border p-0.5" role="tablist" aria-label="Filter by type">
                {FILTERS.map((f) => (
                  <button
                    key={f.value}
                    role="tab"
                    aria-selected={kind === f.value}
                    onClick={() => setKind(f.value)}
                    className={cn('rounded-md px-2.5 py-1 text-sm', kind === f.value ? 'bg-primary/10 font-medium text-primary' : 'text-muted-foreground hover:bg-muted')}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <label className="relative">
                <span className="sr-only">Search projects</span>
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search"
                  className="h-8 w-44 rounded-lg border bg-background pr-2 pl-8 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                />
              </label>
            </div>
          }
        />
        <ErrorAlert error={projects.error} />
        {projects.isPending ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-64 rounded-xl" />
            ))}
          </div>
        ) : list.length === 0 ? (
          <div className="flex flex-col items-center rounded-2xl border border-dashed py-14 text-center">
            <FileStack className="size-8 text-muted-foreground" aria-hidden />
            <p className="mt-3 font-medium">{projects.data?.length ? 'No projects match.' : 'No document projects yet.'}</p>
            <p className="mt-1 max-w-sm text-sm text-muted-foreground">
              Choose ID cards, admit cards or results above to start your first workspace.
            </p>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {list.map((p) => (
              <ProjectCard key={p.id} project={p} large />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
