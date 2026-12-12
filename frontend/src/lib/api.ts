/**
 * The only module that talks to the server.
 *
 * Security properties, all deliberate:
 * - Authentication is the HttpOnly session cookie, which JavaScript cannot
 *   read. Nothing is ever written to localStorage or sessionStorage.
 * - The CSRF token is read fresh from its cookie on every unsafe request,
 *   because Django rotates it at login.
 * - Paths must be relative to /api, so the CSRF token can never be attached
 *   to a request bound for another origin.
 */

export class ApiError extends Error {
  readonly status: number
  readonly detail: string
  readonly fieldErrors: Record<string, string[]>
  /** Per-row problems from a rejected spreadsheet upload. */
  readonly rowErrors: RowError[]

  constructor(
    status: number,
    detail: string,
    fieldErrors: Record<string, string[]> = {},
    rowErrors: RowError[] = [],
  ) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.fieldErrors = fieldErrors
    this.rowErrors = rowErrors
  }

  static fromResponse(status: number, body: unknown): ApiError {
    if (body && typeof body === 'object') {
      const record = body as Record<string, unknown>
      const rowErrors = Array.isArray(record.errors) ? record.errors.filter(isRowError) : []
      if (typeof record.detail === 'string') {
        return new ApiError(status, record.detail, {}, rowErrors)
      }
      if (rowErrors.length > 0) {
        return new ApiError(status, `${rowErrors.length} row(s) need fixing.`, {}, rowErrors)
      }
      const fieldErrors: Record<string, string[]> = {}
      for (const [key, value] of Object.entries(record)) {
        if (Array.isArray(value)) fieldErrors[key] = value.map(String)
      }
      if (Object.keys(fieldErrors).length > 0) {
        const first = Object.values(fieldErrors)[0]?.[0] ?? 'Please correct the errors below.'
        return new ApiError(status, first, fieldErrors)
      }
    }
    return new ApiError(status, defaultMessage(status))
  }
}

export interface RowError {
  row: number
  column?: string
  /** Set by the marks endpoints, so the row can be highlighted. */
  student_id?: number | null
  message: string
}

function isRowError(value: unknown): value is RowError {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as RowError).row === 'number' &&
    typeof (value as RowError).message === 'string'
  )
}

function defaultMessage(status: number): string {
  if (status === 401 || status === 403) return 'You do not have access to this.'
  if (status === 404) return 'Not found.'
  if (status === 429) return 'Too many attempts. Please wait a minute and try again.'
  if (status >= 500) return 'The server ran into a problem. Please try again.'
  return 'Something went wrong.'
}

export function readCookie(name: string): string | null {
  const prefix = `${name}=`
  const entry = document.cookie.split('; ').find((row) => row.startsWith(prefix))
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : null
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
const UNSAFE_METHODS: ReadonlySet<Method> = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export interface RequestOptions {
  method?: Method
  body?: unknown
  query?: Record<string, string | number | boolean | null | undefined>
  signal?: AbortSignal
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  if (!path.startsWith('/') || path.startsWith('//')) {
    throw new Error(`apiFetch expects a path relative to /api, got "${path}"`)
  }

  const method = options.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  let body: BodyInit | undefined

  if (options.body instanceof FormData) {
    body = options.body // the browser sets the multipart boundary itself
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }

  if (UNSAFE_METHODS.has(method)) {
    const token = readCookie('csrftoken')
    if (token) headers['X-CSRFToken'] = token
  }

  const response = await fetch(`/api${path}${buildQuery(options.query)}`, {
    method,
    headers,
    body,
    credentials: 'same-origin',
    signal: options.signal,
  })

  if (response.status === 204) return undefined as T

  const data: unknown = await response.json().catch(() => null)
  if (!response.ok) throw ApiError.fromResponse(response.status, data)
  return data as T
}

function buildQuery(query: RequestOptions['query']): string {
  if (!query) return ''
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}
