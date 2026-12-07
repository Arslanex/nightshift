import type { RouteObject } from 'react-router-dom'
import { PageRenderer } from './PageRenderer'
import { pages } from './registry'

// Yönlendirme tablosu sayfa verisinden üretilir; yeni sayfa için bu dosya değişmez.
// key: sayfa değişince widget durumu (ör. Deferred 'açıldı') bir sonraki sayfanın aynı konumdaki widget'ına sızmaz.
export const routes: RouteObject[] = pages.map((page) => ({ path: page.route, element: <PageRenderer key={page.route} page={page} /> }))
