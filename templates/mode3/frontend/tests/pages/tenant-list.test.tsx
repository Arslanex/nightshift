import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import { openApp, SESSIONS } from "../helpers";

const EMPTY = { items: [], total: 0 };
const A = { id: "t1", name: "Kurum A", status: "active" };
const B = { id: "t2", name: "Kurum B", status: "active" };
const LIST = "GET /contacts?limit=20&offset=0";
const inB = { ...SESSIONS.sales, tenant: { ...SESSIONS.sales.tenant, id: "t2", name: "Kurum B" } };
const contact = (name: string) => ({ id: name, name, email: null, owner_id: "u1", archived_at: null, version: 1 });

test("kurumu olmayan hangi adresi açarsa seçimi görür; seçince o adrese geçer", async () => {
  const calls = openApp("/contacts/c1", "noTenant", {
    "GET /tenants": [200, { items: [A, { ...B, status: "suspended" }], total: 2 }],
    "GET /my-invitations": [200, EMPTY],
    "POST /auth/switch-tenant": [200, SESSIONS.sales],
    "GET /contacts/c1": [200, contact("Zeynep")],
  });
  expect(await screen.findByText("Kurum B · kullanımı durdurulmuş")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Kurum A" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Zeynep" })).toBeInTheDocument();
  expect(calls.find((c) => c.key === "POST /auth/switch-tenant")?.body).toEqual({ tenant_id: "t1" });
});

test("davet kabul edilince kurum listeye gelir", async () => {
  openApp("/", "noTenant", {
    "GET /tenants": [[200, EMPTY], [200, { items: [B], total: 1 }]],
    "GET /my-invitations": [[200, { items: [{ id: "i1", tenant_name: "Kurum B", role: "sales" }], total: 1 }], [200, EMPTY]],
    "POST /my-invitations/i1/accept": [204],
  });
  expect(await screen.findByText("Henüz bir kurumda değilsiniz.")).toBeInTheDocument();
  await userEvent.click(await screen.findByRole("button", { name: "Kurum B davetini kabul et" }));
  expect(await screen.findByRole("button", { name: "Kurum B" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Davetler" })).not.toBeInTheDocument();
});

test("açılan kuruma hemen girilir", async () => {
  const calls = openApp("/", "noTenant", {
    "GET /tenants": [200, EMPTY],
    "GET /my-invitations": [200, EMPTY],
    "POST /tenants": [201, B],
    "POST /auth/switch-tenant": [200, inB],
    [LIST]: [200, EMPTY],
  });
  await userEvent.type(await screen.findByLabelText("Kurumun adı"), "Kurum B");
  await userEvent.click(screen.getByRole("button", { name: "Kurum aç" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Kişiler" })).toBeInTheDocument();
  expect(calls.find((c) => c.key === "POST /auth/switch-tenant")?.body).toEqual({ tenant_id: "t2" });
});

test("kurum değişince önceki kurumun verisi ekranda kalmaz", async () => {
  openApp("/", "sales", {
    "GET /auth/session": [[200, SESSIONS.sales], [200, inB]],
    [LIST]: [[200, { items: [contact("Eski")], total: 1 }], [200, { items: [contact("Yeni")], total: 1 }]],
  });
  await userEvent.type(await screen.findByLabelText("Ad"), "yarım");
  document.dispatchEvent(new Event("visibilitychange")); // başka sekmede kurum değişmiş
  expect(await screen.findByRole("link", { name: "Yeni" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Eski" })).not.toBeInTheDocument();
  expect(screen.getByLabelText("Ad")).toHaveValue("");
  expect(screen.getByText(/Başka bir pencerede/)).toBeInTheDocument(); // yazılanın neden silindiği söylenir
  await userEvent.click(screen.getByRole("button", { name: "Tamam" }));
  expect(screen.queryByText(/Başka bir pencerede/)).not.toBeInTheDocument();
});

test("çalışırken üyelik biterse kurum seçimine dönülür", async () => {
  openApp("/", "sales", {
    "GET /auth/session": [[200, SESSIONS.sales], [200, SESSIONS.noTenant]],
    [LIST]: [403, { code: "tenant_not_selected", message: "x" }],
    "GET /tenants": [200, EMPTY],
    "GET /my-invitations": [200, EMPTY],
  });
  expect(await screen.findByRole("heading", { level: 1, name: "Kurumlar" })).toBeInTheDocument();
});

test("hata: kurumlar yüklenemezse ve geçiş olmazsa söyler", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  openApp("/tenants", "sales", {
    "GET /tenants": [200, { items: [A, B], total: 2 }],
    "GET /my-invitations": [500, { code: "internal_error", message: "x" }],
    "POST /auth/switch-tenant": [404, { code: "tenant_not_found", message: "x" }],
  });
  expect(await screen.findByText("Davetler yüklenemedi. Sayfayı yenileyin.")).toBeInTheDocument();
  expect(screen.getByText("Kurum A · seçili")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Kurum B" }));
  expect(await screen.findByText("Kuruma geçilemedi. Sayfayı yenileyin.")).toBeInTheDocument();
});

test("aynı kurumda başka kişi girmişse öncekinin verisi ekranda kalmaz", async () => {
  openApp("/", "sales", {
    "GET /auth/session": [[200, SESSIONS.sales], [200, { ...SESSIONS.sales, user_id: "u2", name: "Bob" }]],
    [LIST]: [[200, { items: [contact("Eski")], total: 1 }], [200, { items: [contact("Yeni")], total: 1 }]],
  });
  expect(await screen.findByRole("link", { name: "Eski" })).toBeInTheDocument();
  document.dispatchEvent(new Event("visibilitychange"));
  expect(await screen.findByRole("link", { name: "Yeni" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Eski" })).not.toBeInTheDocument();
});

test("geç gelen eski oturum cevabı kurum değişimini geri almaz", async () => {
  openApp("/tenants", "sales", {
    "GET /tenants": [200, { items: [A, B], total: 2 }],
    "GET /my-invitations": [200, EMPTY],
    "POST /auth/switch-tenant": [200, inB],
    [LIST]: [200, EMPTY],
  });
  const other = await screen.findByRole("button", { name: "Kurum B" });
  const real = globalThis.fetch;
  let answer = () => {};
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
    url.endsWith("/auth/session")
      ? new Promise<Response>((done) => { answer = () => done(new Response(JSON.stringify(SESSIONS.sales), { status: 200 })); })
      : real(url, init));
  document.dispatchEvent(new Event("visibilitychange")); // soru gitti, cevabı gecikti
  await userEvent.click(other);
  expect(await screen.findByRole("link", { name: "Kurum B" })).toBeInTheDocument();
  answer();
  await new Promise((done) => setTimeout(done, 20));
  expect(screen.getByRole("link", { name: "Kurum B" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Kurum A" })).not.toBeInTheDocument();
});

test("kurumu seçili olmayan ekranda da öncekinin listesi kalmaz", async () => {
  openApp("/tenants", "noTenant", {
    "GET /auth/session": [[200, SESSIONS.noTenant], [200, { ...SESSIONS.noTenant, user_id: "u2" }]],
    "GET /tenants": [[200, { items: [A], total: 1 }], [200, { items: [B], total: 1 }]],
    "GET /my-invitations": [200, EMPTY],
  });
  expect(await screen.findByRole("button", { name: "Kurum A" })).toBeInTheDocument();
  document.dispatchEvent(new Event("visibilitychange"));
  expect(await screen.findByRole("button", { name: "Kurum B" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Kurum A" })).not.toBeInTheDocument();
});
