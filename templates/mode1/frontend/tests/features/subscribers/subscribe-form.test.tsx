import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { SubscribeForm } from "../../../src/features/subscribers/SubscribeForm";
import { mockApi } from "../../helpers";

test("e-posta gönderilir ve teşekkür gösterilir", async () => {
  const calls = mockApi({ "POST /subscribers": [204] });
  render(<SubscribeForm />);

  await userEvent.type(screen.getByLabelText("E-posta"), "ada@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Abone ol" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Teşekkürler");
  expect(calls[0].body).toEqual({ email: "ada@example.com" });
});

test("geçersiz adres alanın altında hata olarak gösterilir ve form kalır", async () => {
  mockApi({ "POST /subscribers": [422, { code: "validation_error", message: "x", fields: [{ field: "email", message: "x" }] }] });
  render(<SubscribeForm />);

  await userEvent.type(screen.getByLabelText("E-posta"), "ada");
  await userEvent.click(screen.getByRole("button", { name: "Abone ol" }));

  const input = await screen.findByLabelText("E-posta");
  expect(input).toHaveAttribute("aria-invalid", "true");
  expect(input).toHaveAccessibleDescription("Geçerli bir e-posta adresi yazın.");
  expect(screen.getByRole("alert")).toHaveTextContent("Geçerli bir e-posta adresi yazın.");
});
