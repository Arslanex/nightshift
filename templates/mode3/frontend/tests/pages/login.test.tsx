import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp, SESSIONS } from "../helpers";

const EMPTY = { items: [], total: 0 };

async function submit() {
  await userEvent.type(await screen.findByLabelText("E-posta"), "ada@example.com");
  await userEvent.type(screen.getByLabelText("Parola"), " gizli ");
  await userEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
}

test("girmemiş kişi istediği adreste giriş formunu görür, girince o sayfaya geçer", async () => {
  const calls = openApp("/members", null, {
    "POST /auth/login": [200, SESSIONS.admin],
    "GET /members?limit=50&offset=0": [200, EMPTY],
    "GET /invitations": [200, EMPTY],
  });
  await submit();
  expect(await screen.findByRole("heading", { level: 1, name: "Üyeler" })).toBeInTheDocument();
  expect(calls.find((c) => c.key === "POST /auth/login")?.body).toEqual({ email: "ada@example.com", password: " gizli " });
});

test.each([
  [401, "login_invalid", "E-posta veya parola hatalı."],
  [429, "too_many_attempts", "15 dakika"],
])("giriş %i ile reddedilirse nedeni gösterilir ve form kalır", async (status, code, text) => {
  openApp("/", null, { "POST /auth/login": [status, { code, message: "x" }] });
  await submit();
  expect(await screen.findByRole("alert")).toHaveTextContent(text);
  expect(screen.getByRole("button", { name: "Giriş yap" })).toBeEnabled();
});

test("çalışırken oturum düşerse giriş sayfasına dönülür", async () => {
  openApp("/", "sales", { "GET /contacts?limit=20&offset=0": [401, { code: "session_invalid", message: "x" }] });
  expect(await screen.findByRole("button", { name: "Giriş yap" })).toBeInTheDocument();
});

test("sunucuya ulaşılamazsa giriş formu değil hata gösterilir", async () => {
  openApp("/", null, { "GET /auth/session": [500, { code: "internal_error", message: "x" }] });
  expect(await screen.findByRole("alert")).toHaveTextContent("Sunucuya ulaşılamadı");
});
