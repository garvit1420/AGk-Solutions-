import { useQuery } from '@tanstack/react-query'
import { useParams, useSearchParams } from 'react-router'

import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api'
import type { Paper } from '@/types/college'
import { AnalysisTab } from './AnalysisTab'
import { CopiesTab } from './CopiesTab'
import { MarksEntryPage } from './MarksEntryPage'

const TABS = [
  { key: 'marks', label: 'Marks' },
  { key: 'checking', label: 'Copy checking' },
  { key: 'analysis', label: 'AI analysis' },
  { key: 'copies', label: 'Scanned copies' },
] as const

export function PaperPage() {
  const { paperId } = useParams()
  const [params, setParams] = useSearchParams()
  const papers = useQuery({
    queryKey: ['papers'],
    queryFn: ({ signal }) => apiFetch<{ results: Paper[] }>('/papers/', { signal }),
  })
  const paper = papers.data?.results.find((p) => String(p.id) === paperId)
  const tabs = TABS.filter((t) => (t.key !== 'analysis' && t.key !== 'checking') || paper?.ai_analysis)
  const tab = tabs.find((t) => t.key === params.get('tab'))?.key ?? 'marks'

  return (
    <div className="grid gap-4">
      <div className="flex gap-2" role="tablist" aria-label="Paper views">
        {tabs.map(({ key, label }) => (
          <Button
            key={key}
            role="tab"
            aria-selected={tab === key}
            variant={tab === key ? 'default' : 'outline'}
            size="sm"
            onClick={() => setParams(key === 'marks' ? {} : { tab: key }, { replace: true })}
          >
            {label}
          </Button>
        ))}
      </div>
      {tab === 'marks' && <MarksEntryPage />}
      {tab === 'checking' && (
        <AnalysisTab key={`checking-${paperId}`} paperId={Number(paperId)} kind="marking" />
      )}
      {tab === 'analysis' && <AnalysisTab key={`analysis-${paperId}`} paperId={Number(paperId)} />}
      {tab === 'copies' && <CopiesTab key={paperId} paperId={Number(paperId)} />}
    </div>
  )
}
