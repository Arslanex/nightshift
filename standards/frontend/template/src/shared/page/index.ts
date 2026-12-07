// Sayfa sözleşmesi: sayfa, şablon ve widget'ın birbirini import etmeden buluştuğu tek yer.
export type Defer = 'eager' | 'visible' | 'idle'

export interface WidgetMeta { defer?: Defer }
export interface TemplateMeta { slots: string[] }
export interface WidgetRef { widget: string; props?: Record<string, unknown>; defer?: Defer }
export interface PageDef {
  route: string
  template: string
  slots: Record<string, WidgetRef[]>
  title?: string
}

export const defineWidget = (meta: WidgetMeta): WidgetMeta => meta
export const defineTemplate = (meta: TemplateMeta): TemplateMeta => meta
export const definePage = (page: PageDef): PageDef => page
