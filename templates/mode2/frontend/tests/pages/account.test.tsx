import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp } from "../helpers";

async function change(next: string) {
  await userEvent.type(await screen.findByLabelText("Şu anki parola"), "eski-parolam");
  await userEvent.type(screen.getByLabelText("Yeni parola"), next);
  await userEvent.click(screen.getByRole("button", { name: "Parolayı değiştir" }));
}

test("parola değişir ve söylenir", async () => {
  const calls = openApp("/account", "sales", { "POST /auth/password": [204] });
  await change("yepyeni-bir-parola");
  expect(await screen.findByText(/Parolanız değişti/)).toBeInTheDocument();
  expect(calls[1].body).toEqual({ current_password: "eski-parolam", new_password: "yepyeni-bir-parola" });
});

test("kısa parola gönderilmez, yanlış parola kendi alanında yazar", async () => {
  const calls = openApp("/account", "sales", { "POST /auth/password": [422, { code: "password_wrong", message: "x" }] });
  await change("kisa");
  expect(screen.getByRole("alert")).toHaveTextContent("En az 12 karakter");
  expect(calls).toHaveLength(1);
  await userEvent.type(screen.getByLabelText("Yeni parola"), "-ama-artik-uzun");
  await userEvent.click(screen.getByRole("button", { name: "Parolayı değiştir" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Şu anki parola hatalı.");
});

test("çıkış yapılınca giriş sayfası gelir", async () => {
  openApp("/account", "sales", { "POST /auth/logout": [204] });
  await userEvent.click(await screen.findByRole("button", { name: "Çıkış yap" }));
  expect(await screen.findByRole("button", { name: "Giriş yap" })).toBeInTheDocument();
});

test("çıkış başarısızsa oturumun açık kaldığı söylenir", async () => {
  openApp("/account", "sales", { "POST /auth/logout": [500, { code: "internal_error", message: "x" }] });
  await userEvent.click(await screen.findByRole("button", { name: "Çıkış yap" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("oturumunuz hâlâ açık");
});
