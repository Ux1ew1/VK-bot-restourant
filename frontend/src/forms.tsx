import { useEffect, useRef, useState, type ReactNode } from 'react'
import { X, Trash2, Ban, Megaphone, AlertTriangle, MessageCircle } from 'lucide-react'
import { api, conflict, type Booking, type Schedule } from './data'

export function Modal({
  title,
  close,
  children,
}: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    ref.current?.showModal()
  }, [])
  return (
    <dialog ref={ref} aria-label={title} onCancel={close}>
      <div className="row spread">
        <h2>{title}</h2>
        <button className="icon" aria-label="Закрыть" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  )
}

type FormProps = { close: () => void; saved: (message: string, day?: string) => void }
export function EventForm({
  initial,
  bookings,
  close,
  saved,
}: FormProps & { initial: Schedule; bookings: Booking[] }) {
  const [item, set] = useState(initial)
  const [busy, working] = useState(false)
  const [error, warn] = useState('')
  const affected = bookings.filter((b) => conflict(item, b))
  const change = (fields: Partial<Schedule>) => set({ ...item, ...fields })
  async function submit(remove = false) {
    if (remove && !window.confirm('Удалить событие из расписания?')) return
    const { id, ...body } = item
    if (
      !remove &&
      (!body.message.trim() ||
        body.start > body.end ||
        (body.since && body.until && body.since >= body.until))
    ) {
      warn('Проверьте текст, даты и время события.')
      return
    }
    working(true)
    try {
      await api(
        '/events' + (id ? '/' + id : ''),
        remove ? 'DELETE' : id ? 'PUT' : 'POST',
        remove ? undefined : body,
      )
      saved(remove ? 'Событие удалено' : 'Расписание обновлено', remove ? undefined : body.start)
    } catch {
      warn('Не удалось изменить расписание. Проверьте данные и соединение.')
    } finally {
      working(false)
    }
  }
  return (
    <Modal title={item.id ? 'Изменить событие' : 'Новое событие'} close={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="switch">
          <button
            type="button"
            className={item.closed ? 'on' : ''}
            onClick={() => change({ closed: true })}
          >
            <Ban />
            Закрытие
          </button>
          <button
            type="button"
            className={!item.closed ? 'on' : ''}
            onClick={() => change({ closed: false })}
          >
            <Megaphone />
            Объявление
          </button>
        </div>
        <div className="pair">
          <label>
            Начало
            <input
              required
              type="date"
              value={item.start}
              onChange={(e) =>
                change({
                  start: e.target.value,
                  end: item.start === item.end || item.end < e.target.value ? e.target.value : item.end,
                })
              }
            />
          </label>
          <label>
            Окончание
            <input
              required
              type="date"
              min={item.start}
              value={item.end}
              onChange={(e) => change({ end: e.target.value })}
            />
          </label>
        </div>
        <label className="row">
          <input
            type="checkbox"
            checked={item.since === null}
            onChange={(e) =>
              change(e.target.checked ? { since: null, until: null } : { since: '', until: null })
            }
          />
          Весь день
        </label>
        {item.since !== null && (
          <div className="pair">
            <label>
              С (МСК)
              <input
                type="time"
                required
                value={item.since}
                onChange={(e) => change({ since: e.target.value })}
              />
            </label>
            <label>
              До (МСК)
              <input
                type="time"
                value={item.until ?? ''}
                onChange={(e) => change({ until: e.target.value || null })}
              />
              {!item.until && <small>До конца дня</small>}
            </label>
          </div>
        )}
        <label>
          Число гостей (видно только сотрудникам)
          <input type="number" min="1" value={item.guests ?? ''}
            onChange={(e) => change({ guests: e.target.value ? Number(e.target.value) : null })}/>
        </label>
        <label>
          Сообщение для гостей
          <textarea
            maxLength={400}
            rows={3}
            required
            value={item.message}
            placeholder={item.closed ? 'Укажите причину закрытия' : 'Что сообщить гостям?'}
            onChange={(e) => change({ message: e.target.value })}
          />
        </label>
        {item.closed && (
          <div className="chips">
            {['Спецобслуживание', 'Выходной', 'Частное мероприятие'].map((x) => (
              <button type="button" key={x} onClick={() => change({ message: x })}>
                {x}
              </button>
            ))}
          </div>
        )}
        <p>
          {item.closed
            ? 'Бот закроет приём заявок на выбранный период. Уже принятые заявки сохранятся.'
            : 'Бот сообщит гостям эту информацию и продолжит принимать заявки.'}
        </p>
        {!!affected.length && (
          <div className="warning">
            <AlertTriangle />В этот период есть заявки {affected.map((b) => '№' + b.id).join(', ')}
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        <footer>
          {item.id && (
            <button type="button" className="danger" disabled={busy} onClick={() => submit(true)}>
              <Trash2 />
              Удалить
            </button>
          )}
          <button type="button" className="outline" onClick={close}>
            Отмена
          </button>
          <button className="primary" disabled={busy}>
            Сохранить
          </button>
        </footer>
      </form>
    </Modal>
  )
}

export function AccessForm({ admins, close, saved }: FormProps & { admins: number[] }) {
  const [value, set] = useState(admins.join(', '))
  const [error, warn] = useState('')
  async function save() {
    const ids = value.trim()
      ? value
          .trim()
          .split(/[,\s]+/)
          .map(Number)
      : []
    if (ids.some((id) => !Number.isSafeInteger(id) || id <= 0))
      return warn('Укажите числовые ID через запятую.')
    try {
      await api('/admins', 'PUT', { ids })
      saved('Доступ обновлён')
    } catch {
      warn('Не удалось обновить доступ.')
    }
  }
  return (
    <Modal title="Управление через VK" close={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          save()
        }}
      >
        <label>
          ID администраторов VK
          <input
            value={value}
            onChange={(e) => set(e.target.value)}
            placeholder="Числовые ID через запятую"
          />
        </label>
        <p>
          Только эти аккаунты могут менять расписание в личных сообщениях сообщества. Пустой список
          отключает команды управления.
        </p>
        <div className="examples">
          <b className="row">
            <MessageCircle />
            Примеры сообщений
          </b>
          <p>Завтра ресторан закрыт на спецобслуживание</p>
          <p>Объявление 12.12 с 15:00 до 17:00 — текст для гостей</p>
          <p>Расписание</p>
          <p>Удалить событие №1</p>
        </div>
        <p>Проверьте ответ бота и напишите «Сохранить». Удаление по номеру выполняется сразу.</p>
        {error && <p role="alert">{error}</p>}
        <footer>
          <button type="button" className="outline" onClick={close}>
            Отмена
          </button>
          <button className="primary">Сохранить</button>
        </footer>
      </form>
    </Modal>
  )
}
