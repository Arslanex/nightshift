import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, ErrorState, Field } from "../../ui";
import { completeSignup, type Session } from "./api";

type Errors = { name?: string; password?: string; form?: string };

export function SignupForm({ token, onEnter }: { token: string; onEnter: (session: Session) => void }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [sending, setSending] = useState(false);
  const [errors, setErrors] = useState<Errors>({});

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setErrors({});
    try {
      onEnter(await completeSignup({ token, name, password }));
    } catch (reason) {
      setErrors(toErrors(reason));
      setSending(false);
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        {errors.form && <ErrorState message={errors.form} />}
        <Field label="Adınız" autoComplete="name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />
        <Field label="Parola" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} error={errors.password} />
        <Button type="submit" disabled={sending}>
          Hesabı aç
        </Button>
      </form>
    </Card>
  );
}

function toErrors(reason: unknown): Errors {
  if (reason instanceof ApiError) {
    if (reason.code === "link_invalid") return { form: "Bağlantı geçersiz veya süresi dolmuş. Yeni bağlantı isteyin." };
    const wrong = new Set(reason.fields.map((f) => f.field));
    if (wrong.has("name") || wrong.has("password")) {
      return {
        name: wrong.has("name") ? "Adınızı yazın." : undefined,
        password: wrong.has("password") ? "En az 15 karakter yazın; yaygın bir parola olmasın." : undefined,
      };
    }
  }
  return { form: "Hesap açılamadı. Yeniden deneyin." };
}
