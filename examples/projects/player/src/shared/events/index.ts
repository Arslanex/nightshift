// Widget'lar arası haber: widget'lar birbirini import etmez, olayla konuşur.
// Ad '<alan>.<olay>' (ör. library.changed) ve sabit dize olmalı: nightshift layout emit/useEvent çağrılarını okur,
// widget'ın states.yaml'ındaki emits/listens ile ve diğer widget'larla karşılaştırır (dinleyeni olmayan yayın,
// yayınlayanı olmayan dinleme). Yük yalnız düz veri olur.
import { useEffect, useRef } from 'react'

const bus = new EventTarget()

export function emit(name: string, detail?: unknown): void {
  bus.dispatchEvent(new CustomEvent(name, { detail }))
}

/** Hook dışı dinleme (testler ve React dışı kod); dönen işlev aboneliği kaldırır. */
export function listen(name: string, handler: (detail: unknown) => void): () => void {
  const on = (e: Event) => handler((e as CustomEvent).detail)
  bus.addEventListener(name, on)
  return () => bus.removeEventListener(name, on)
}

export function useEvent(name: string, handler: (detail: unknown) => void): void {
  const latest = useRef(handler)
  latest.current = handler
  useEffect(() => {
    const on = (e: Event) => latest.current((e as CustomEvent).detail)
    bus.addEventListener(name, on)
    return () => bus.removeEventListener(name, on)
  }, [name])
}
