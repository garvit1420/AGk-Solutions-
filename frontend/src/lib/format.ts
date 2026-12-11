import { ApiError } from './api'

export function errorText(error: unknown, fallback = 'Something went wrong.'): string {
  return error instanceof ApiError ? error.detail : fallback
}

export function formatRupees(value: string | number): string {
  const amount = typeof value === 'string' ? Number(value) : value
  return `₹${amount.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}

/** Rupees with paise only when there are some, e.g. ₹1,500 or ₹1,500.50. */
export function formatMoney(value: string | number): string {
  const amount = typeof value === 'string' ? Number(value) : value
  return `₹${amount.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`
}

export function formatDateTime(value: string | null): string {
  if (!value) return '—'
  return new Date(value).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
}

export function formatDate(value: string | null): string {
  if (!value) return '—'
  return new Date(value).toLocaleDateString('en-IN', { dateStyle: 'medium' })
}
