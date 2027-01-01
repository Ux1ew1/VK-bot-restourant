import { useEffect, useState, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Plane,
  CalendarDays,
  BookOpen,
  CalendarClock,
  Settings2,
  Plus,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  UsersRound,
  NotebookText,
  Search,
  ArrowRight,
  CalendarCheck2,
  Megaphone,
  Clock3,
  Ban,
  Pencil,
  RefreshCw,
  AlertTriangle,
  Cloud,
  LogOut,
} from 'lucide-react'
import '@fontsource-variable/manrope'
import '@fontsource/lora/cyrillic-500.css'
import '@fontsource/lora/latin-500.css'
import './style.css'
import { AccessForm, EventForm } from './forms'
import { Assistant } from './Assistant'
import {
  active,
  api,
  cap,
  conflict,
  dates,
  dayOf,
  format,
  grid,
  iso,
  labels,
  occurs,
  type Dashboard,
  type Booking,
  type Schedule,
} from './data'
import { status } from './status'

const tabs = ['Календарь', 'Заявки', 'Расписание']
const icons = [CalendarDays, BookOpen, CalendarClock]
const empty: Dashboard = { today: iso(new Date()), events: [], bookings: [], admins: [] }
const count = (rows: Booking[]) => rows.reduce((n, b) => n + (b.answers.guests || 0), 0)

function Brand() {
  return (
    <div className="brand">
      <div className="wings">
        <Plane />
      </div>
      Авиатор
    </div>
  )
}

function List({ rows, events }: { rows: Booking[]; events: Schedule[] }) {
  return (
    <div className="bookings">
      {rows.map((b) => {
        const a = b.answers
        const overlaps = events.filter((e) => conflict(e, b))
        return (
          <details key={b.id}>
            <summary>
              <div className="slot">
                {a.time || '—'}
                <small>
                  {a.day
                    ? format(a.day, { day: '2-digit', month: '2-digit', year: '2-digit' })
                    : 'Без даты'}
                </small>
              </div>
              <div className="grow">
                <b>{a.name || 'Без имени'}</b>
                <small>
                  №{b.id} · Гостей {a.guests ?? '—'}
                </small>
              </div>
              <span className={'tag ' + b.status}>{labels[b.status] || b.status}</span>
              <ChevronDown />
            </summary>
            {!!overlaps.length && (
              <div className="warning">
                <AlertTriangle />
                {overlaps.map((e) => e.message).join(', ')}
              </div>
            )}
            <dl>
              {Object.entries({
                Заявка: '№' + b.id,
                Статус: labels[b.status],
                Имя: a.name,
                Телефон: a.phone,
                Визит: a.day ? format(a.day, { dateStyle: 'long' }) + ' · ' + a.time : '—',
                Гостей: a.guests,
                Предзаказ: a.preorder == null ? '—' : a.preorder ? 'Да' : 'Нет',
                Канал: b.channel.toUpperCase(),
                'ID гостя': b.user,
                Автоприём: b.due
                  ? new Date(b.due * 1000).toLocaleTimeString('ru-RU', { timeZone: 'Europe/Moscow' }) +
                    ' МСК'
                  : undefined,
                ...Object.fromEntries(
                  Object.entries(a).filter(
                    ([key]) => !['name', 'phone', 'day', 'time', 'guests', 'preorder'].includes(key),
                  ),
                ),
              }).map(
                ([k, v]) =>
                  v !== undefined && (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{k === 'Телефон' ? <a href={'tel:' + v}>{v}</a> : String(v)}</dd>
                    </div>
                  ),
              )}
            </dl>
          </details>
        )
      })}
    </div>
  )
}

function Events({ items, edit }: { items: Schedule[]; edit: (s: Schedule) => void }) {
  return (
    <div>
      {items.map((e) => (
        <button key={e.id} className="event" onClick={() => edit(e)}>
          <span className={e.closed ? 'rose' : 'blue'}>{e.closed ? <Ban /> : <Megaphone />}</span>
          <div className="grow">
            <b>{e.message}</b>
            <small>
              №{e.id} · {e.closed ? 'Закрытие' : 'Объявление'} · {dates(e)}
            </small>
          </div>
          <Pencil />
        </button>
      ))}
    </div>
  )
}

function App() {
  const [data, setData] = useState(empty)
  const [selected, select] = useState('')
  const [tab, go] = useState(0)
  const [editing, edit] = useState<Schedule | null>(null)
  const [access, settings] = useState(false)
  const [error, warn] = useState('')
  const [toast, notify] = useState('')
  const [query, search] = useState('')
  const [filter, choose] = useState('')
  const [date, limit] = useState('')
  const [refreshing, refresh] = useState(false)
  const [database, setDb] = useState('Проверяем…')
  const seq = useRef(0)
  async function load() {
    const current = ++seq.current
    refresh(true)
    try {
      const response: Dashboard = await api()
      if (current !== seq.current) return
      setData(response)
      select((s) => s || response.today)
      warn('')
      const health = await fetch('/api/health', { signal: AbortSignal.timeout(6000) })
      setDb(status(health.ok ? await health.json() : {}))
    } catch (e) {
      if (current === seq.current) warn((e as Error).message)
    } finally {
      if (current === seq.current) refresh(false)
    }
  }
  useEffect(() => {
    load()
    const id = setInterval(() => {
      if (!document.hidden) load()
    }, 15000)
    return () => clearInterval(id)
  }, [])
  useEffect(() => {
    if (toast) {
      const id = setTimeout(() => notify(''), 3500)
      return () => clearTimeout(id)
    }
  }, [toast])
  const day = selected || data.today
  const month = day.slice(0, 7)
  const all = [...data.bookings].sort((a, b) =>
    ((a.answers.day || '') + a.answers.time).localeCompare((b.answers.day || '') + b.answers.time),
  )
  const onDay = all.filter((b) => b.answers.day === day)
  const current = onDay.filter(active)
  const events = data.events.filter((e) => occurs(e, day))
  const issues = all.filter((b) => data.events.some((e) => conflict(e, b)))
  const newEvent = () =>
    edit({ start: day, end: day, since: null, until: null, message: '', closed: true })
  function move(offset: number) {
    const d = dayOf(day)
    select(iso(new Date(d.getFullYear(), d.getMonth() + offset, 1)))
  }
  function saved(text: string, start?: string) {
    edit(null)
    settings(false)
    notify(text)
    if (start) select(start)
    load()
  }
  const filtered = all.filter(
    (b) =>
      (!date || b.answers.day === date) &&
      (!filter || (filter === 'conflicts' ? issues.includes(b) : b.status === filter)) &&
      [b.answers.name, b.answers.phone, b.user, '№' + b.id]
        .join(' ')
        .toLowerCase()
        .includes(query.toLowerCase().trim()),
  )
  if (error === '401' || error === '403')
    return (
      <main className="login card">
        <Brand />
        {error === '401' ? (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              sessionStorage.setItem('aviator', String(new FormData(e.currentTarget).get('password')))
              load()
            }}
          >
            <label>
              Пароль администратора
              <input type="password" name="password" autoComplete="current-password" required />
            </label>
            {sessionStorage.getItem('aviator') && <p role="alert">Проверьте пароль</p>}
            <button className="primary">Войти</button>
          </form>
        ) : (
          <p>
            Доступ закрыт. Настройте ADMIN_PASSWORD или откройте локальную панель на компьютере
            ресторана.
          </p>
        )}
      </main>
    )
  return (
    <>
      <header>
        <div className="wrap">
          <Brand />
          <nav>
            {tabs.map((name, i) => {
              const Icon = icons[i]
              return (
                <button
                  key={name}
                  aria-current={tab === i ? 'page' : undefined}
                  onClick={() => {
                    go(i)
                    choose('')
                    limit('')
                    search('')
                  }}
                >
                  <Icon />
                  {name}
                </button>
              )
            })}
          </nav>
          <div className="tools">
            <span
              title={'База данных · ' + database}
              className={'sync ' + (error || database === 'Нет связи' ? 'offline' : '')}
            >
              <i />
              {error ? 'Нет связи' : database === 'Подключена' ? 'Подключено' : database}
            </span>
            <button className="icon" title="Обновить" aria-label="Обновить" onClick={load}>
              <RefreshCw className={refreshing ? 'spin' : ''} />
            </button>
            <button
              className="icon"
              aria-label="Доступ через VK"
              title="Доступ через VK"
              onClick={() => settings(true)}
            >
              <Settings2 />
            </button>
            {sessionStorage.getItem('aviator') && (
              <button
                className="icon"
                aria-label="Выйти"
                onClick={() => {
                  sessionStorage.removeItem('aviator')
                  location.reload()
                }}
              >
                <LogOut />
              </button>
            )}
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="title row spread">
          <h1>{['Календарь бронирований', 'Все заявки', 'Расписание ресторана'][tab]}</h1>
          <button className="primary" onClick={newEvent}>
            <Plus />
            Добавить событие
          </button>
        </div>
        {selected && <Assistant day={day} bookings={all} saved={saved} />}
        {error && (
          <div role="alert">
            Не удалось обновить данные. Проверьте соединение и настройки VK_GROUP_ID.
          </div>
        )}
        {!!issues.length && (
          <button
            className="warning"
            onClick={() => {
              go(1)
              limit('')
              search('')
              choose('conflicts')
            }}
          >
            <AlertTriangle />
            На время закрытия есть заявки ({issues.length}). Проверить
            <ArrowRight />
          </button>
        )}
        {tab === 0 && (
          <div className="layout">
            <section className="card calendar">
              <div className="toolbar row spread">
                <div className="row">
                  <button className="icon" aria-label="Предыдущий месяц" onClick={() => move(-1)}>
                    <ChevronLeft />
                  </button>
                  <h2>
                    {cap(format(day, { month: 'long' }))} {day.slice(0, 4)}
                  </h2>
                  <button className="icon" aria-label="Следующий месяц" onClick={() => move(1)}>
                    <ChevronRight />
                  </button>
                </div>
                <button className="outline" onClick={() => select(data.today)}>
                  Сегодня
                </button>
              </div>
              <div className="grid">
                {['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'].map((d) => (
                  <span key={d}>{d}</span>
                ))}
                {grid(day).map((d) => {
                  const bookings = all.filter((b) => b.answers.day === d && active(b))
                  const entries = data.events.filter((e) => occurs(e, d))
                  const closed = entries.some((e) => e.closed)
                  return (
                    <button
                      key={d}
                      aria-label={format(d, { dateStyle: 'long' })}
                      aria-pressed={day === d}
                      onClick={() => select(d)}
                      className={[
                        'cell',
                        !d.startsWith(month) ? 'muted' : '',
                        d === data.today ? 'today' : '',
                        closed ? 'closed' : '',
                      ].join(' ')}
                    >
                      <div className="row spread">
                        <strong>{Number(d.slice(-2))}</strong>
                        {entries.length > 0 && <i className={closed ? 'redDot' : 'goldDot'} />}
                      </div>
                      {!!bookings.length && (
                        <span className="amount">
                          <NotebookText />
                          {bookings.length}
                          <UsersRound />
                          {count(bookings)}
                        </span>
                      )}
                      {entries.length > 0 && <small>{closed ? 'Закрыто' : entries[0].message}</small>}
                    </button>
                  )
                })}
              </div>
              <div className="legend row">
                <span>
                  <i />
                  Заявки
                </span>
                <span>
                  <i className="redDot" />
                  Закрытие
                </span>
                <span>
                  <i className="goldDot" />
                  Объявление
                </span>
              </div>
            </section>
            <aside>
              <section className="card side">
                <div className="day row spread">
                  <div>
                    <h2>{format(day)}</h2>
                    <p>
                      {cap(format(day, { weekday: 'long' }))}
                      {day === data.today ? ' · Сегодня' : ''}
                    </p>
                  </div>
                  <button
                    className="icon"
                    title="Событие на выбранный день"
                    aria-label="Событие на выбранный день"
                    onClick={newEvent}
                  >
                    <Plus />
                  </button>
                </div>
                <div className="metrics">
                  {(
                    [
                      [NotebookText, 'Заявки', current.length],
                      [UsersRound, 'Гости', count(current)],
                      [Clock3, 'На сверке', current.filter((b) => b.status === 'pending').length],
                    ] as const
                  ).map(([Icon, label, value]) => (
                    <div key={label}>
                      <span className="row">
                        <Icon />
                        {label}
                      </span>
                      <b>{value}</b>
                    </div>
                  ))}
                </div>
                <Events items={events} edit={edit} />
                {onDay.length ? (
                  <List rows={onDay} events={data.events} />
                ) : (
                  <div className="quiet">
                    <div className="sky" aria-hidden="true">
                      <Cloud />
                      <Cloud />
                      <Plane />
                    </div>
                    <b>Заявок пока нет</b>
                    <p>
                      Здесь появятся заявки гостей
                      <br />
                      на выбранную дату
                    </p>
                  </div>
                )}
                <button
                  className="link"
                  onClick={() => {
                    go(1)
                    limit('')
                    search('')
                    choose('')
                  }}
                >
                  Все заявки
                  <ArrowRight />
                </button>
              </section>
              <section className="card future">
                <div className="row spread">
                  <h3>Ближайшие события</h3>
                  <button className="icon" aria-label="Перейти к расписанию" onClick={() => go(2)}>
                    <ArrowRight />
                  </button>
                </div>
                <Events items={data.events.filter((e) => e.end >= data.today).slice(0, 3)} edit={edit} />
                {!data.events.some((e) => e.end >= data.today) && (
                  <p className="row">
                    <CalendarCheck2 />
                    Событий не запланировано
                  </p>
                )}
              </section>
            </aside>
          </div>
        )}
        {tab === 1 && (
          <section className="card register">
            <div className="filters">
              <label className="search">
                <Search />
                <input
                  placeholder="Имя, телефон, ID или № заявки"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
              <input
                aria-label="Дата визита"
                type="date"
                value={date}
                onChange={(e) => limit(e.target.value)}
              />
              <select aria-label="Статус" value={filter} onChange={(e) => choose(e.target.value)}>
                <option value="">Все статусы</option>
                {Object.entries(labels).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
                <option value="conflicts">На время закрытия</option>
              </select>
              <button
                className="outline"
                onClick={() => {
                  search('')
                  limit('')
                  choose('')
                }}
              >
                Сбросить
              </button>
            </div>
            <p>Заявок · {filtered.length}</p>
            <List rows={filtered} events={data.events} />
            {!filtered.length && (
              <div className="quiet">
                <NotebookText />
                Заявок не найдено
              </div>
            )}
          </section>
        )}
        {tab === 2 && (
          <section className="card register">
            <div className="row spread">
              <h2>События</h2>
              <button className="outline" onClick={() => settings(true)}>
                <Settings2 />
                Доступ через VK
              </button>
            </div>
            <Events items={data.events} edit={edit} />
            {!data.events.length && (
              <div className="quiet">
                <CalendarClock />
                <b>Расписание пока пусто</b>
                <p>Добавьте закрытие или объявление для гостей.</p>
              </div>
            )}
          </section>
        )}
        <div className="bottom row spread">
          <span className="row">
            <Clock3 />
            Московское время
          </span>
          <button onClick={() => settings(true)}>
            Управление через VK <ArrowRight />
          </button>
        </div>
      </main>
      {editing && <EventForm initial={editing} bookings={all} close={() => edit(null)} saved={saved} />}
      {access && <AccessForm admins={data.admins} close={() => settings(false)} saved={saved} />}
      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
