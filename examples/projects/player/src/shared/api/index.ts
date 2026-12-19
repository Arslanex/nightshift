// Ağ tek kapıdan: widget'ların api.ts dosyaları backend'e yalnız bu yardımcılarla gider (get/post/put/patch/del).
// nightshift layout bu çağrıları okur ve widget'ın states.yaml sözleşmesiyle, backend'in akışlarıyla karşılaştırır.
// Hata gövdesi {"error": "<kod>"} -> ApiError.code; ağ kopukluğu 'network'.
export class ApiError extends Error {
  constructor(
    public code: string,
    public status: number,
  ) {
    super(code)
  }
}

const BASE: string = (import.meta as { env?: Record<string, string> }).env?.VITE_API_BASE ?? ''

export const schema = {
  parse<T>(data: unknown): T {
    return data as T
  },
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(BASE + path, {
      method,
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('network', 0)
  }
  const data = res.status === 204 ? undefined : await res.json().catch(() => undefined)
  if (!res.ok) throw new ApiError(String((data as { error?: unknown } | undefined)?.error ?? 'unknown'), res.status)
  return schema.parse<T>(data)
}

export const get = <T>(path: string) => request<T>('GET', path)
export const post = <T>(path: string, body?: unknown) => request<T>('POST', path, body)
export const put = <T>(path: string, body?: unknown) => request<T>('PUT', path, body)
export const patch = <T>(path: string, body?: unknown) => request<T>('PATCH', path, body)
export const del = <T>(path: string) => request<T>('DELETE', path)

/** Hata kodunu widget'ın labels.ts metnine çevirir; bilinmeyen kod genel metne düşer. */
export function errorText(err: unknown, labels: Record<string, string>, fallback = 'error'): string {
  const code = err instanceof ApiError ? err.code : 'unknown'
  return labels[code] ?? labels[fallback] ?? code
}
