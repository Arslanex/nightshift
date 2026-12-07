import { Suspense, useEffect, useRef, useState, type ReactNode } from 'react'
import type { Defer, PageDef, WidgetRef } from '@/shared/page'
import { templateOf, widgetOf } from './registry'

const whenIdle = (fn: () => void) => {
  if ('requestIdleCallback' in window) {
    const id = window.requestIdleCallback(fn)
    return () => window.cancelIdleCallback(id)
  }
  const id = setTimeout(fn, 50)
  return () => clearTimeout(id)
}

// eager: hemen · idle: tarayıcı boşalınca · visible: ekrana yaklaşınca. Yüklenmeyen widget ağ ve CPU harcamaz.
function Deferred({ mode, children }: { mode: Defer; children: ReactNode }) {
  const holder = useRef<HTMLDivElement>(null)
  const [on, setOn] = useState(mode === 'eager')
  useEffect(() => {
    if (on) return
    if (mode === 'idle') return whenIdle(() => setOn(true))
    const watcher = new IntersectionObserver(([entry]) => entry.isIntersecting && setOn(true), { rootMargin: '200px' })
    if (holder.current) watcher.observe(holder.current)
    return () => watcher.disconnect()
  }, [on, mode])
  return on ? <>{children}</> : <div ref={holder} style={{ minHeight: 1 }} />
}

function Widget({ item }: { item: WidgetRef }) {
  const { View, meta } = widgetOf(item.widget)
  return (
    <Deferred mode={item.defer ?? meta.defer ?? 'visible'}>
      <Suspense fallback={<div aria-busy="true" />}>
        <View {...(item.props ?? {})} />
      </Suspense>
    </Deferred>
  )
}

export function PageRenderer({ page }: { page: PageDef }) {
  const { Template, meta } = templateOf(page.template)
  const unknown = Object.keys(page.slots).filter((slot) => !meta.slots.includes(slot))
  if (unknown.length) throw new Error(`${page.route}: '${page.template}' şablonunda slot yok: ${unknown.join(', ')}`)
  const slots = Object.fromEntries(
    Object.entries(page.slots).map(([slot, items]) => [slot, items.map((item, i) => <Widget key={`${page.route}:${slot}:${i}:${item.widget}`} item={item} />)]),
  )
  return (
    <Suspense fallback={null}>
      <Template slots={slots} />
    </Suspense>
  )
}
