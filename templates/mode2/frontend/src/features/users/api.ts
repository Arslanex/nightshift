import { api, type Schemas } from "../../api/client";

export type User = Schemas["UserOut"];
export type Role = Schemas["Role"];

export const ROLES: { value: Role; label: string }[] = [
  { value: "sales", label: "Satış" },
  { value: "manager", label: "Müdür" },
  { value: "admin", label: "Yönetici" },
];
export const PAGE_SIZE = 50;

const act = (id: string, action: string, body: unknown) =>
  api<User>(`/users/${encodeURIComponent(id)}/${action}`, { method: "POST", body });

export const listUsers = (offset: number) => api<Schemas["UserListOut"]>(`/users?limit=${PAGE_SIZE}&offset=${offset}`);
export const createUser = (body: Schemas["CreateUserIn"]) => api<User>("/users", { method: "POST", body });
export const setRole = (id: string, body: Schemas["SetRoleIn"]) => act(id, "role", body);
export const resetPassword = (id: string, body: Schemas["ResetPasswordIn"]) => act(id, "password", body);
export const deactivateUser = (id: string, body: Schemas["VersionIn"]) => act(id, "deactivate", body);
export const activateUser = (id: string, body: Schemas["VersionIn"]) => act(id, "activate", body);
