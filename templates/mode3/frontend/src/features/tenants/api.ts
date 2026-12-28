import { api, type Schemas } from "../../api/client";

export type TenantItem = Schemas["TenantOut"];

export const listTenants = () => api<Schemas["TenantListOut"]>("/tenants");
export const createTenant = (body: Schemas["CreateTenantIn"]) => api<TenantItem>("/tenants", { method: "POST", body });
