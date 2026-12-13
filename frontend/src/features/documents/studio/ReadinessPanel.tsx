import type { ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, CircleSlash, Info, Link2, Loader2, ShieldQuestion, Sparkles, XCircle } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import { sourceById } from '../fields'
import type { Issue, Project, Readiness } from '../types'

/**
 * What generation would do right now: how many documents, which links hold,
 * which fields are still open, and what stops it. Everything here comes from
 * the server's dry run of the same pipeline that generates.
 */
export function ReadinessPanel({
  project,
  readiness,
  busy,
  onGenerate,
  onSelectElement,
  onOpenData,
}: {
  project: Project
  readiness: Readiness | undefined
  busy: boolean
  onGenerate: () => void
  onSelectElement: (id: string) => void
  onOpenData: () => void
}) {
  if (!readiness) {
    return (
      <div className="flex items-center gap-2 p-5 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" /> Checking…
      </div>
    )
  }
  const primary = sourceById(project, readiness.primary_source)
  const errors = readiness.config_issues.filter((i) => i.severity === 'error')
  const warnings = readiness.config_issues.filter((i) => i.severity !== 'error')
  const { completeness } = readiness
  const dup = readiness.identity.identity_duplicate ?? 0
  const missingId = readiness.identity.identity_missing ?? 0
  const generatable = readiness.objects - readiness.blocked_objects

  return (
    <div className="grid max-h-[70vh] gap-4 overflow-y-auto p-4">
      <div>
        <p className="text-xs font-medium text-muted-foreground">This would generate</p>
        <p className="text-2xl font-semibold tracking-tight">
          {readiness.objects} document{readiness.objects === 1 ? '' : 's'}
        </p>
        <p className="text-xs text-muted-foreground">
          {primary ? <>One for each record of <b className="font-medium text-foreground">{primary.name}</b>.</> : 'Choose the information that lists who gets a document.'}
          {readiness.blocked_objects > 0 && <> {readiness.blocked_objects} cannot be made until their records are fixed.</>}
        </p>
      </div>

      <ul className="grid gap-2 text-sm">
        <Check ok={Boolean(primary)} label={primary ? `Listing from ${primary.name}` : 'No primary information chosen'} action={!primary ? <LinkButton onClick={onOpenData}>Add data</LinkButton> : undefined} />
        {readiness.links.map((l) => {
          const far = sourceById(project, l.far_source)
          const bad = l.ambiguous > 0
          const partial = l.missing > 0 || l.unreachable > 0
          return (
            <Check
              key={l.relationship}
              ok={!bad && !partial}
              warn={!bad && partial}
              icon={<Link2 className="size-4" />}
              label={
                l.cardinality === 'many'
                  ? `${far?.name ?? 'Source'}: ${l.collection_records} records across ${l.collection} documents`
                  : `${far?.name ?? 'Source'}: ${l.linked} linked${l.missing ? `, ${l.missing} not found` : ''}${l.ambiguous ? `, ${l.ambiguous} ambiguous` : ''}`
              }
            />
          )
        })}
        {(dup > 0 || missingId > 0) && (
          <Check
            ok={false}
            label={[dup && `${dup} records share an identifier`, missingId && `${missingId} have no identifier`].filter(Boolean).join(' · ')}
            action={<LinkButton onClick={onOpenData}>Review</LinkButton>}
          />
        )}
        <Check
          ok={completeness.bound === completeness.total}
          warn={completeness.elements.every((e) => e.state === 'bound' || !e.required)}
          label={`${completeness.bound} of ${completeness.total} fields connected`}
        />
      </ul>

      {completeness.elements.some((e) => e.state !== 'bound') && (
        <div className="flex flex-wrap gap-1">
          {completeness.elements
            .filter((e) => e.state !== 'bound')
            .map((e) => (
              <button
                key={e.id}
                type="button"
                onClick={() => onSelectElement(e.id)}
                className={cn(
                  'rounded-full border px-2 py-0.5 text-xs hover:bg-muted',
                  e.state === 'broken' ? 'border-red-200 text-red-700' : e.required ? 'border-amber-200 text-amber-800' : 'text-muted-foreground',
                )}
              >
                {e.name}
                {e.state === 'broken' && ' · broken'}
              </button>
            ))}
        </div>
      )}

      {errors.length > 0 && <IssueList title="Must be fixed first" issues={errors} tone="error" onSelect={onSelectElement} />}
      {warnings.length > 0 && <IssueList title="Worth a look" issues={warnings} tone="warning" onSelect={onSelectElement} />}

      <div className="flex gap-2 rounded-xl bg-muted/50 p-3 text-xs text-muted-foreground">
        <ShieldQuestion className="size-4 shrink-0" />
        {readiness.review_connected ? (
          <span>The discrepancy review runs on every generated batch and its findings appear with the drafts.</span>
        ) : (
          <span>
            <b className="font-medium text-foreground">Discrepancy review is not connected yet.</b> Generation applies its own safeguards (missing, duplicate and
            ambiguous records, unconnected fields) but does not verify the information itself.
          </span>
        )}
      </div>

      <Button size="lg" disabled={!readiness.can_generate || busy || generatable <= 0} onClick={onGenerate}>
        {busy ? <Loader2 className="animate-spin" /> : <Sparkles />}
        {readiness.can_generate ? `Generate ${readiness.objects} document${readiness.objects === 1 ? '' : 's'}` : 'Fix the problems above to generate'}
      </Button>
    </div>
  )
}

function LinkButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className="text-xs font-medium text-primary hover:underline">
      {children}
    </button>
  )
}

function Check({ ok, warn, label, icon, action }: { ok: boolean; warn?: boolean; label: string; icon?: ReactNode; action?: ReactNode }) {
  return (
    <li className="flex items-center gap-2">
      <span className={cn('shrink-0 [&_svg]:size-4', ok ? 'text-emerald-600' : warn ? 'text-amber-600' : 'text-red-600')}>
        {ok ? icon ?? <CheckCircle2 /> : warn ? <AlertTriangle /> : <XCircle />}
      </span>
      <span className="min-w-0 flex-1">{label}</span>
      {action}
    </li>
  )
}

export function IssueList({ title, issues, tone, onSelect }: { title: string; issues: Issue[]; tone: 'error' | 'warning'; onSelect?: (id: string) => void }) {
  return (
    <div>
      <p className={cn('mb-1 text-xs font-semibold', tone === 'error' ? 'text-red-700' : 'text-amber-800')}>{title}</p>
      <ul className="grid gap-1">
        {issues.map((issue, i) => (
          <li key={`${issue.code}-${i}`}>
            <button
              type="button"
              disabled={!issue.element || !onSelect}
              onClick={() => issue.element && onSelect?.(issue.element)}
              className={cn(
                'flex w-full gap-2 rounded-lg px-2 py-1.5 text-left text-xs enabled:hover:bg-muted',
                tone === 'error' ? 'bg-red-50/60 text-red-900' : 'bg-amber-50/60 text-amber-950',
              )}
            >
              {tone === 'error' ? <CircleSlash className="mt-px size-3.5 shrink-0" /> : <Info className="mt-px size-3.5 shrink-0" />}
              {issue.message}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
