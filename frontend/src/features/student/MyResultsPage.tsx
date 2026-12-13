import { useSearchParams } from 'react-router'

import { PageHeader } from '@/components/common'
import { Button } from '@/components/ui/button'
import { StatisticsTab } from './StatisticsTab'
import { TabulationTab } from './TabulationTab'

const TABS = [
  { key: 'marks', label: 'Marks' },
  { key: 'statistics', label: 'Statistics' },
] as const

export function MyResultsPage() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'statistics' ? 'statistics' : 'marks'

  return (
    <div className="grid gap-6">
      <PageHeader title="My results" />
      <div className="flex gap-2" role="tablist" aria-label="Result views">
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
      {tab === 'marks' ? <TabulationTab /> : <StatisticsTab />}
    </div>
  )
}
