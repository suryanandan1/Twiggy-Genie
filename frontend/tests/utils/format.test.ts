import { describe, expect, it } from 'vitest'

import { formatInr, formatIstTime } from '../../src/utils/format'

describe('formatInr', () => {
  it('formats rupees with Indian digit grouping', () => {
    expect(formatInr(2000)).toBe('₹2,000')
    expect(formatInr(150000)).toBe('₹1,50,000')
    expect(formatInr(149.5)).toBe('₹149.50')
  })
})

describe('formatIstTime', () => {
  it('converts UTC to Indian Standard Time (UTC+05:30)', () => {
    expect(formatIstTime('2026-12-22T12:00:00Z')).toBe('17:30 IST')
    expect(formatIstTime(new Date('2026-12-22T20:15:00Z'))).toBe('01:45 IST')
  })
})
