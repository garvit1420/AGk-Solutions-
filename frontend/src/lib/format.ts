import { ApiError } from './api'

export function errorText(error: unknown, fallback = 'Something went wrong.'): string {
  return error instanceof ApiError ? error.detail : fallback
}

export function formatRupees(value: string | number): string {
  const amount = typeof value === 'string' ? Number(value) : value
  return `₹${amount.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}

export function formatDateTime(value: string | null): string {
  if (!value) return '—'
  return new Date(value).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
}

export function formatDate(value: string | null): string {
  if (!value) return '—'
  return new Date(value).toLocaleDateString('en-IN', { dateStyle: 'medium' })
}
