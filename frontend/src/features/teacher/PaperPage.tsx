import { useParams, useSearchParams } from 'react-router'

import { Button } from '@/components/ui/button'
import { AnalysisTab } from './AnalysisTab'
import { CopiesTab } from './CopiesTab'
import { MarksEntryPage } from './MarksEntryPage'

const TABS = [
  { key: 'marks', label: 'Marks' },
  { key: 'analysis', label: 'AI analysis' },
  { key: 'copies', label: 'Scanned copies' },
] as const

export function PaperPage() {
  const { paperId } = useParams()
  const [params, setParams] = useSearchParams()
  const tab = TABS.find((t) => t.key === params.get('tab'))?.key ?? 'marks'

  return (
    <div className="grid gap-4">
      <div className="flex gap-2" role="tablist" aria-label="Paper views">
        {TABS.map(({ key, label }) => (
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
      {tab === 'analysis' && <AnalysisTab key={paperId} paperId={Number(paperId)} />}
      {tab === 'copies' && <CopiesTab key={paperId} paperId={Number(paperId)} />}
    </div>
  )
}
