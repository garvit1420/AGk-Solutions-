import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Upload } from 'lucide-react'

import { Select, SuccessAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dropzone } from '@/components/ui/dropzone'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ApiError } from '@/lib/api'
import { rollFromName } from './rollFromName'
import { uploadCopy } from './uploadCopy'

interface Student {
  roll_no: number
  name: string
  uploaded: boolean
}

/** Many sheets at once, each matched to a student before anything is sent. */
export function BulkCopyUpload({ paperId, students }: { paperId: number; students: Student[] }) {
  const queryClient = useQueryClient()
  const [files, setFiles] = useState<File[]>([])
  // Keyed by the file itself, so removing one row cannot shift another's student.
  const [picked, setPicked] = useState(() => new Map<File, string>())
  const byRoll = new Map(students.map((s) => [String(s.roll_no), s]))
  const rollOf = (file: File) => {
    const roll = picked.get(file) ?? rollFromName(file.name)
    return byRoll.has(roll) ? roll : ''
  }
  const rolls = files.map(rollOf)
  const twice = new Set(rolls.filter((roll, i) => roll && rolls.indexOf(roll) !== i))
  const unmatched = rolls.filter((roll) => !roll).length
  const ready = files.length > 0 && unmatched === 0 && twice.size === 0

  const submit = useMutation({
    // One at a time: a file that fails stays in the list and the rest still go.
    mutationFn: async (batch: File[]) => {
      let added = 0
      const failed: string[] = []
      for (const file of batch) {
        try {
          await uploadCopy(paperId, rollOf(file), file)
          added += 1
          setFiles((current) => current.filter((f) => f !== file))
        } catch (error) {
          const reason =
            error instanceof ApiError
              ? (Object.values(error.fieldErrors).flat()[0] ?? error.detail)
              : 'could not be uploaded'
          failed.push(`${file.name}: ${reason}`)
        }
      }
      return { added, failed }
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['scanned-copies', paperId] }),
  })

  return (
    <Card>
      <CardHeader>
        <CardTitle>Upload many at once</CardTitle>
        <CardDescription>
          One file per student. Name each file with the roll number (for example 7.pdf) and it is matched by
          itself; otherwise choose the student below.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {submit.data && submit.data.added > 0 && <SuccessAlert>Added {submit.data.added} sheet(s).</SuccessAlert>}
        {submit.data && submit.data.failed.length > 0 && (
          <ul className="list-disc pl-5 text-sm text-destructive">
            {submit.data.failed.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        )}
        <Dropzone
          label="Answer sheets"
          hint="Drag all of them here"
          files={files}
          onChange={(next) => {
            if (submit.isPending) return
            submit.reset()
            setFiles(next)
          }}
          maxFiles={students.length || 1}
        />
        {files.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>File</TableHead>
                <TableHead>Student</TableHead>
                <TableHead>Note</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {files.map((file, i) => {
                const roll = rollOf(file)
                return (
                  <TableRow key={`${file.name}-${file.size}-${i}`}>
                    <TableCell className="max-w-48 truncate">{file.name}</TableCell>
                    <TableCell>
                      <Select
                        aria-label={`Student for ${file.name}`}
                        value={roll}
                        disabled={submit.isPending}
                        onChange={(e) => setPicked(new Map(picked).set(file, e.target.value))}
                      >
                        <option value="">Choose a student…</option>
                        {students.map((s) => (
                          <option key={s.roll_no} value={s.roll_no}>
                            {s.roll_no}. {s.name}
                          </option>
                        ))}
                      </Select>
                    </TableCell>
                    <TableCell className={!roll || twice.has(roll) ? 'text-destructive' : 'text-muted-foreground'}>
                      {!roll
                        ? 'Not matched'
                        : twice.has(roll)
                          ? 'Two files for this student'
                          : byRoll.get(roll)?.uploaded
                            ? 'Replaces the sheet already added'
                            : 'Ready'}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        )}
        <Button className="w-fit" disabled={!ready || submit.isPending} onClick={() => submit.mutate(files)}>
          {submit.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
          Upload {files.length || ''}
        </Button>
      </CardContent>
    </Card>
  )
}
