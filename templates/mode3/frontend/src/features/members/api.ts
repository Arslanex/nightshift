import { api, type Schemas } from "../../api/client";

export type Member = Schemas["MemberOut"];
export type Role = Schemas["Role"];

export const ROLES: { value: Role; label: string }[] = [
  { value: "sales", label: "Satış" },
  { value: "manager", label: "Müdür" },
  { value: "admin", label: "Yönetici" },
];
export const roleLabel = (role: Role) => ROLES.find((r) => r.value === role)?.label ?? role;
export const PAGE_SIZE = 50;

const member = (id: string) => `/members/${encodeURIComponent(id)}`;

export const listMembers = (offset: number) =>
  api<Schemas["MemberListOut"]>(`/members?limit=${PAGE_SIZE}&offset=${offset}`);
/** Devralacak kişi başka sayfada olabilir; seçim için hepsi okunur. */
export async function listAllMembers(): Promise<Member[]> {
  const all: Member[] = [];
  for (;;) {
    const { items, total } = await api<Schemas["MemberListOut"]>(`/members?limit=100&offset=${all.length}`);
    all.push(...items);
    if (items.length === 0 || all.length >= total) return all;
  }
}
export const setRole = (id: string, body: Schemas["SetRoleIn"]) =>
  api<Member>(`${member(id)}/role`, { method: "POST", body });
export const removeMember = (id: string, body: Schemas["RemoveMemberIn"]) =>
  api<void>(`${member(id)}/remove`, { method: "POST", body });

export const listInvitations = () => api<Schemas["InvitationListOut"]>("/invitations");
export const invite = (body: Schemas["InviteMemberIn"]) =>
  api<Schemas["InvitationOut"]>("/invitations", { method: "POST", body });
export const cancelInvitation = (id: string) =>
  api<void>(`/invitations/${encodeURIComponent(id)}`, { method: "DELETE" });

export const listMyInvitations = () => api<Schemas["MyInvitationListOut"]>("/my-invitations");
export const acceptInvitation = (id: string) =>
  api<void>(`/my-invitations/${encodeURIComponent(id)}/accept`, { method: "POST" });
