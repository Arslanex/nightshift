// Test ve geliştirme için sahte backend: 'METHOD /yol' -> yanıt(lar). Dizi sırayla tüketilir, sonuncusu tekrarlanır.
// 'network' yanıtı ağ kopukluğunu taklit eder. Widget testleri gerçek istemciyi (shared/api) bununla koşar.
export type Reply = { status?: number; body?: unknown } | 'network' | 'pending'

export function fakeFetch(routes: Record<string, Reply | Reply[]>) {
  const used: Record<string, number> = {}
  const calls: { key: string; body: unknown }[] = []
  const fn = async (input: string, init?: { method?: string; body?: string }) => {
    const key = `${init?.method ?? 'GET'} ${String(input).split('?')[0]}`
    calls.push({ key, body: init?.body ? JSON.parse(init.body) : undefined })
    const entry = routes[key]
    if (entry === undefined) throw new Error(`sahte backend: tanımsız çağrı ${key}`)
    const list = Array.isArray(entry) ? entry : [entry]
    const i = Math.min(used[key] ?? 0, list.length - 1)
    used[key] = i + 1
    const reply = list[i]
    if (reply === 'network') throw new TypeError('Failed to fetch')
    if (reply === 'pending') return new Promise<never>(() => {})
    const status = reply.status ?? 200
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
      status,
      headers: { 'content-type': 'application/json' },
    })
  }
  return Object.assign(fn, { calls })
}
