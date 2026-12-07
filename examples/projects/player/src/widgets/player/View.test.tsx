import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { fakeFetch } from '@/shared/api/fake'
import Player from './View'

const show = (id = 'm1') =>
  render(
    <MemoryRouter initialEntries={[`/watch/${id}`]}>
      <Routes>
        <Route path="/watch/:mediaId" element={<Player />} />
      </Routes>
    </MemoryRouter>,
  )
afterEach(() => vi.unstubAllGlobals())

it('bağlantı gelene kadar yükleniyor gösterir', () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library/m1/link': 'pending' }))
  show()
  expect(screen.getByText('Yükleniyor…')).toHaveAttribute('aria-busy', 'true')
})

it('videoyu gelen bağlantıyla oynatır', async () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library/m1/link': { body: { url: 'https://cdn.test/m1.mp4?sig=1' } } }))
  show()
  expect(await screen.findByTestId('video')).toHaveAttribute('src', 'https://cdn.test/m1.mp4?sig=1')
})

it('video kitaplıkta yoksa bulunamadı der', async () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library/yok/link': { status: 404, body: { error: 'media_not_found' } } }))
  show('yok')
  expect(await screen.findByRole('alert')).toHaveTextContent('Bu video kitaplıkta yok.')
  expect(screen.queryByRole('button')).toBeNull()
})

it('ağ hatasında hata ve tekrar dene gösterir', async () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library/m1/link': 'network' }))
  show()
  expect(await screen.findByRole('alert')).toHaveTextContent('Video bağlantısı alınamadı.')
  expect(screen.getByRole('button', { name: 'Tekrar dene' })).toBeInTheDocument()
})

it('tarayıcı videoyu açamazsa oynatılamadı der', async () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library/m1/link': { body: { url: 'https://cdn.test/bozuk.mp4' } } }))
  show()
  fireEvent.error(await screen.findByTestId('video'))
  expect(await screen.findByRole('alert')).toHaveTextContent('Video oynatılamadı.')
})
