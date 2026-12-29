import { useState } from "react";

import { logout } from "../features/auth/api";
import { PasswordForm } from "../features/auth/PasswordForm";
import { useAuth, useSession } from "../features/auth/session";
import { Button, ErrorState, PageHeader } from "../ui";

export function AccountPage() {
  const session = useSession();
  const { leave } = useAuth();
  const [failed, setFailed] = useState(false);

  async function onLogout() {
    setFailed(false);
    try {
      await logout();
      leave();
    } catch {
      setFailed(true); // oturum hâlâ açık; kullanıcı çıktığını sanmasın
    }
  }

  return (
    <>
      <PageHeader title={session.name} lead={session.email} />
      <PasswordForm />
      {failed && <ErrorState message="Çıkış yapılamadı; oturumunuz hâlâ açık. Yeniden deneyin." />}
      <Button onClick={onLogout}>Çıkış yap</Button>
    </>
  );
}
