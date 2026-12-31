import React, {useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {status} from './status'
import './style.css'

function Panel() {
  const [db, setDb] = useState('Проверяем…')
  async function check() {
    setDb('Проверяем…')
    try {
      const result = await fetch('/api/health', {signal: AbortSignal.timeout(6000)})
      setDb(status(result.ok ? await result.json() : {}))
    } catch { setDb(status({})) }
  }
  useEffect(() => { void check() }, [])
  return <main className="min-h-screen bg-stone-100 px-5 py-16 text-teal-950">
    <section className="mx-auto max-w-xl">
      <p className="tracking-widest text-xs font-bold">VK AI RESTAURANT ASSISTANT · 0.1.0</p>
      <h1 className="my-7 text-4xl font-semibold">Состояние системы</h1>
      <dl className="rounded-2xl bg-white p-6 shadow-sm divide-y divide-stone-100">
        {Object.entries({'База данных':db,'ИИ':'Заглушка','Бронирование':'Отключено'}).map(
          ([name,value]) => <div key={name} className="flex flex-wrap justify-between gap-2 py-4">
            <dt>{name}</dt><dd aria-live="polite" className="font-semibold">{value}</dd>
          </div>)}
      </dl>
      <button onClick={check} className="mt-6 rounded-xl bg-teal-900 px-6 py-3 text-white hover:bg-teal-800">Проверить связь</button>
    </section>
  </main>
}

createRoot(document.getElementById('root')!).render(<Panel />)
