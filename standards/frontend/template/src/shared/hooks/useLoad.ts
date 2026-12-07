// Veri yükleyen widget'ın üç hâli tek yerden: loading -> ok | error. states.yaml'daki hâllerle birebir.
import { useCallback, useEffect, useState } from 'react'

export type Load<T> =
  | { state: 'loading' }
  | { state: 'ok'; data: T }
  | { state: 'error'; error: unknown }

export function useLoad<T>(load: () => Promise<T>, deps: unknown[]): Load<T> & { reload: () => void } {
  const [value, setValue] = useState<Load<T>>({ state: 'loading' })
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setValue({ state: 'loading' })
    load().then(
      (data) => alive && setValue({ state: 'ok', data }),
      (error) => alive && setValue({ state: 'error', error }),
    )
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])
  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { ...value, reload }
}
