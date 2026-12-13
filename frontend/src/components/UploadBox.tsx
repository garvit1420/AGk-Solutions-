import { useRef, useState } from 'react'
import type { LucideIcon } from 'lucide-react'
import { Loader2 } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { ApiError } from '@/lib/api'
import type { RowError } from '@/lib/api'
import type { UploadResponse } from '@/types/api'

interface UploadBoxProps<T> {
  label: string
  hint: string
  icon: LucideIcon
  upload: (file: File) => Promise<T>
  onSuccess: (response: T) => void
  disabled?: boolean
}

/** File picker that uploads immediately and lists any row-level errors. */
export function UploadBox<T = UploadResponse>({
  label,
  hint,
  icon: Icon,
  upload,
  onSuccess,
  disabled,
}: UploadBoxProps<T>) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<{ detail: string; rows: RowError[] } | null>(null)

  async function handle(file: File) {
    setBusy(true)
    setProblem(null)
    try {
      onSuccess(await upload(file))
    } catch (error) {
      if (error instanceof ApiError) {
        const rows = error.rowErrors
        setProblem({
          detail: rows.length ? `The file was not imported: ${rows.length} row(s) need fixing.` : error.detail,
          rows,
        })
      } else {
        setProblem({ detail: 'Upload failed. Check your connection and try again.', rows: [] })
      }
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  return (
    <div className="grid gap-2">
      <div className="flex items-center gap-2">
        <input
          ref={input}
          type="file"
          accept=".xlsx,.csv"
          className="sr-only"
          aria-label={label}
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) void handle(file)
          }}
        />
        <Button variant="outline" disabled={busy || disabled} onClick={() => input.current?.click()}>
          {busy ? <Loader2 className="animate-spin" aria-hidden /> : <Icon aria-hidden />}
          {label}
        </Button>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </div>
      {problem && (
        <Alert variant="destructive">
          <AlertDescription>
            <p>{problem.detail}</p>
            {problem.rows.length > 0 && (
              <ul className="mt-2 max-h-48 list-disc overflow-auto pl-5 text-xs">
                {problem.rows.map((r, i) => (
                  <li key={i}>
                    Row {r.row}{r.column ? `, ${r.column}` : ''}: {r.message}
                  </li>
                ))}
              </ul>
            )}
          </AlertDescription>
        </Alert>
      )}
    </div>
  )
}
