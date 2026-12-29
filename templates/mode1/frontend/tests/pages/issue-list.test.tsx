import { screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import { IssueListPage } from "../../src/pages/issue-list";
import { mockApi, renderAt } from "../helpers";

const issue = { id: "a1", title: "İlk sayı", body: "Gövde", status: "published", published_at: "2026-01-05T09:00:00Z" };

test("dolu: bültenler başlığı ve tarihiyle listelenir", async () => {
  mockApi({ "GET /issues": [200, { items: [issue] }] });
  renderAt("/", "/", <IssueListPage />);

  expect(screen.getByRole("status")).toHaveTextContent("Yükleniyor");
  const link = await screen.findByRole("link", { name: "İlk sayı" });
  expect(link).toHaveAttribute("href", "/issues/a1");
  expect(screen.getByText("5 Ocak 2026")).toBeInTheDocument();
});

test("boş: yayınlanmış bülten yoksa bunu söyler", async () => {
  mockApi({ "GET /issues": [200, { items: [] }] });
  renderAt("/", "/", <IssueListPage />);
  expect(await screen.findByText("Henüz yayınlanmış bülten yok.")).toBeInTheDocument();
});

test("hata: liste yüklenemezse uyarı gösterir", async () => {
  mockApi({ "GET /issues": [500, { code: "internal_error", message: "x" }] });
  renderAt("/", "/", <IssueListPage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Bültenler yüklenemedi");
});

test("hata: sunucuya ulaşılamazsa da uyarı gösterir", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("ağ yok")));
  renderAt("/", "/", <IssueListPage />);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
});
