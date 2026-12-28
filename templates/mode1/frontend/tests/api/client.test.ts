import { expect, test, vi } from "vitest";

import { api } from "../../src/api/client";

test("başlığa sığmayan editör anahtarı istek atılmadan 401 sayılır", async () => {
  const fetch = vi.spyOn(globalThis, "fetch");
  await expect(api("/issues", { editorKey: "gizliş" })).rejects.toMatchObject({ status: 401, code: "editor_token_invalid" });
  expect(fetch).not.toHaveBeenCalled();
});

test("geçerli anahtar Authorization başlığında gider", async () => {
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 204 }));
  await api("/issues", { editorKey: "anahtar-1" });
  expect(fetch.mock.calls[0][1]?.headers).toEqual({ Authorization: "Bearer anahtar-1" });
});
