// Kitaplık: tamamlanmış videolar (backend library.browse).
import { get } from '@/shared/api'

export interface Media {
  id: string
  title: string
  seconds: number
}

export const browse = () => get<{ items: Media[] }>('/v1/library')
