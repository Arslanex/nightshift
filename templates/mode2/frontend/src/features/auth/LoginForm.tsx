import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, ErrorState, Field } from "../../ui";
import { login, type Session } from "./api";

const MESSAGES: Record<string, string> = {
  login_invalid: "E-posta veya parola hatalı.",
  validation_error: "E-posta ve parolayı kontrol edin.",
  too_many_attempts: "Çok fazla deneme yapıldı. 15 dakika sonra yeniden deneyin.",
};

export function LoginForm({ onEnter }: { onEnter: (session: Session) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError("");
    try {
      onEnter(await login({ email, password }));
    } catch (reason) {
      const code = reason instanceof ApiError ? reason.code : "";
      setError(MESSAGES[code] ?? "Şu an giriş yapılamıyor. Biraz sonra yeniden deneyin.");
      setSending(false);
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        {error && <ErrorState message={error} />}
        <Field label="E-posta" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field label="Parola" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <Button type="submit" disabled={sending}>
          Giriş yap
        </Button>
      </form>
    </Card>
  );
}
