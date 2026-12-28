import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp } from "../helpers";

async function submit() {
  await userEvent.type(await screen.findByLabelText("E-posta"), "ada@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Bağlantı gönder" }));
}

test("girişten gidilir; cevap adresin kayıtlı olduğunu söylemez", async () => {
  const calls = openApp("/contacts/x", null, { "POST /auth/forgot-password": [204] });
  await userEvent.click(await screen.findByRole("link", { name: "Parolamı unuttum" }));
  await submit();
  expect(await screen.findByRole("status")).toHaveTextContent("Bu adresle bir hesap varsa");
  expect(calls.at(-1)?.body).toEqual({ email: "ada@example.com" });
});

test.each([
  [422, "validation_error", "Geçerli bir e-posta"],
  [500, "internal_error", "Şu an gönderilemiyor"],
])("%i hatası alanın altında yazar", async (status, code, text) => {
  openApp("/forgot-password", null, { "POST /auth/forgot-password": [status, { code, message: "x" }] });
  await submit();
  expect(await screen.findByRole("alert")).toHaveTextContent(text);
});
