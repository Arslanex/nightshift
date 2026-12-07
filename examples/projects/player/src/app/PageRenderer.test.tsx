// Çalışma zamanı regresyonu: sayfa değişince bir widget'ın durumu sonraki sayfanın aynı slotundaki widget'a geçmemeli.
import { act, render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { expect, it, vi } from 'vitest'
import { fakeFetch } from '@/shared/api/fake'
import { routes } from './routes'

it('sayfa değişince ertelenmiş widget kendi sırasını bekler', async () => {
  const seen: Element[] = []
  vi.stubGlobal('IntersectionObserver', class {
    constructor(_cb: unknown) {}
    observe(el: Element) { seen.push(el) }
    disconnect() {}
  })
  vi.stubGlobal('fetch', fakeFetch({ 'GET /v1/library': { body: { items: [] } }, 'GET /v1/library/m1/link': 'pending' }))
  const router = createMemoryRouter(routes, { initialEntries: ['/'] })
  render(<RouterProvider router={router} />)
  expect(await screen.findByLabelText('YouTube adresi')).toBeInTheDocument() // yan slot: add-download (eager)
  await act(() => router.navigate('/watch/m1'))
  expect(await screen.findByText('Yükleniyor…')).toBeInTheDocument() // ana slot: player (eager)
  expect(screen.queryByText('Kitaplık')).toBeNull() // yan slot: library-grid (visible) henüz açılmadı
  expect(seen.length).toBeGreaterThan(0) // görünürlük gözlemcisi kuruldu
  vi.unstubAllGlobals()
})
