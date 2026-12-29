import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Field } from "../../ui";
import { resetPassword, type User } from "./api";

const MESSAGES: Record<string, string> = {
  validation_error: "En az 15 karakter yazın; yaygın bir parola olmasın.",
  stale_record: "Bu kullanıcıyı az önce başkası değiştirdi. Sayfayı yenileyin.",
};

// Parolasını unutan kullanıcıya yeni parola. Kişinin açık oturumları kapanır.
export function ResetPassword({ user, onDone }: { user: User; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  function close() {
    setOpen(false);
    setPassword("");
    setError("");
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError("");
    try {
      await resetPassword(user.id, { version: user.version, password });
      close();
      onDone();
    } catch (reason) {
      setError(MESSAGES[reason instanceof ApiError ? reason.code : ""] ?? "Parola verilemedi. Yeniden deneyin.");
    } finally {
      setSending(false);
    }
  }

  if (!open) return <Button onClick={() => setOpen(true)}>Yeni parola ver</Button>;
  return (
    <form onSubmit={onSubmit} noValidate>
      <Field label="Yeni parola" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} error={error} />
      <Button type="submit" disabled={sending}>
        Parolayı kaydet
      </Button>
      <Button type="button" onClick={close}>
        Vazgeç
      </Button>
    </form>
  );
}
