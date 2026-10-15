import type { ComponentProps, ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { errorText } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { Severity } from '@/types/api'

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string
  description?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}


export function ErrorAlert({ error, fallback }: { error: unknown; fallback?: string }) {
  if (!error) return null
  return (
    <Alert variant="destructive">
      <AlertCircle aria-hidden />
      <AlertDescription>{errorText(error, fallback)}</AlertDescription>
    </Alert>
  )
}

export function SuccessAlert({ children }: { children: ReactNode }) {
  return (
    <Alert>
      <CheckCircle2 aria-hidden className="text-emerald-600" />
      <AlertDescription className="text-foreground">{children}</AlertDescription>
    </Alert>
  )
}

const SEVERITY_STYLE: Record<Severity, string> = {
  blocker: 'border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300',
  warning:
    'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-300',
  info: 'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900 dark:bg-sky-950 dark:text-sky-300',
}
const SEVERITY_ICON: Record<Severity, typeof Info> = {
  blocker: AlertCircle,
  warning: TriangleAlert,
  info: Info,
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const Icon = SEVERITY_ICON[severity]
  return (
    <Badge variant="outline" className={cn('gap-1 capitalize', SEVERITY_STYLE[severity])}>
      <Icon className="size-3" aria-hidden />
      {severity}
    </Badge>
  )
}

type Tone = 'good' | 'bad' | 'warn' | 'neutral' | 'info'
const TONE_STYLE: Record<Tone, string> = {
  good: 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950 dark:text-emerald-300',
  bad: SEVERITY_STYLE.blocker,
  warn: SEVERITY_STYLE.warning,
  info: SEVERITY_STYLE.info,
  neutral: '',
}

export function ToneBadge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <Badge variant={tone === 'neutral' ? 'secondary' : 'outline'} className={TONE_STYLE[tone]}>
      {children}
    </Badge>
  )
}

export function Select({ className, ...props }: ComponentProps<'select'>) {
  return (
    <select
      className={cn(
        'h-8 rounded-lg border border-input bg-background px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50',
        className,
      )}
      {...props}
    />
  )
}

export function Textarea({ className, ...props }: ComponentProps<'textarea'>) {
  return (
    <textarea
      className={cn(
        'min-h-16 w-full rounded-lg border border-input bg-background px-2.5 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50',
        className,
      )}
      {...props}
    />
  )
}
