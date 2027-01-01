import { useState, type FormEvent } from 'react'
import { Bot, Send, Check, X } from 'lucide-react'
import { api, conflict, dates, format, type Booking, type Schedule } from './data'

type Props = {
  day: string
  bookings: Booking[]
  saved: (message: string, day: string) => void
}

export function Assistant({ day, bookings, saved }: Props) {
  const [text, setText] = useState('')
  const [preview, setPreview] = useState<Schedule | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const affected = preview ? bookings.filter((b) => conflict(preview, b)) : []

  function change(value: string) {
    setText(value)
    setError('')
    setPreview(null)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy || !text.trim()) return
    setBusy(true)
    setError('')
    try {
      if (preview) {
        await api('/events', 'POST', preview)
        saved('Событие добавлено в расписание', preview.start)
        change('')
      } else {
        setPreview(await api('/preview', 'POST', { text: text.trim(), selected: day }))
      }
    } catch (reason) {
      setError(
        (reason as Error).message === '422'
          ? 'Уточните дату и событие. Например, «Завтра выходной» или «Объявление 12.12 — вход со двора».'
          : 'Не удалось обработать сообщение. Попробуйте ещё раз или используйте «Добавить событие».',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card assistant" onSubmit={submit}>
      <label htmlFor="bot-command" className="row">
        <Bot />
        Написать боту
      </label>
      <div className="row command">
        <input
          id="bot-command"
          maxLength={1000}
          value={text}
          disabled={busy}
          placeholder="Например, завтра с 15:00 до 19:00 ресторан закрыт на спецобслуживание"
          onChange={(event) => change(event.target.value)}
        />
        {!preview && (
          <button className="primary" disabled={busy || !text.trim()}>
            <Send />
            {busy ? 'Разбираю…' : 'Отправить'}
          </button>
        )}
      </div>
      <div className="bot-answer" aria-live="polite">
        {preview ? (
          <>
            <div className="grow">
              <b>
                {preview.closed ? 'Закрытие' : 'Объявление'} · {dates(preview)}
              </b>
              <p>{preview.message}</p>
              {!!affected.length && (
                <p className="danger">
                  На это время есть заявки {affected.map((b) => '№' + b.id).join(', ')}
                </p>
              )}
            </div>
            <button
              type="button"
              className="icon"
              disabled={busy}
              aria-label="Отменить"
              onClick={() => change('')}
            >
              <X />
            </button>
            <button className="primary" disabled={busy}>
              <Check />
              {busy ? 'Сохраняю…' : 'Сохранить'}
            </button>
          </>
        ) : (
          <p>Если дата не указана, использую {format(day, { dateStyle: 'long' })}</p>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
    </form>
  )
}
