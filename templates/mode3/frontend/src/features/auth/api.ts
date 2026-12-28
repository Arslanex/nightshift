import { api, type Schemas } from "../../api/client";

export type Session = Schemas["SessionOut"];

export const getSession = () => api<Session>("/auth/session");
export const login = (body: Schemas["LoginIn"]) => api<Session>("/auth/login", { method: "POST", body });
export const logout = () => api<void>("/auth/logout", { method: "POST" });
export const changePassword = (body: Schemas["ChangePasswordIn"]) =>
  api<void>("/auth/password", { method: "POST", body });
export const forgotPassword = (body: Schemas["EmailIn"]) =>
  api<void>("/auth/forgot-password", { method: "POST", body });
export const register = (body: Schemas["EmailIn"]) => api<void>("/auth/register", { method: "POST", body });
export const completeSignup = (body: Schemas["CompleteSignupIn"]) =>
  api<Session>("/auth/signup", { method: "POST", body });
export const switchTenant = (body: Schemas["SwitchTenantIn"]) =>
  api<Session>("/auth/switch-tenant", { method: "POST", body });
export const resetByLink = (body: Schemas["ResetByLinkIn"]) => api<void>("/auth/reset-password", { method: "POST", body });
