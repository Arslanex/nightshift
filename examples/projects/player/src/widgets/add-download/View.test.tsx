import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { fakeFetch, type Reply } from '@/shared/api/fake'
import { listen } from '@/shared/events'
import AddDownload from './View'

const dl = (status: string, media_id: string | null = null) => ({ body: { id: 'd1', status, title: 'Kedi', media_id } })
const err = (status: number, code: string): Reply => ({ status, body: { error: code } })
afterEach(() => vi.unstubAllGlobals())

async function send(routes: Parameters<typeof fakeFetch>[0], url = 'https://youtube.com/watch?v=abc') {
  const fetch = fakeFetch(routes)
  vi.stubGlobal('fetch', fetch)
  render(<MemoryRouter><AddDownload pollMs={5} /></MemoryRouter>)
  await userEvent.type(screen.getByLabelText('YouTube adresi'), url)
  await userEvent.click(screen.getByRole('button', { name: 'İndir' }))
  return fetch
}

it('boş formla başlar', () => {
  vi.stubGlobal('fetch', fakeFetch({}))
  render(<MemoryRouter><AddDownload /></MemoryRouter>)
  expect(screen.getByLabelText('YouTube adresi')).toHaveValue('')
  expect(screen.getByLabelText('Kalite')).toHaveValue('720p')
  expect(screen.queryByRole('alert')).toBeNull()
})

it('gönderirken düğmeyi kilitler', async () => {
  await send({ 'POST /v1/downloads': 'pending' })
  expect(screen.getByRole('button', { name: 'Gönderiliyor…' })).toBeDisabled()
})

it('indirme bitene kadar durumu izler ve izle bağlantısı verir', async () => {
  const fetch = await send({
    'POST /v1/downloads': dl('queued'),
    'GET /v1/downloads/d1': [dl('running'), dl('done', 'm9')],
  })
  expect(await screen.findByRole('link', { name: 'İzle' })).toHaveAttribute('href', '/watch/m9')
  expect(fetch.calls[0]).toEqual({ key: 'POST /v1/downloads', body: { url: 'https://youtube.com/watch?v=abc', quality: '720p' } })
  expect(fetch.calls.filter((c) => c.key === 'GET /v1/downloads/d1').length).toBe(2)
})

it('indirme bitince kitaplığa haber verir', async () => {
  const heard: unknown[] = []
  const off = listen('library.changed', (d) => heard.push(d))
  await send({ 'POST /v1/downloads': dl('queued'), 'GET /v1/downloads/d1': dl('done', 'm9') })
  await screen.findByRole('link', { name: 'İzle' })
  expect(heard).toEqual([{ mediaId: 'm9' }])
  off()
})

it('bekleyen indirmeyi iptal eder', async () => {
  await send({ 'POST /v1/downloads': dl('queued'), 'GET /v1/downloads/d1': 'pending', 'POST /v1/downloads/d1/cancel': dl('cancelled') })
  await userEvent.click(await screen.findByRole('button', { name: 'İptal et' }))
  expect(await screen.findByText(/İptal edildi/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'İptal et' })).toBeNull()
})

it('YouTube olmayan adreste uyarır', async () => {
  await send({ 'POST /v1/downloads': err(422, 'invalid_url') }, 'https://example.com/x')
  expect(await screen.findByRole('alert')).toHaveTextContent('Bu bir YouTube adresi değil.')
})

it('çok uzun videoda uyarır', async () => {
  await send({ 'POST /v1/downloads': err(422, 'video_too_long') })
  expect(await screen.findByRole('alert')).toHaveTextContent('Video çok uzun')
})

it('takip edilen kayıt kaybolursa söyler', async () => {
  await send({ 'POST /v1/downloads': dl('queued'), 'GET /v1/downloads/d1': err(404, 'download_not_found') })
  expect(await screen.findByRole('alert')).toHaveTextContent('İndirme kaydı bulunamadı.')
})

it('iptalde kayıt yoksa söyler', async () => {
  await send({ 'POST /v1/downloads': dl('queued'), 'GET /v1/downloads/d1': 'pending', 'POST /v1/downloads/d1/cancel': err(404, 'download_not_found') })
  await userEvent.click(await screen.findByRole('button', { name: 'İptal et' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('İndirme kaydı bulunamadı.')
})

it('bitmiş indirme iptal edilemez der', async () => {
  await send({ 'POST /v1/downloads': dl('queued'), 'GET /v1/downloads/d1': 'pending', 'POST /v1/downloads/d1/cancel': err(409, 'already_finished') })
  await userEvent.click(await screen.findByRole('button', { name: 'İptal et' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('İndirme zaten bitti')
})

it('ağ hatasında genel hata gösterir', async () => {
  await send({ 'POST /v1/downloads': 'network' })
  expect(await screen.findByRole('alert')).toHaveTextContent('Bir şeyler ters gitti')
})
