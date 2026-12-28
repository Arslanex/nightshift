import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp } from "../helpers";

const LIST = "GET /users?limit=50&offset=0";
const ada = { id: "u1", email: "ada@example.com", name: "Ada", role: "sales", active: true, version: 3 };

test("yetkisi olmayan menüde bağlantıyı görmez, adresi yazarsa çağrı yapılmaz", async () => {
  const calls = openApp("/users", "sales");
  expect(await screen.findByRole("alert")).toHaveTextContent("yetkiniz yok");
  expect(screen.queryByRole("link", { name: "Kullanıcılar" })).not.toBeInTheDocument();
  expect(calls.map((c) => c.key)).toEqual(["GET /auth/session"]);
});

test("rol değişir ve liste yenilenir", async () => {
  const calls = openApp("/users", "admin", {
    [LIST]: [[200, { items: [ada], total: 1 }], [200, { items: [{ ...ada, role: "manager", version: 4 }], total: 1 }]],
    "POST /users/u1/role": [200, { ...ada, role: "manager", version: 4 }],
  });
  const row = within(await screen.findByRole("article", { name: "Ada" }));
  await userEvent.selectOptions(row.getByLabelText("Rol"), "manager");
  expect(await screen.findByRole("article", { name: "Ada" })).toBeInTheDocument();
  expect(calls.find((c) => c.key === "POST /users/u1/role")?.body).toEqual({ role: "manager", version: 3 });
  expect(calls.filter((c) => c.key === LIST)).toHaveLength(2);
});

test("son yönetici kaldırılamazsa nedeni satırda yazar", async () => {
  openApp("/users", "admin", {
    [LIST]: [200, { items: [ada], total: 1 }],
    "POST /users/u1/deactivate": [409, { code: "last_admin", message: "x" }],
  });
  await userEvent.click(await screen.findByRole("button", { name: "Devre dışı bırak" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Son etkin yönetici");
});

test("kayıtlı adresle kullanıcı açılamaz", async () => {
  openApp("/users", "admin", {
    [LIST]: [200, { items: [], total: 0 }],
    "POST /users": [409, { code: "email_taken", message: "x" }],
  });
  await userEvent.type(await screen.findByLabelText("E-posta"), "ada@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Kullanıcı aç" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Bu e-posta kayıtlı.");
});

test("hata: liste yüklenemezse söyler", async () => {
  openApp("/users", "admin", { [LIST]: [500, { code: "internal_error", message: "x" }] });
  expect(await screen.findByRole("alert")).toHaveTextContent("Kullanıcılar yüklenemedi");
});

test("yönetici yeni parola verir; kısa parola alanında söylenir", async () => {
  const calls = openApp("/users", "admin", {
    [LIST]: [200, { items: [ada], total: 1 }],
    "POST /users/u1/password": [[422, { code: "validation_error", message: "x", fields: [] }], [200, { ...ada, version: 4 }]],
  });
  await userEvent.click(await screen.findByRole("button", { name: "Yeni parola ver" }));
  const row = within(screen.getByRole("article", { name: "Ada" }));
  await userEvent.type(row.getByLabelText("Yeni parola"), "kisa");
  await userEvent.click(row.getByRole("button", { name: "Parolayı kaydet" }));
  expect(await row.findByRole("alert")).toHaveTextContent("En az 15 karakter");
  await userEvent.type(row.getByLabelText("Yeni parola"), "-artik-uzun");
  await userEvent.click(row.getByRole("button", { name: "Parolayı kaydet" }));
  expect(await screen.findByRole("button", { name: "Yeni parola ver" })).toBeInTheDocument();
  expect(calls.at(-2)).toMatchObject({ key: "POST /users/u1/password", body: { version: 3, password: "kisa-artik-uzun" } });
});
