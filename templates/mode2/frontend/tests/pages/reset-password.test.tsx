import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp } from "../helpers";

async function submit() {
  await userEvent.type(await screen.findByLabelText("Yeni parola"), "uzun-bir-parola");
  await userEvent.click(screen.getByRole("button", { name: "Parolayı kaydet" }));
}

test("bağlantıdaki belirteçle parola değişir; açık oturum da kapanır", async () => {
  const calls = openApp("/reset-password#abc", "sales", { "POST /auth/reset-password": [204] });
  await submit();
  expect(await screen.findByRole("status")).toHaveTextContent("Parolanız değişti");
  expect(calls.at(-1)?.body).toEqual({ token: "abc", password: "uzun-bir-parola" });
  await userEvent.click(screen.getByRole("link", { name: "Girişe dön" }));
  expect(await screen.findByRole("button", { name: "Giriş yap" })).toBeInTheDocument();
});

test("geçersiz bağlantı söylenir", async () => {
  openApp("/reset-password#abc", null, { "POST /auth/reset-password": [422, { code: "reset_link_invalid", message: "x" }] });
  await submit();
  expect(await screen.findByRole("alert")).toHaveTextContent("Yeni bağlantı isteyin");
});

test("belirteçsiz adres form göstermez", async () => {
  openApp("/reset-password", null);
  expect(await screen.findByRole("alert")).toHaveTextContent("Bağlantı eksik");
  expect(screen.getByRole("link", { name: "Yeni bağlantı iste" })).toHaveAttribute("href", "/forgot-password");
});
