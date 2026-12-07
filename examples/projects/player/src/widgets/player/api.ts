// Oynatıcı: kitaplıktaki videonun imzalı bağlantısı (backend library.link).
import { get } from '@/shared/api'

export const link = (mediaId: string) => get<{ url: string }>(`/v1/library/${encodeURIComponent(mediaId)}/link`)
