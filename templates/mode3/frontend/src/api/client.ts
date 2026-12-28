import type { components } from "./schema";

// Arka uçla konuşan tek yer. İstek ve cevap tipleri schema.d.ts'ten gelir; elle tip yazılmaz.
export type Schemas = components["schemas"];

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fields: { field: string; message: string }[] = [],
  ) {
    super(message);
  }
}

// Oturum çerezdedir; tarayıcı kendisi gönderir, JavaScript göremez. Oturum düşünce dinleyene haber verilir.
export const sessionLost = new EventTarget();
// Oturumun içi değişince (yetki veya kurum erişimi düştü, başka pencerede kurum veya kişi değişti) yeniden okunur.
export const sessionChanged = new EventTarget();

const CHANGED = new Set(["forbidden", "session_changed", "tenant_not_selected", "tenant_suspended"]);
const BASE = import.meta.env.VITE_API_BASE ?? "/api";

// Ekranda kimin göründüğü. Çerezdeki oturum başka pencerede değiştiyse arka uç isteği yapmaz (session_changed).
let actingAs: string | undefined;
export function actAs(who: string | undefined) {
  actingAs = who;
}

export async function api<T>(
  path: string,
  init: { method?: string; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (actingAs) headers["X-Acting-As"] = actingAs;
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method: init.method ?? "GET",
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError(0, "network_error", "Sunucuya ulaşılamadı.");
  }
  if (response.status === 204) return undefined as T;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (data?.code === "session_invalid") sessionLost.dispatchEvent(new Event("lost"));
    if (CHANGED.has(data?.code)) sessionChanged.dispatchEvent(new Event("changed"));
    throw new ApiError(
      response.status,
      data?.code ?? "internal_error",
      data?.message ?? "Beklenmeyen bir hata oluştu.",
      data?.fields,
    );
  }
  return data as T;
}
