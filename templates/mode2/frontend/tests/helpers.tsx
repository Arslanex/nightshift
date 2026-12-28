import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

import { AppRoutes } from "../src/app/router";

type Answer = [number, unknown?];

export const SESSIONS = {
  sales: { user_id: "u1", name: "Ada", email: "ada@example.com", role: "sales", can_manage_users: false, can_archive_contacts: false },
  admin: { user_id: "u2", name: "Bob", email: "bob@example.com", role: "admin", can_manage_users: true, can_archive_contacts: true },
};

// Bütün uygulamayı, verilen rolle girilmiş gibi açar. Sayfalar router ve oturumla birlikte denenir.
export function openApp(path: string, as: keyof typeof SESSIONS | null, routes: Record<string, Answer | Answer[]> = {}) {
  const session: Answer = as ? [200, SESSIONS[as]] : [401, { code: "session_invalid", message: "x" }];
  const calls = mockApi({ "GET /auth/session": session, ...routes });
  render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
  return calls;
}

// Sahte arka uç: "YÖNTEM /yol" → [durum, gövde] veya sırayla verilecek cevaplar. Tanımsız çağrı testi düşürür.
export function mockApi(routes: Record<string, Answer | Answer[]>) {
  const left = structuredClone(routes);
  const calls: { key: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace(/^\/api/, "")}`;
    calls.push({ key, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const found = left[key];
    const route = (Array.isArray(found?.[0]) ? ((found as Answer[]).length > 1 ? (found as Answer[]).shift() : found[0]) : found) as Answer | undefined;
    if (!route) throw new Error(`beklenmeyen çağrı: ${key}`);
    const [status, body] = route;
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  return calls;
}
