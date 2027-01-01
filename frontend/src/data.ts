export type Schedule = {
  id?: number
  start: string
  end: string
  since: string | null
  until: string | null
  guests?: number | null
  message: string
  closed: boolean
}

export type Booking = {
  id: number
  status: string
  answers: { name: string; phone: string; day: string; time: string; guests: number; preorder: boolean }
  channel: string
  user: string
  due: number | null
}

export type Dashboard = { today: string; admins: number[]; events: Schedule[]; bookings: Booking[] }

export const labels: Record<string, string> = {
  accepted: 'Принята',
  pending: 'На сверке',
  review: 'Отправка',
  cancelled: 'Отменена',
  blocked: 'Закрыто',
  expired: 'Истекла',
  superseded: 'Изменена',
  legacy: 'Архив',
}
export const active = (b: Booking) => ['pending', 'review', 'accepted'].includes(b.status)
export const occurs = (e: Schedule, day: string) => e.start <= day && e.end >= day
export const conflict = (e: Schedule, b: Booking) =>
  e.closed &&
  active(b) &&
  occurs(e, b.answers.day) &&
  (!e.since || (b.answers.time >= e.since && (!e.until || b.answers.time < e.until)))
export const dayOf = (s: string) => new Date(s + 'T12:00:00')
export const iso = (d: Date) =>
  [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
export const format = (
  day: string,
  options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'long' },
) => dayOf(day).toLocaleDateString('ru-RU', options)
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
export function grid(day: string) {
  const d = dayOf(day)
  const first = new Date(d.getFullYear(), d.getMonth(), 1, 12)
  const offset = (first.getDay() + 6) % 7
  const days = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate()
  return Array.from({ length: Math.ceil((days + offset) / 7) * 7 }, (_, i) =>
    iso(new Date(d.getFullYear(), d.getMonth(), 1 - offset + i, 12)),
  )
}

export function dates(e: Schedule) {
  const text = format(e.start, {dateStyle:'medium'}) + (e.start === e.end ? '' : ' — ' + format(e.end, {dateStyle:'medium'}))
  const hours = e.since ? (e.until ? e.since + '–' + e.until : 'с ' + e.since + ' до конца дня') : 'Весь день'
  return text + ' · ' + hours + (e.guests ? ' · Гостей: ' + e.guests : '')
}

export async function api(path = '', method = 'GET', body?: unknown) {
  const password = sessionStorage.getItem('aviator')
  const result = await fetch('/api/admin' + path, {
    method,
    cache: 'no-store',
    signal: AbortSignal.timeout(path === '/preview' ? 30000 : 10000),
    headers: {
      'X-Aviator': 'panel',
      'Content-Type': 'application/json',
      ...(password ? { Authorization: 'Bearer ' + encodeURIComponent(password) } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!result.ok) throw new Error(String(result.status))
  return result.json()
}
