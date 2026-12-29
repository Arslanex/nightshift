import { api, type Schemas } from "../../api/client";

export type Contact = Schemas["ContactOut"];
export const PAGE_SIZE = 20;

const path = (id: string) => `/contacts/${encodeURIComponent(id)}`;

export const listContacts = (offset: number) =>
  api<Schemas["ContactListOut"]>(`/contacts?limit=${PAGE_SIZE}&offset=${offset}`);
export const getContact = (id: string) => api<Contact>(path(id));
export const createContact = (body: Schemas["CreateContactIn"]) => api<Contact>("/contacts", { method: "POST", body });
export const updateContact = (id: string, body: Schemas["UpdateContactIn"]) =>
  api<Contact>(path(id), { method: "PUT", body });
export const archiveContact = (id: string, body: Schemas["VersionIn"]) =>
  api<Contact>(`${path(id)}/archive`, { method: "POST", body });
