import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ErrorAlert, PageHeader, ToneBadge } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { buttonVariants } from '@/components/ui/button-variants'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { apiFetch } from '@/lib/api'
import { BulkCopyUpload } from './BulkCopyUpload'
import { uploadCopy } from './uploadCopy'

interface Copies {
  enabled: boolean
  students: { roll_no: number; name: string; uploaded: boolean }[]
}

export function CopiesTab({ paperId }: { paperId: number }) {
  const queryClient = useQueryClient()
  const key = ['scanned-copies', paperId]
  const copies = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiFetch<Copies>(`/papers/${paperId}/scanned-copies/`, { signal }),
  })
  const upload = useMutation({
    mutationFn: ({ roll, file }: { roll: number; file: File }) => uploadCopy(paperId, String(roll), file),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
  })
  const data = copies.data

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Scanned copies"
        description="A student sees their sheet only after the exam cell approves their request."
      />
      <ErrorAlert error={copies.error ?? upload.error} fallback="That did not work." />
      {copies.isPending && <Skeleton className="h-48 rounded-xl" />}
      {data && !data.enabled && (
        <Alert>
          <AlertDescription className="text-foreground">
            Answer sheet viewing is switched off in Settings.
          </AlertDescription>
        </Alert>
      )}
      {data?.enabled && <BulkCopyUpload paperId={paperId} students={data.students} />}
      {data?.enabled && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Roll</TableHead>
              <TableHead>Student</TableHead>
              <TableHead className="text-right">Scanned sheet</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.students.map((s) => (
              <TableRow key={s.roll_no}>
                <TableCell>{s.roll_no}</TableCell>
                <TableCell>{s.name}</TableCell>
                <TableCell className="text-right">
                  {s.uploaded && <ToneBadge tone="good">Added</ToneBadge>}{' '}
                  <label className={buttonVariants({ variant: 'outline', size: 'sm' })}>
                    {s.uploaded ? 'Replace' : 'Upload'}
                    <input
                      type="file"
                      accept="application/pdf,image/jpeg,image/png"
                      className="sr-only"
                      aria-label={`Scanned sheet for ${s.name}`}
                      disabled={upload.isPending}
                      onChange={(e) => {
                        const file = e.target.files?.[0]
                        if (file) upload.mutate({ roll: s.roll_no, file })
                        e.target.value = ''
                      }}
                    />
                  </label>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  )
}
