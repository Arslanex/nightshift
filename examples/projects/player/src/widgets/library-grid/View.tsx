import { Link } from 'react-router-dom'
import { errorText } from '@/shared/api'
import { useEvent } from '@/shared/events'
import { useLoad } from '@/shared/hooks/useLoad'
import { browse } from './api'
import { labels } from './labels'

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

export default function LibraryGrid() {
  const res = useLoad(browse, [])
  useEvent('library.changed', res.reload)
  return (
    <section data-widget="library-grid" className="card">
      <h2>{labels.title}</h2>
      {res.state === 'loading' && <p aria-busy="true">Yükleniyor…</p>}
      {res.state === 'error' && (
        <div role="alert">
          {errorText(res.error, labels)} <button onClick={res.reload}>{labels.retry}</button>
        </div>
      )}
      {res.state === 'ok' && res.data.items.length === 0 && <p>{labels.empty}</p>}
      {res.state === 'ok' && res.data.items.length > 0 && (
        <ul className="grid">
          {res.data.items.map((m) => (
            <li key={m.id}>
              <Link to={`/watch/${m.id}`}>{m.title}</Link> <small>{clock(m.seconds)}</small>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
