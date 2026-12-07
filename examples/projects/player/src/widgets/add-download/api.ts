// İndirme isteği ve takibi (backend downloads.request / status / cancel).
import { get, post } from '@/shared/api'

export interface Download {
  id: string
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  title: string
  media_id: string | null
}

export const request = (url: string, quality: string) => post<Download>('/v1/downloads', { url, quality })
export const status = (id: string) => get<Download>(`/v1/downloads/${id}`)
export const cancel = (id: string) => post<Download>(`/v1/downloads/${id}/cancel`)
