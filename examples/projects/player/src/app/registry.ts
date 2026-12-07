// Kayıt defteri koddan değil klasörden doğar: widgets/<ad>/, templates/<ad>/, pages/<ad>/ eklemek yeter.
// meta.ts ve page.ts küçüktür, hemen yüklenir; View.tsx ve Template.tsx kullanılana kadar yüklenmez.
import { lazy, type ComponentType, type ReactNode } from 'react'
import type { PageDef, TemplateMeta, WidgetMeta } from '@/shared/page'

type Loader = () => Promise<{ default: ComponentType<any> }>
export type TemplateComponent = ComponentType<{ slots: Record<string, ReactNode> }>

const folder = (path: string) => path.split('/').slice(-2)[0]
const byFolder = <T,>(mods: Record<string, T>): Record<string, T> =>
  Object.fromEntries(Object.entries(mods).map(([path, mod]) => [folder(path), mod]))

const widgetMeta = byFolder(import.meta.glob<{ default: WidgetMeta }>('../widgets/*/meta.ts', { eager: true }))
const widgetView = byFolder(import.meta.glob<{ default: ComponentType<any> }>('../widgets/*/View.tsx'))
const templateMeta = byFolder(import.meta.glob<{ default: TemplateMeta }>('../templates/*/meta.ts', { eager: true }))
const templateView = byFolder(import.meta.glob<{ default: TemplateComponent }>('../templates/*/Template.tsx'))

const cache = new Map<string, ComponentType<any>>()
function lazyOf(key: string, load: Loader | undefined, what: string): ComponentType<any> {
  if (!load) throw new Error(`${what} yok: ${key}`)
  if (!cache.has(key)) cache.set(key, lazy(load))
  return cache.get(key)!
}

export const widgetOf = (id: string) => ({ View: lazyOf(`w:${id}`, widgetView[id], 'widget'), meta: widgetMeta[id]?.default ?? {} })
export const templateOf = (id: string) => ({
  Template: lazyOf(`t:${id}`, templateView[id], 'şablon') as TemplateComponent,
  meta: templateMeta[id]?.default ?? { slots: [] },
})
export const pages: PageDef[] = Object.values(
  import.meta.glob<{ default: PageDef }>('../pages/*/page.ts', { eager: true }),
).map((mod) => mod.default)
