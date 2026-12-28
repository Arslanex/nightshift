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
// Kurum erişimi düşünce (üyelik bitti, kurum durduruldu) oturum yeniden okunur; kişi kurum seçimine döner.
export const tenantLost = new EventTarget();

const BASE = import.meta.env.VITE_API_BASE ?? "/api";

export async function api<T>(
  path: string,
  init: { method?: string; body?: unknown } = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method: init.method ?? "GET",
      headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError(0, "network_error", "Sunucuya ulaşılamadı.");
  }
  if (response.status === 204) return undefined as T;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (data?.code === "session_invalid") sessionLost.dispatchEvent(new Event("lost"));
    if (data?.code === "tenant_not_selected" || data?.code === "tenant_suspended") tenantLost.dispatchEvent(new Event("lost"));
    throw new ApiError(
      response.status,
      data?.code ?? "internal_error",
      data?.message ?? "Beklenmeyen bir hata oluştu.",
      data?.fields,
    );
  }
  return data as T;
}
