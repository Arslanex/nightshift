import { useState } from "react";

import { useData } from "../api/use-data";
import { useSession } from "../features/auth/session";
import { listUsers, PAGE_SIZE } from "../features/users/api";
import { UserForm } from "../features/users/UserForm";
import { UserRow } from "../features/users/UserRow";
import { EmptyState, ErrorState, LoadingState, PageHeader, Pager } from "../ui";

export function UserListPage() {
  const { can_manage_users } = useSession();
  if (!can_manage_users) return <ErrorState message="Bu sayfayı görme yetkiniz yok." />;
  return <Users />;
}

function Users() {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const users = useData(() => listUsers(offset), `users-${offset}-${revision}`);
  const reload = () => setRevision((n) => n + 1);

  return (
    <>
      <PageHeader title="Kullanıcılar" />
      {users.status === "loading" && <LoadingState />}
      {users.status === "error" && <ErrorState message="Kullanıcılar yüklenemedi. Sayfayı yenileyin." />}
      {users.status === "ready" && users.data.items.length === 0 && <EmptyState message="Kullanıcı yok." />}
      {users.status === "ready" && (
        <>
          {users.data.items.map((user) => (
            <UserRow key={user.id} user={user} onChanged={reload} />
          ))}
          <Pager offset={offset} size={PAGE_SIZE} total={users.data.total} onMove={setOffset} />
        </>
      )}
      <UserForm onCreated={reload} />
    </>
  );
}
