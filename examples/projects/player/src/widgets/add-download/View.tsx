import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { errorText } from '@/shared/api'
import { emit } from '@/shared/events'
import { cancel, request, status, type Download } from './api'
import { labels } from './labels'

const FINAL = new Set(['done', 'failed', 'cancelled'])

export default function AddDownload({ pollMs = 2000 }: { pollMs?: number }) {
  const [url, setUrl] = useState('')
  const [quality, setQuality] = useState('720p')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [item, setItem] = useState<Download | null>(null)

  useEffect(() => {
    if (!item || FINAL.has(item.status)) return
    const t = setTimeout(() => {
      status(item.id).then(setItem, (e) => {
        setProblem(errorText(e, labels))
        setItem(null)
      })
    }, pollMs)
    return () => clearTimeout(t)
  }, [item, pollMs])

  useEffect(() => {
    if (item?.status === 'done') emit('library.changed', { mediaId: item.media_id })
  }, [item?.id, item?.status, item?.media_id])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setProblem(null)
    try {
      setItem(await request(url.trim(), quality))
      setUrl('')
    } catch (err) {
      setProblem(errorText(err, labels))
    } finally {
      setBusy(false)
    }
  }

  async function stop() {
    if (!item) return
    try {
      setItem(await cancel(item.id))
    } catch (err) {
      setProblem(errorText(err, labels))
    }
  }

  return (
    <section data-widget="add-download" className="card">
      <h2>{labels.title}</h2>
      <form onSubmit={submit}>
        <label>
          {labels.url}
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://youtube.com/watch?v=…" required />
        </label>
        <label>
          {labels.quality}
          <select value={quality} onChange={(e) => setQuality(e.target.value)}>
            <option>360p</option>
            <option>720p</option>
            <option>1080p</option>
          </select>
        </label>
        <button type="submit" disabled={busy}>
          {busy ? labels.sending : labels.submit}
        </button>
      </form>
      {problem && <p role="alert">{problem}</p>}
      {item && (
        <div className="status" data-status={item.status}>
          <strong>{item.title}</strong> — {labels[item.status]}
          {!FINAL.has(item.status) && <button onClick={stop}>{labels.cancel}</button>}
          {item.status === 'done' && item.media_id && <Link to={`/watch/${item.media_id}`}>{labels.watch}</Link>}
        </div>
      )}
    </section>
  )
}
