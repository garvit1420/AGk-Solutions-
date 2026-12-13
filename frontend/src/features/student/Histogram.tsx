import { cn } from '@/lib/utils'

/** Count of students per 10-point band, with the reader's own band marked. */
export function Histogram({ bins, counts, you_bin }: { bins: number[]; counts: number[]; you_bin: number }) {
  const max = Math.max(...counts, 1)
  const label = (i: number) => `${bins[i]}–${i === bins.length - 1 ? 100 : (bins[i] ?? 0) + 9}`

  return (
    <figure className="m-0" aria-label="Distribution of percentages in your department">
      <ul className="flex h-44 items-end gap-0.5 border-b">
        {counts.map((count, i) => (
          <li
            key={bins[i]}
            className="flex h-full flex-1 flex-col items-center justify-end gap-1"
            title={`${label(i)}%: ${count} student(s)${i === you_bin ? ' (you are here)' : ''}`}
            aria-label={`${label(i)} percent: ${count} students${i === you_bin ? ', including you' : ''}`}
          >
            {i === you_bin && <span className="text-xs font-semibold text-primary">You</span>}
            <span className="text-xs text-muted-foreground tabular-nums">{count || ''}</span>
            <div
              className={cn('w-full max-w-10 rounded-t-sm', i === you_bin ? 'bg-primary' : 'bg-primary/30')}
              style={{ height: `${(count / max) * 70}%` }}
            />
          </li>
        ))}
      </ul>
      <div className="mt-1.5 flex gap-0.5" aria-hidden>
        {bins.map((bin) => (
          <div key={bin} className="flex-1 text-center text-caption text-muted-foreground">
            {bin}
          </div>
        ))}
      </div>
    </figure>
  )
}
