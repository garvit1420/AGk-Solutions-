/** Placeholder artwork used by the sample templates until real images are added. */

import { useId } from 'react'

export function CrestArt() {
  // A unique gradient id per copy: a repeated id would make every crest use the
  // first one's gradient, which may sit in a hidden thumbnail.
  const id = useId()
  return (
    <svg viewBox="0 0 64 64" width="100%" height="100%" aria-hidden preserveAspectRatio="xMidYMid meet">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#fbbf24" />
          <stop offset="1" stopColor="#f59e0b" />
        </linearGradient>
      </defs>
      <path d="M32 3 56 11v19c0 15-10.5 26-24 31C18.5 56 8 45 8 30V11L32 3Z" fill="#ffffff" />
      <path d="M32 7 52 13.8V30c0 12.6-8.6 22-20 26.5C20.6 52 12 42.6 12 30V13.8L32 7Z" fill={`url(#${id})`} />
      <path d="M20 24.5c4-1.6 8-1.6 12 .8v15.5c-4-2.4-8-2.4-12-.8V24.5Zm24 0c-4-1.6-8-1.6-12 .8v15.5c4-2.4 8-2.4 12-.8V24.5Z" fill="#ffffff" />
      <path d="m32 13.5 1.6 3.4 3.7.4-2.8 2.5.8 3.6-3.3-1.9-3.3 1.9.8-3.6-2.8-2.5 3.7-.4 1.6-3.4Z" fill="#ffffff" />
    </svg>
  )
}

export function AvatarArt() {
  return (
    <svg viewBox="0 0 80 100" width="100%" height="100%" aria-hidden preserveAspectRatio="xMidYMid slice">
      <rect width="80" height="100" fill="#e0e7ff" />
      <circle cx="40" cy="38" r="17" fill="#a5b4fc" />
      <path d="M8 100c2-20 15-32 32-32s30 12 32 32H8Z" fill="#a5b4fc" />
    </svg>
  )
}

export function SignatureArt() {
  return (
    <svg viewBox="0 0 120 40" width="100%" height="100%" aria-hidden preserveAspectRatio="xMidYMid meet">
      <path
        d="M6 28c8-14 14-20 18-18s-6 18-2 19 9-15 14-15-3 14 2 14 8-9 12-9-1 8 3 8 6-6 10-6 2 5 6 5 10-8 16-10 12 0 22-2"
        fill="none"
        stroke="#1e3a8a"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function Builtin({ name }: { name?: string }) {
  if (name === 'crest') return <CrestArt />
  if (name === 'signature') return <SignatureArt />
  return <AvatarArt />
}
