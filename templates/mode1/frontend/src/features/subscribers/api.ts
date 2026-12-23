import { api, type Schemas } from "../../api/client";

export const subscribe = (body: Schemas["SubscribeIn"]) => api<void>("/subscribers", { method: "POST", body });
export const unsubscribe = (body: Schemas["UnsubscribeIn"]) =>
  api<void>("/subscribers/unsubscribe", { method: "POST", body });
