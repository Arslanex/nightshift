import { api, type Schemas } from "../../api/client";

export type Session = Schemas["SessionOut"];

export const getSession = () => api<Session>("/auth/session");
export const login = (body: Schemas["LoginIn"]) => api<Session>("/auth/login", { method: "POST", body });
export const logout = () => api<void>("/auth/logout", { method: "POST" });
export const changePassword = (body: Schemas["ChangePasswordIn"]) =>
  api<void>("/auth/password", { method: "POST", body });
