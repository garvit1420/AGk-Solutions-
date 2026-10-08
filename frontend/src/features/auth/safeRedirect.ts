/**
 * Returns `target` only if it is a path inside this app; otherwise `fallback`.
 *
 * The post-login destination comes from navigation state, which an attacker
 * can influence. Accepting "//evil.example" or "https://..." there would turn
 * the login page into an open redirect.
 */
export function safeRedirect(target: unknown, fallback = '/'): string {
  if (typeof target !== 'string') return fallback
  if (!target.startsWith('/') || target.startsWith('//') || target.startsWith('/\\')) {
    return fallback
  }
  if (target.startsWith('/login')) return fallback
  return target
}
