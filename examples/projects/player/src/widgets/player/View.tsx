import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { ApiError, errorText } from '@/shared/api'
import { useLoad } from '@/shared/hooks/useLoad'
import { link } from './api'
import { labels } from './labels'

export default function Player() {
  const { mediaId = '' } = useParams()
  const res = useLoad(() => link(mediaId), [mediaId])
  const [broken, setBroken] = useState(false)
  if (res.state === 'loading') return <section data-widget="player" className="card" aria-busy="true">Yükleniyor…</section>
  if (res.state === 'error') {
    const missing = res.error instanceof ApiError && res.error.code === 'media_not_found'
    return (
      <section data-widget="player" className="card" role="alert">
        {missing ? labels.notFound : errorText(res.error, labels)}
        {!missing && <button onClick={res.reload}>{labels.retry}</button>}
      </section>
    )
  }
  return (
    <section data-widget="player" className="card">
      {broken ? (
        <p role="alert">{labels.unplayable}</p>
      ) : (
        <video data-testid="video" src={res.data.url} controls autoPlay onError={() => setBroken(true)} />
      )}
    </section>
  )
}
