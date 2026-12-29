import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field, Select } from "../../ui";
import { invite, ROLES, type Role } from "./api";

const MESSAGES: Record<string, string> = {
  validation_error: "Geçerli bir e-posta yazın.",
  already_member: "Bu kişi zaten üye.",
  invitation_pending: "Bu adrese gönderilmiş bir davet bekliyor.",
};

export function InviteForm({ onInvited }: { onInvited: () => void }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("sales");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError("");
    try {
      await invite({ email, role });
      setEmail("");
      onInvited();
    } catch (reason) {
      setError(MESSAGES[reason instanceof ApiError ? reason.code : ""] ?? "Davet gönderilemedi. Yeniden deneyin.");
    } finally {
      setSending(false);
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <h2>Üye davet et</h2>
        <Field label="E-posta" type="email" autoComplete="off" required value={email} onChange={(e) => setEmail(e.target.value)} error={error} />
        <Select label="Davet edilen rol" value={role} options={ROLES} onChange={(e) => setRole(e.target.value as Role)} />
        <Button type="submit" disabled={sending}>
          Davet gönder
        </Button>
      </form>
    </Card>
  );
}
