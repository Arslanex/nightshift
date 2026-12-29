import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp, SESSIONS } from "../helpers";

const LIST = "GET /members?limit=50&offset=0";
const ALL = "GET /members?limit=100&offset=0";
const EMPTY = { items: [], total: 0 };
const ada = { id: "m1", user_id: "u1", email: "ada@example.com", name: "Ada", role: "sales", version: 3 };
const bob = { id: "m2", user_id: "u2", email: "bob@example.com", name: "Bob", role: "admin", version: 1 };

test("yetkisi olmayan menüde bağlantıyı görmez, adresi yazarsa çağrı yapılmaz", async () => {
  const calls = openApp("/members", "sales");
  expect(await screen.findByRole("alert")).toHaveTextContent("yetkiniz yok");
  expect(screen.queryByRole("link", { name: "Üyeler" })).not.toBeInTheDocument();
  expect(calls.map((c) => c.key)).toEqual(["GET /auth/session"]);
});

test("rol değişir ve liste yenilenir", async () => {
  const calls = openApp("/members", "admin", {
    [LIST]: [200, { items: [ada], total: 1 }],
    "GET /invitations": [200, EMPTY],
    "POST /members/m1/role": [200, { ...ada, role: "manager", version: 4 }],
  });
  const row = within(await screen.findByRole("article", { name: "Ada" }));
  await userEvent.selectOptions(row.getByLabelText("Rol"), "manager");
  expect(await screen.findByRole("article", { name: "Ada" })).toBeInTheDocument();
  expect(calls.find((c) => c.key === "POST /members/m1/role")?.body).toEqual({ role: "manager", version: 3 });
  expect(calls.filter((c) => c.key === LIST)).toHaveLength(2);
});

test("kişisi olan üye devralan seçilince çıkarılır", async () => {
  const calls = openApp("/members", "admin", {
    [LIST]: [[200, { items: [ada, bob], total: 2 }], [200, { items: [bob], total: 1 }]],
    [ALL]: [200, { items: [ada, bob], total: 2 }],
    "GET /invitations": [200, EMPTY],
    "POST /members/m1/remove": [[409, { code: "successor_required", message: "x" }], [204]],
  });
  const row = within(await screen.findByRole("article", { name: "Ada" }));
  await userEvent.click(row.getByRole("button", { name: "Kurumdan çıkar" }));
  await userEvent.click(await row.findByRole("button", { name: "Çıkarmayı onayla" }));
  expect(await row.findByRole("alert")).toHaveTextContent("Devralacak üyeyi seçin");
  await userEvent.selectOptions(row.getByLabelText("Kişilerini devralacak üye"), "Bob (bob@example.com)");
  await userEvent.click(row.getByRole("button", { name: "Çıkarmayı onayla" }));
  await screen.findByRole("article", { name: "Bob" });
  expect(screen.queryByRole("article", { name: "Ada" })).not.toBeInTheDocument();
  const bodies = calls.filter((c) => c.key === "POST /members/m1/remove").map((c) => c.body);
  expect(bodies).toEqual([{ version: 3, successor_id: null }, { version: 3, successor_id: "m2" }]);
});

test("davet gönderilir, bekleyenlerde görünür ve geri alınır", async () => {
  const pending = { id: "i1", email: "yeni@example.com", role: "manager" };
  const calls = openApp("/members", "admin", {
    [LIST]: [200, { items: [bob], total: 1 }],
    "GET /invitations": [[200, EMPTY], [200, { items: [pending], total: 1 }], [200, EMPTY]],
    "POST /invitations": [201, pending],
    "DELETE /invitations/i1": [204],
  });
  expect(await screen.findByText("Bekleyen davet yok.")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("E-posta"), "yeni@example.com");
  await userEvent.selectOptions(screen.getByLabelText("Davet edilen rol"), "manager");
  await userEvent.click(screen.getByRole("button", { name: "Davet gönder" }));
  await userEvent.click(await screen.findByRole("button", { name: "yeni@example.com davetini geri al" }));
  expect(await screen.findByText("Bekleyen davet yok.")).toBeInTheDocument();
  expect(calls.find((c) => c.key === "POST /invitations")?.body).toEqual({ email: "yeni@example.com", role: "manager" });
});

test("hata: üyeler ve davetler yüklenemezse söyler, reddedilen davetin nedeni yazar", async () => {
  openApp("/members", "admin", {
    [LIST]: [500, { code: "internal_error", message: "x" }],
    "GET /invitations": [500, { code: "internal_error", message: "x" }],
    "POST /invitations": [409, { code: "already_member", message: "x" }],
  });
  expect(await screen.findByText("Üyeler yüklenemedi. Sayfayı yenileyin.")).toBeInTheDocument();
  expect(await screen.findByText("Davetler yüklenemedi. Sayfayı yenileyin.")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("E-posta"), "bob@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Davet gönder" }));
  expect(await screen.findByText("Bu kişi zaten üye.")).toBeInTheDocument();
});

test("sayfada tek kalan üyenin kişileri başka sayfadaki üyeye devredilir", async () => {
  openApp("/members", "admin", {
    [LIST]: [200, { items: [ada], total: 101 }],
    [ALL]: [200, { items: Array.from({ length: 100 }, (_, i) => ({ ...ada, id: `x${i}`, name: `Üye ${i}` })), total: 101 }],
    "GET /members?limit=100&offset=100": [200, { items: [bob], total: 101 }],
    "GET /invitations": [200, EMPTY],
  });
  const row = within(await screen.findByRole("article", { name: "Ada" }));
  await userEvent.click(row.getByRole("button", { name: "Kurumdan çıkar" }));
  expect(await row.findByRole("option", { name: "Bob (bob@example.com)" })).toBeInTheDocument();
});

test("yetki alınmışsa menü de yenilenir", async () => {
  openApp("/members", "admin", {
    "GET /auth/session": [[200, SESSIONS.admin], [200, SESSIONS.sales]],
    [LIST]: [403, { code: "forbidden", message: "x" }],
    "GET /invitations": [403, { code: "forbidden", message: "x" }],
  });
  expect(await screen.findByText("Bu sayfayı görme yetkiniz yok.")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Üyeler" })).not.toBeInTheDocument();
});
