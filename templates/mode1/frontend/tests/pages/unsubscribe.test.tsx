import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { UnsubscribePage } from "../../src/pages/unsubscribe";
import { mockApi, renderAt } from "../helpers";

test("çıkış sayfa açılınca değil, onaylanınca yapılır", async () => {
  const calls = mockApi({ "POST /subscribers/unsubscribe": [204] });
  renderAt("/unsubscribe?token=abc", "/unsubscribe", <UnsubscribePage />);
  expect(calls).toHaveLength(0);

  await userEvent.click(screen.getByRole("button", { name: "Abonelikten çık" }));
  expect(await screen.findByText(/Abonelikten çıktınız/)).toBeInTheDocument();
  expect(calls[0].body).toEqual({ token: "abc" });
});

test("geçersiz bağlantı uyarı gösterir", async () => {
  mockApi({ "POST /subscribers/unsubscribe": [404, { code: "unsubscribe_token_invalid", message: "x" }] });
  renderAt("/unsubscribe?token=abc", "/unsubscribe", <UnsubscribePage />);
  await userEvent.click(screen.getByRole("button", { name: "Abonelikten çık" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("geçersiz");
});

test("belirteçsiz bağlantı hiçbir çağrı yapmadan uyarı gösterir", () => {
  const calls = mockApi({});
  renderAt("/unsubscribe", "/unsubscribe", <UnsubscribePage />);
  expect(screen.getByRole("alert")).toBeInTheDocument();
  expect(calls).toHaveLength(0);
});
