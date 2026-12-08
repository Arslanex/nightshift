// Geliştirme sunucusu için sahte downloader backend'i: uçlar ve hata kodları backend arch/flows/ dosyalarıyla aynı.
// Gerçek backend'in HTTP sunucusu yok (örnek); bu eklenti yalnız `vite` (dev) altında çalışır.
import { existsSync, readFileSync } from 'node:fs'
import type { Plugin } from 'vite'

type Item = { id: string; status: string; title: string; media_id: string | null; ticks: number }
const media = new Map([
  ['m1', { id: 'm1', title: 'Deniz kenarı', seconds: 5 }],
  ['m2', { id: 'm2', title: 'Bozuk kayıt', seconds: 42 }],
])
const downloads = new Map<string, Item>()
let seq = 0

export function fakeBackend(sampleVideo?: string): Plugin {
  return {
    name: 'fake-downloader-backend',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url ?? '/', 'http://x')
        const send = (status: number, body: unknown) => {
          res.statusCode = status
          res.setHeader('content-type', 'application/json')
          res.end(JSON.stringify(body))
        }
        const fail = (status: number, error: string) => send(status, { error })
        const out = (d: Item) => ({ id: d.id, status: d.status, title: d.title, media_id: d.media_id })
        const p = url.pathname
        if (p === '/media/m1.mp4' && sampleVideo && existsSync(sampleVideo)) {
          res.setHeader('content-type', 'video/mp4')
          return res.end(readFileSync(sampleVideo))
        }
        if (!p.startsWith('/v1/')) return next()
        let m: RegExpMatchArray | null
        if (req.method === 'GET' && p === '/v1/library') return send(200, { items: [...media.values()] })
        if (req.method === 'GET' && (m = p.match(/^\/v1\/library\/([^/]+)\/link$/))) {
          const id = decodeURIComponent(m[1])
          return media.has(id) ? send(200, { url: `/media/${id}.mp4?sig=dev` }) : fail(404, 'media_not_found')
        }
        if (req.method === 'POST' && p === '/v1/downloads') {
          const chunks: Buffer[] = []
          for await (const c of req) chunks.push(c as Buffer)
          const body = JSON.parse(Buffer.concat(chunks).toString() || '{}')
          if (!/^https:\/\/(www\.)?(youtube\.com\/watch\?v=|youtu\.be\/)/.test(body.url ?? '')) return fail(422, 'invalid_url')
          if (String(body.url).includes('uzun')) return fail(422, 'video_too_long')
          const d = { id: `d${++seq}`, status: 'queued', title: `Video ${seq}`, media_id: null, ticks: 0 }
          downloads.set(d.id, d)
          return send(201, out(d))
        }
        if (req.method === 'GET' && (m = p.match(/^\/v1\/downloads\/([^/]+)$/))) {
          const d = downloads.get(m[1])
          if (!d) return fail(404, 'download_not_found')
          d.ticks++
          if (d.status === 'queued' && d.ticks >= 1) d.status = 'running'
          if (d.status === 'running' && d.ticks >= 3) {
            d.status = 'done'
            d.media_id = `m${100 + seq}`
            media.set(d.media_id, { id: d.media_id, title: d.title, seconds: 5 })
          }
          return send(200, out(d))
        }
        if (req.method === 'POST' && (m = p.match(/^\/v1\/downloads\/([^/]+)\/cancel$/))) {
          const d = downloads.get(m[1])
          if (!d) return fail(404, 'download_not_found')
          if (d.status === 'done' || d.status === 'failed') return fail(409, 'already_finished')
          d.status = 'cancelled'
          return send(200, out(d))
        }
        return fail(404, 'not_found')
      })
    },
  }
}
