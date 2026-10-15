import { useId } from 'react'

import { cn } from '@/lib/utils'

const PRODUCT_NAME = 'AGK Results'

/** Brand mark: a mortarboard over a check — results that have been verified. */
export function LogoMark({ className }: { className?: string }) {
  // Unique per instance: the logo appears more than once on a page, and a
  // repeated id would make every copy use the first gradient, which may sit
  // inside a hidden element and then render nothing.
  const gradientId = useId()
  return (
    <svg viewBox="0 0 32 32" className={cn('size-8 shrink-0', className)} aria-hidden>
      <rect width="32" height="32" rx="8" fill={`url(#${gradientId})`} />
      <path d="M16 7.5 5.5 12.5 16 17.5l10.5-5L16 7.5Z" fill="white" />
      <path d="M9.5 15v4.2c0 1.6 2.9 3.3 6.5 3.3s6.5-1.7 6.5-3.3V15" fill="none" stroke="white" strokeWidth="1.8" />
      <path d="m12.6 19.6 2.3 2.2 4.7-4.6" fill="none" stroke="#a5f3c8" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="32" y2="32">
          <stop stopColor="#6366f1" />
          <stop offset="1" stopColor="#4338ca" />
        </linearGradient>
      </defs>
    </svg>
  )
}

export function Logo({ className, inverted }: { className?: string; inverted?: boolean }) {
  return (
    <span className={cn('flex items-center gap-2.5', className)}>
      <LogoMark />
      <span className="leading-tight">
        <span className={cn('block text-[15px] font-semibold tracking-tight', inverted ? 'text-white' : 'text-foreground')}>
          {PRODUCT_NAME}
        </span>
        <span className={cn('block text-[11px]', inverted ? 'text-sidebar-foreground/70' : 'text-muted-foreground')}>
          Verified school results
        </span>
      </span>
    </span>
  )
}
