import { Loader2 } from 'lucide-react'

import { Button } from '@/components/ui/button'

export function FullPageSpinner() {
  return (
    <div className="flex min-h-svh items-center justify-center" role="status" aria-live="polite">
      <Loader2 className="size-6 animate-spin text-muted-foreground" aria-hidden />
      <span className="sr-only">Loading</span>
    </div>
  )
}

interface FullPageMessageProps {
  title: string
  description: string
  actionLabel?: string
  onAction?: () => void
}

export function FullPageMessage({ title, description, actionLabel, onAction }: FullPageMessageProps) {
  return (
    <div className="flex min-h-svh items-center justify-center px-4">
      <div className="max-w-sm text-center">
        <h1 className="text-lg font-semibold">{title}</h1>
        <p className="mt-2 text-sm text-muted-foreground">{description}</p>
        {actionLabel && onAction && (
          <Button className="mt-6" onClick={onAction}>
            {actionLabel}
          </Button>
        )}
      </div>
    </div>
  )
}
