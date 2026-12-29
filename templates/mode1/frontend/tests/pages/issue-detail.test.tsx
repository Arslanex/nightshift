import { screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { IssueDetailPage } from "../../src/pages/issue-detail";
import { mockApi, renderAt } from "../helpers";

test("dolu: bülten başlığı ve paragrafları gösterilir", async () => {
  mockApi({
    "GET /issues/a1": [200, { id: "a1", title: "İlk sayı", body: "Bir.\n\nİki.", status: "published", published_at: "2026-01-05T09:00:00Z" }],
  });
  renderAt("/issues/a1", "/issues/:id", <IssueDetailPage />);

  expect(await screen.findByRole("heading", { level: 1, name: "İlk sayı" })).toBeInTheDocument();
  expect(screen.getByText("Bir.")).toBeInTheDocument();
  expect(screen.getByText("İki.")).toBeInTheDocument();
});

test("bulunamayan bülten 'yok' durumunu ve dönüş bağlantısını gösterir", async () => {
  mockApi({ "GET /issues/yok": [404, { code: "issue_not_found", message: "Bülten bulunamadı." }] });
  renderAt("/issues/yok", "/issues/:id", <IssueDetailPage />);

  expect(await screen.findByRole("alert")).toHaveTextContent("Bu bülten yok.");
  expect(screen.getByRole("link", { name: "Bültenlere dön" })).toHaveAttribute("href", "/");
});
