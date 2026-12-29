import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field } from "../../ui";
import { resetByLink } from "./api";

const MESSAGES: Record<string, string> = {
  validation_error: "En az 15 karakter yazın; yaygın bir parola olmasın.",
  reset_link_invalid: "Bağlantı geçersiz veya süresi dolmuş. Yeni bağlantı isteyin.",
};

export function ResetForm({ token, onDone }: { token: string; onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError("");
    try {
      await resetByLink({ token, password });
      onDone();
    } catch (reason) {
      setError(MESSAGES[reason instanceof ApiError ? reason.code : ""] ?? "Parola kaydedilemedi. Yeniden deneyin.");
      setSending(false);
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <Field label="Yeni parola" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} error={error} />
        <Button type="submit" disabled={sending}>
          Parolayı kaydet
        </Button>
      </form>
    </Card>
  );
}
