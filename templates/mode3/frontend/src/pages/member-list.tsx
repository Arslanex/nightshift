import { useState } from "react";

import { useData } from "../api/use-data";
import { useTenant } from "../features/auth/session";
import { cancelInvitation, listInvitations, listMembers, PAGE_SIZE, roleLabel } from "../features/members/api";
import { InviteForm } from "../features/members/InviteForm";
import { MemberRow } from "../features/members/MemberRow";
import { Button, EmptyState, ErrorState, LoadingState, PageHeader, Pager } from "../ui";

export function MemberListPage() {
  const { can_manage_members } = useTenant();
  if (!can_manage_members) return <ErrorState message="Bu sayfayı görme yetkiniz yok." />;
  return (
    <>
      <PageHeader title="Üyeler" />
      <Members />
      <Invitations />
    </>
  );
}

function Members() {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const members = useData(() => listMembers(offset), `members-${offset}-${revision}`);

  if (members.status === "loading") return <LoadingState />;
  if (members.status === "error") return <ErrorState message="Üyeler yüklenemedi. Sayfayı yenileyin." />;
  const { items, total } = members.data;
  return (
    <>
      {items.length === 0 && <EmptyState message="Üye yok." />}
      {items.map((member) => (
        <MemberRow
          key={member.id}
          member={member}
          others={items.filter((m) => m.id !== member.id)}
          onChanged={() => setRevision((n) => n + 1)}
        />
      ))}
      <Pager offset={offset} size={PAGE_SIZE} total={total} onMove={setOffset} />
    </>
  );
}

function Invitations() {
  const [revision, setRevision] = useState(0);
  const [failed, setFailed] = useState(false);
  const invitations = useData(listInvitations, `invitations-${revision}`);
  const reload = () => setRevision((n) => n + 1);

  async function onCancel(id: string) {
    setFailed(false);
    try {
      await cancelInvitation(id);
      reload();
    } catch {
      setFailed(true);
    }
  }

  return (
    <>
      <InviteForm onInvited={reload} />
      <h2>Bekleyen davetler</h2>
      {failed && <ErrorState message="Davet geri alınamadı. Sayfayı yenileyin." />}
      {invitations.status === "loading" && <LoadingState />}
      {invitations.status === "error" && <ErrorState message="Davetler yüklenemedi. Sayfayı yenileyin." />}
      {invitations.status === "ready" && invitations.data.total === 0 && <EmptyState message="Bekleyen davet yok." />}
      {invitations.status === "ready" && (
        <ul>
          {invitations.data.items.map((invitation) => (
            <li key={invitation.id}>
              {invitation.email} · {roleLabel(invitation.role)}{" "}
              <Button aria-label={`${invitation.email} davetini geri al`} onClick={() => onCancel(invitation.id)}>
                Geri al
              </Button>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
