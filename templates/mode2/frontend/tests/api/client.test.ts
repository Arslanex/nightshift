import { expect, test, vi } from "vitest";

import { actAs, api, sessionChanged, sessionLost } from "../../src/api/client";
import { mockApi } from "../helpers";

test("yalnız oturum düşünce haber verilir; hatalı giriş oturum kaybı sayılmaz", async () => {
  const lost = vi.fn();
  sessionLost.addEventListener("lost", lost);
  mockApi({ "GET /a": [401, { code: "login_invalid", message: "x" }], "GET /b": [401, { code: "session_invalid", message: "x" }] });
  await expect(api("/a")).rejects.toMatchObject({ status: 401 });
  expect(lost).not.toHaveBeenCalled();
  await expect(api("/b")).rejects.toMatchObject({ status: 401 });
  expect(lost).toHaveBeenCalledOnce();
  sessionLost.removeEventListener("lost", lost);
});

test("istek ekranda kimin göründüğünü söyler; oturum değişmişse haber verilir", async () => {
  const changed = vi.fn();
  sessionChanged.addEventListener("changed", changed);
  const fetch = vi.fn(async () => new Response(JSON.stringify({ code: "session_changed", message: "x" }), { status: 409 }));
  vi.stubGlobal("fetch", fetch);
  actAs("u1");
  await expect(api("/a", { method: "POST", body: {} })).rejects.toMatchObject({ code: "session_changed" });
  expect(fetch).toHaveBeenCalledWith("/api/a", expect.objectContaining({ headers: { "Content-Type": "application/json", "X-Acting-As": "u1" } }));
  expect(changed).toHaveBeenCalledOnce();
  actAs(undefined);
  sessionChanged.removeEventListener("changed", changed);
});
