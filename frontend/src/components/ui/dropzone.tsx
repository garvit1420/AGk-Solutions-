import { cn } from "cn"
import { FileText, Upload, X } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"

function Thumbnail({ file, onRemove }: { file: File; onRemove: () => void }) {
  const url = useMemo(
    () => (file.type.startsWith("image/") ? URL.createObjectURL(file) : null),
    [file]
  )
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url])

  return (
    <li className="relative w-24">
      <div className="flex size-24 items-center justify-center overflow-hidden rounded-lg border bg-muted">
        {url ? (
          <img src={url} alt="" className="size-full object-cover" />
        ) : (
          <FileText className="size-8 text-muted-foreground" aria-hidden />
        )}
      </div>
      <div className="mt-1 truncate text-xs text-muted-foreground" title={file.name}>
        {file.name}
      </div>
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${file.name}`}
        className="absolute -top-2 -right-2 rounded-full border bg-background p-0.5 shadow-sm"
      >
        <X className="size-3.5" />
      </button>
    </li>
  )
}

/** Drag files in or click to choose them; chosen files show as thumbnails. */
function Dropzone({
  label,
  hint,
  files,
  onChange,
  maxFiles = 1,
}: {
  label: string
  hint: string
  files: File[]
  onChange: (files: File[]) => void
  maxFiles?: number
}) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)

  function add(list: FileList | null) {
    if (!list?.length) return
    const added = Array.from(list)
    const next = maxFiles === 1 ? added : [...files, ...added]
    onChange(next.slice(0, maxFiles))
  }

  return (
    <div className="grid content-start gap-3">
      <button
        type="button"
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          add(e.dataTransfer.files)
        }}
        className={cn(
          "flex min-h-32 flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed p-4 text-center outline-none transition-colors focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50",
          over ? "border-primary bg-accent" : "border-input hover:bg-muted/50"
        )}
      >
        <Upload className="size-5 text-muted-foreground" aria-hidden />
        <span className="text-sm font-medium">{label}</span>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </button>
      <input
        ref={input}
        type="file"
        className="sr-only"
        accept="application/pdf,image/png,image/jpeg"
        multiple={maxFiles > 1}
        aria-label={label}
        tabIndex={-1}
        onChange={(e) => {
          add(e.target.files)
          e.target.value = ""
        }}
      />
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-3">
          {files.map((file, i) => (
            <Thumbnail
              key={`${file.name}-${file.size}-${i}`}
              file={file}
              onRemove={() => onChange(files.filter((_, j) => j !== i))}
            />
          ))}
        </ul>
      )}
    </div>
  )
}

export { Dropzone }
