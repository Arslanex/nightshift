import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

// Sahte arka uç: "YÖNTEM /yol" → [durum, gövde]. Tanımsız çağrı testi düşürür.
export function mockApi(routes: Record<string, [number, unknown?]>) {
  const calls: { key: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace(/^\/api/, "")}`;
    calls.push({ key, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const route = routes[key];
    if (!route) throw new Error(`beklenmeyen çağrı: ${key}`);
    const [status, body] = route;
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  return calls;
}

export function renderAt(path: string, route: string, element: ReactElement) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={route} element={element} />
      </Routes>
    </MemoryRouter>,
  );
}
