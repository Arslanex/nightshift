import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { act } from '@testing-library/react'
import { fakeFetch } from '@/shared/api/fake'
import { emit } from '@/shared/events'
import LibraryGrid from './View'

const show = () => render(<MemoryRouter><LibraryGrid /></MemoryRouter>)
afterEach(() => vi.unstubAllGlobals())

it('liste gelene kadar yükleniyor gösterir', () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library': 'pending' }))
  show()
  expect(screen.getByText('Yükleniyor…')).toHaveAttribute('aria-busy', 'true')
})

it('kitaplık boşsa yönlendiren mesaj gösterir', async () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library': { body: { items: [] } } }))
  show()
  expect(await screen.findByText(/Henüz video yok/)).toBeInTheDocument()
})

it('videoları izleme bağlantısıyla listeler', async () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library': { body: { items: [{ id: 'm1', title: 'Kedi', seconds: 75 }] } } }))
  show()
  expect(await screen.findByRole('link', { name: 'Kedi' })).toHaveAttribute('href', '/watch/m1')
  expect(screen.getByText('1:15')).toBeInTheDocument()
})

it('yüklenemezse hata ve tekrar dene gösterir', async () => {
  const fetch = fakeFetch({ 'GET /v1/library': ['network', { body: { items: [{ id: 'm1', title: 'Kedi', seconds: 5 }] } }] })
  vi.stubGlobal('fetch', fetch)
  show()
  expect(await screen.findByRole('alert')).toHaveTextContent('Kitaplık yüklenemedi.')
  await userEvent.click(screen.getByRole('button', { name: 'Tekrar dene' }))
  expect(await screen.findByRole('link', { name: 'Kedi' })).toBeInTheDocument()
})

it('kitaplık değişince listeyi yeniler', async () => {
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library': [{ body: { items: [] } }, { body: { items: [{ id: 'm9', title: 'Yeni', seconds: 3 }] } }] }))
  show()
  await screen.findByText(/Henüz video yok/)
  act(() => emit('library.changed', { mediaId: 'm9' }))
  expect(await screen.findByRole('link', { name: 'Yeni' })).toHaveAttribute('href', '/watch/m9')
})
