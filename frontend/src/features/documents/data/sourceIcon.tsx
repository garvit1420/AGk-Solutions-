import { Building2, FileSpreadsheet, Images } from 'lucide-react'

import { cn } from '@/lib/utils'

import type { DataSource } from '../types'

export function sourceIcon(source: Pick<DataSource, 'kind'>, className = 'size-4') {
  if (source.kind === 'photos') return <Images className={cn(className, 'text-pink-600')} />
  if (source.kind === 'school') return <Building2 className={cn(className, 'text-emerald-600')} />
  return <FileSpreadsheet className={cn(className, 'text-indigo-600')} />
}
