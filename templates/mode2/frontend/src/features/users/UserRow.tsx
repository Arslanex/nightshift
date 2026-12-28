import { useState } from "react";

import { ApiError } from "../../api/client";
import { Button, ErrorState, Select } from "../../ui";
import { activateUser, deactivateUser, ROLES, setRole, type Role, type User } from "./api";
import { ResetPassword } from "./ResetPassword";

const MESSAGES: Record<string, string> = {
  last_admin: "Son etkin yönetici kaldırılamaz.",
  stale_record: "Bu kullanıcıyı az önce başkası değiştirdi. Sayfayı yenileyin.",
};

export function UserRow({ user, onChanged }: { user: User; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(change: () => Promise<User>) {
    setBusy(true);
    setError("");
    try {
      await change();
      onChanged();
    } catch (reason) {
      setError(MESSAGES[reason instanceof ApiError ? reason.code : ""] ?? "Değişiklik yapılamadı. Yeniden deneyin.");
    } finally {
      setBusy(false);
    }
  }

  const version = { version: user.version };
  return (
    <article aria-label={user.name}>
      <h2>{user.name}</h2>
      <p className="ui-muted">
        {user.email}
        {!user.active && " · devre dışı"}
      </p>
      <Select
        label="Rol"
        value={user.role}
        options={ROLES}
        disabled={busy}
        onChange={(event) => run(() => setRole(user.id, { ...version, role: event.target.value as Role }))}
      />
      <Button disabled={busy} onClick={() => run(() => (user.active ? deactivateUser : activateUser)(user.id, version))}>
        {user.active ? "Devre dışı bırak" : "Yeniden aç"}
      </Button>
      <ResetPassword user={user} onDone={onChanged} />
      {error && <ErrorState message={error} />}
    </article>
  );
}
