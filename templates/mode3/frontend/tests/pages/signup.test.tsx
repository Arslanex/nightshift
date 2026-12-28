import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp, SESSIONS } from "../helpers";

const EMPTY = { items: [], total: 0 };

async function submit(password = "uzun-bir-parola") {
  await userEvent.type(await screen.findByLabelText("Adınız"), "Ada");
  await userEvent.type(screen.getByLabelText("Parola"), password);
  await userEvent.click(screen.getByRole("button", { name: "Hesabı aç" }));
}

test("girişten gidilir, adrese bağlantı istenir", async () => {
  const calls = openApp("/", null, { "POST /auth/register": [204] });
  await userEvent.click(await screen.findByRole("link", { name: "Hesap aç" }));
  await userEvent.type(screen.getByLabelText("E-posta"), "ada@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Bağlantı gönder" }));
  expect(await screen.findByRole("status")).toHaveTextContent("e-postanıza gelir");
  expect(calls.at(-1)?.body).toEqual({ email: "ada@example.com" });
});

test("bağlantıyla hesap açılır ve kurum seçimine gelinir", async () => {
  const calls = openApp("/signup#abc", null, {
    "POST /auth/signup": [201, SESSIONS.noTenant],
    "GET /tenants": [200, EMPTY],
    "GET /my-invitations": [200, EMPTY],
  });
  await submit();
  expect(await screen.findByRole("heading", { level: 1, name: "Kurumlar" })).toBeInTheDocument();
  expect(calls.find((c) => c.key === "POST /auth/signup")?.body).toEqual({ token: "abc", name: "Ada", password: "uzun-bir-parola" });
});

test.each([
  ["link_invalid", [], "Yeni bağlantı isteyin"],
  ["validation_error", [{ field: "password", message: "x" }], "En az 15 karakter"],
])("%s gösterilir", async (code, fields, text) => {
  openApp("/signup#abc", null, { "POST /auth/signup": [422, { code, message: "x", fields }] });
  await submit("kisa");
  expect(await screen.findByRole("alert")).toHaveTextContent(text);
});
