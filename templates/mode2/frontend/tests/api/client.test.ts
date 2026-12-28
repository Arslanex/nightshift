import { expect, test, vi } from "vitest";

import { api, sessionLost } from "../../src/api/client";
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
