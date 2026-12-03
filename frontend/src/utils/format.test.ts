import { describe, expect, it } from 'vitest'
import { formatMoney, formatNumber, formatRelativeTime, humanize } from './format'

describe('formatMoney (INR, en-IN)', () => {
  it('uses the rupee sign and lakh grouping', () => {
    expect(formatMoney('1234567.5')).toBe('₹12,34,567.50')
    expect(formatMoney('12098.75')).toBe('₹12,098.75')
  })

  it('accepts the backend decimal strings and numbers alike', () => {
    expect(formatMoney('0.00')).toBe('₹0.00')
    expect(formatMoney(850)).toBe('₹850.00')
  })
})

describe('formatNumber', () => {
  it('groups digits the Indian way', () => {
    expect(formatNumber(100000)).toBe('1,00,000')
    expect(formatNumber(999)).toBe('999')
  })
})

describe('formatRelativeTime', () => {
  const now = new Date('2026-12-03T12:00:00Z')

  it.each([
    ['2026-12-03T11:59:30Z', 'now'],
    ['2026-12-03T11:55:00Z', '5 minutes ago'],
    ['2026-12-03T09:00:00Z', '3 hours ago'],
    ['2026-12-02T12:00:00Z', 'yesterday'],
    ['2026-11-26T12:00:00Z', 'last week'],
    ['2026-12-03T14:00:00Z', 'in 2 hours'],
  ])('%s -> %s', (iso, expected) => {
    expect(formatRelativeTime(iso, now)).toBe(expected)
  })
})

describe('humanize', () => {
  it.each([
    ['LOW_STOCK', 'Low stock'],
    ['OUT_OF_STOCK', 'Out of stock'],
    ['PENDING_REVIEW', 'Pending review'],
    ['APPROVED', 'Approved'],
  ])('%s -> %s', (value, expected) => {
    expect(humanize(value)).toBe(expected)
  })
})
