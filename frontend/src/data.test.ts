import { expect, test } from 'vitest'
import { grid, conflict, dates, type Booking } from './data'

test('calendar starts Monday and includes leap day', () => {
  const days = grid('2028-02-02')
  expect(days[0]).toBe('2028-01-31')
  expect(days).toContain('2028-02-29')
  expect(days.length % 7).toBe(0)
})

test('conflicts use active visits and an exclusive end time', () => {
  const e = {
    start: '2027-01-12',
    end: '2027-01-13',
    since: '10:00',
    until: '11:00',
    message: 'test',
    closed: true,
  }
  const b = { status: 'accepted', answers: { day: e.end, time: '10:00' } } as Booking
  expect(conflict(e, b)).toBe(true)
  expect(conflict(e, { ...b, status: 'cancelled' })).toBe(false)
  expect(conflict({ ...e, closed: false }, b)).toBe(false)
  expect(conflict({ ...e, since: '09:00', until: '10:00' }, b)).toBe(false)
  const hall = { ...e, until: null, guests: 25 }
  expect(conflict(hall, b)).toBe(true)
  expect(conflict({ ...hall, since: '10:01' }, b)).toBe(false)
  expect(dates(hall)).toContain('с 10:00 до конца дня · Гостей: 25')
})
