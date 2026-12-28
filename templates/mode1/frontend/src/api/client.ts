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

const BASE = import.meta.env.VITE_API_BASE ?? "/api";

export async function api<T>(
  path: string,
  init: { method?: string; body?: unknown; editorKey?: string } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (init.editorKey !== undefined) {
    // HTTP başlığı ASCII dışını taşımaz; fetch düşer ve "sunucuya ulaşılamadı" sanılırdı.
    if (!/^[\x20-\x7e]+$/.test(init.editorKey)) {
      throw new ApiError(401, "editor_token_invalid", "Editör belirteci eksik veya hatalı.");
    }
    headers.Authorization = `Bearer ${init.editorKey}`;
  }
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
    throw new ApiError(
      response.status,
      data?.code ?? "internal_error",
      data?.message ?? "Beklenmeyen bir hata oluştu.",
      data?.fields,
    );
  }
  return data as T;
}
