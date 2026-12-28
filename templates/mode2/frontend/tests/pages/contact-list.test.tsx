import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp } from "../helpers";

const LIST = "GET /contacts?limit=20&offset=0";
const ada = { id: "c1", name: "Ada", email: null, owner_id: "u1", archived_at: null, version: 1 };

test("boş, sonra eklenen kişi listede görünür", async () => {
  const calls = openApp("/", "sales", {
    [LIST]: [[200, { items: [], total: 0 }], [200, { items: [ada], total: 1 }]],
    "POST /contacts": [201, ada],
  });
  expect(await screen.findByText("Henüz kişi yok.")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Ad"), "Ada");
  await userEvent.click(screen.getByRole("button", { name: "Kişi ekle" }));
  expect(await screen.findByRole("link", { name: "Ada" })).toHaveAttribute("href", "/contacts/c1");
  expect(calls.find((c) => c.key === "POST /contacts")?.body).toEqual({ name: "Ada", email: null });
  expect(screen.getByLabelText("Ad")).toHaveValue("");
});

test("ikinci sayfaya geçilir", async () => {
  openApp("/", "sales", {
    [LIST]: [200, { items: [ada], total: 21 }],
    "GET /contacts?limit=20&offset=20": [200, { items: [{ ...ada, id: "c2", name: "Zeynep" }], total: 21 }],
  });
  await userEvent.click(await screen.findByRole("button", { name: "Sonraki" }));
  expect(await screen.findByRole("link", { name: "Zeynep" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sonraki" })).toBeDisabled();
});

test("hata: liste yüklenemezse söyler", async () => {
  openApp("/", "sales", { [LIST]: [500, { code: "internal_error", message: "x" }] });
  expect(await screen.findByRole("alert")).toHaveTextContent("Kişiler yüklenemedi");
});

test("geçersiz e-posta alanın altında gösterilir, yazılan ad kalır", async () => {
  openApp("/", "sales", {
    [LIST]: [200, { items: [], total: 0 }],
    "POST /contacts": [422, { code: "validation_error", message: "x", fields: [{ field: "email", message: "x" }] }],
  });
  await userEvent.type(await screen.findByLabelText("Ad"), "Ada");
  await userEvent.type(screen.getByLabelText("E-posta"), "ada");
  await userEvent.click(screen.getByRole("button", { name: "Kişi ekle" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Geçerli bir e-posta");
  expect(screen.getByLabelText("Ad")).toHaveValue("Ada");
});
