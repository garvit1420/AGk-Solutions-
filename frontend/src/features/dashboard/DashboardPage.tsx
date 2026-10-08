import type { LucideIcon } from 'lucide-react'
import { Layers, School, Users } from 'lucide-react'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useClassLevels, useSections, useStudents } from '@/features/school/queries'

export function DashboardPage() {
  const user = useCurrentUser()
  const classLevels = useClassLevels()
  const sections = useSections()
  const students = useStudents({ search: '', page: 1 })

  const isEmpty =
    classLevels.data?.count === 0 && sections.data?.count === 0 && students.data?.count === 0

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">
          Welcome{user.full_name ? `, ${user.full_name}` : ''}
        </h1>
        <p className="text-sm text-muted-foreground">
          {user.school?.name} · {user.role_label}
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="Classes"
          icon={School}
          value={classLevels.data?.count}
          loading={classLevels.isPending}
        />
        <StatCard
          label="Sections"
          icon={Layers}
          value={sections.data?.count}
          loading={sections.isPending}
        />
        <StatCard
          label="Students"
          icon={Users}
          value={students.data?.count}
          loading={students.isPending}
        />
      </div>

      {isEmpty && (
        <Card>
          <CardHeader>
            <CardTitle>No data yet</CardTitle>
            <CardDescription>
              This school has no classes or students. Load the demo data set, or add classes
              through the admin, to get started.
            </CardDescription>
          </CardHeader>
        </Card>
      )}
    </div>
  )
}

interface StatCardProps {
  label: string
  icon: LucideIcon
  value: number | undefined
  loading: boolean
}

function StatCard({ label, icon: Icon, value, loading }: StatCardProps) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardDescription>{label}</CardDescription>
        <Icon className="size-4 text-muted-foreground" aria-hidden />
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-8 w-16" />
        ) : (
          <div className="text-3xl font-semibold tabular-nums">
            {value?.toLocaleString('en-IN') ?? '—'}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
