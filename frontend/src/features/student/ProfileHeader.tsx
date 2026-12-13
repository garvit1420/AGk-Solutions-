import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import type { Profile } from '@/types/portal'
import { useMyProfile } from './useMyProfile'

/** The photo, or initials when the college has not added one. */
export function Avatar({ profile }: { profile: Pick<Profile, 'name' | 'photo_url'> }) {
  const initials = profile.name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join('')
  return profile.photo_url ? (
    <img src={profile.photo_url} alt="" className="size-14 shrink-0 rounded-full border object-cover" />
  ) : (
    <div
      className="flex size-14 shrink-0 items-center justify-center rounded-full bg-accent text-lg font-semibold"
      aria-hidden
    >
      {initials}
    </div>
  )
}

/** Who is signed in, at the top of every student page. */
export function ProfileHeader() {
  const profile = useMyProfile()
  const { term_label } = useCurrentUser()
  const p = profile.data
  if (profile.isPending) return <Skeleton className="mb-6 h-20 rounded-xl" />
  if (!p) return null
  const details = [
    p.roll_number !== null && `Roll ${p.roll_number}`,
    p.enrollment_no && `Enrollment ${p.enrollment_no}`,
    p.department,
    p.semester && `${term_label} ${p.semester}`,
  ].filter(Boolean)

  return (
    <section aria-label="Your profile" className="mb-6 flex items-center gap-3 rounded-xl border bg-card p-3">
      <Avatar profile={p} />
      <div className="min-w-0">
        <div className="truncate font-semibold">{p.name}</div>
        <div className="text-sm text-muted-foreground">{details.join(' · ')}</div>
      </div>
    </section>
  )
}
