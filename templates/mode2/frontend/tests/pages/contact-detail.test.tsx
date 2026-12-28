import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { openApp } from "../helpers";

const ada = { id: "c1", name: "Ada", email: "ada@example.com", owner_id: "u1", archived_at: null, version: 1 };

test("art arda iki kayıt her seferinde son sürümü gönderir", async () => {
  const calls = openApp("/contacts/c1", "sales", {
    "GET /contacts/c1": [200, ada],
    "PUT /contacts/c1": [[200, { ...ada, version: 2 }], [200, { ...ada, version: 3 }]],
  });
  const save = await screen.findByRole("button", { name: "Kaydet" });
  await userEvent.click(save);
  expect(await screen.findByText("Kaydedildi.")).toBeInTheDocument();
  await userEvent.click(save);
  await screen.findByText("Kaydedildi.");
  const puts = calls.filter((c) => c.key === "PUT /contacts/c1").map((c) => c.body);
  expect(puts).toEqual([1, 2].map((version) => ({ name: "Ada", email: "ada@example.com", version })));
});

test("başkası değiştirdiyse söyler ve yazılanı silmez", async () => {
  openApp("/contacts/c1", "sales", {
    "GET /contacts/c1": [200, ada],
    "PUT /contacts/c1": [409, { code: "stale_record", message: "x" }],
  });
  await userEvent.type(await screen.findByLabelText("Ad"), " Hanım");
  await userEvent.click(screen.getByRole("button", { name: "Kaydet" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("başkası değiştirdi");
  expect(screen.getByLabelText("Ad")).toHaveValue("Ada Hanım");
});

test("arşivle düğmesi yalnız yetkisi olana görünür", async () => {
  openApp("/contacts/c1", "sales", { "GET /contacts/c1": [200, ada] });
  await screen.findByRole("button", { name: "Kaydet" });
  expect(screen.queryByRole("button", { name: "Arşivle" })).not.toBeInTheDocument();
});

test("arşivleyince listeye dönülür", async () => {
  openApp("/contacts/c1", "admin", {
    "GET /contacts/c1": [200, ada],
    "POST /contacts/c1/archive": [200, { ...ada, version: 2, archived_at: "2026-01-05T09:00:00Z" }],
    "GET /contacts?limit=20&offset=0": [200, { items: [], total: 0 }],
  });
  await userEvent.click(await screen.findByRole("button", { name: "Arşivle" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Kişiler" })).toBeInTheDocument();
});

test("bulunamayan kişi 'yok' durumunu ve dönüş bağlantısını gösterir", async () => {
  openApp("/contacts/yok", "sales", { "GET /contacts/yok": [404, { code: "contact_not_found", message: "x" }] });
  expect(await screen.findByRole("alert")).toHaveTextContent("Bu kişi yok.");
  expect(screen.getByRole("link", { name: "Kişilere dön" })).toHaveAttribute("href", "/");
});
