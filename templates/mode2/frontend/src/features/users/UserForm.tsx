import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field, Select } from "../../ui";
import { createUser, ROLES, type Role } from "./api";

type Errors = Partial<Record<"email" | "name" | "password", string>>;

const HINTS: Errors = {
  email: "Geçerli bir e-posta yazın.",
  name: "Ad yazın.",
  password: "En az 15 karakter yazın; yaygın bir parola olmasın.",
};

export function UserForm({ onCreated }: { onCreated: () => void }) {
  const [values, setValues] = useState({ email: "", name: "", password: "" });
  const [role, setRole] = useState<Role>("sales");
  const [sending, setSending] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const field = (key: keyof typeof values) => ({
    value: values[key],
    error: errors[key],
    onChange: (event: { target: { value: string } }) => setValues({ ...values, [key]: event.target.value }),
  });

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setErrors({});
    try {
      await createUser({ ...values, role });
      setValues({ email: "", name: "", password: "" });
      onCreated();
    } catch (reason) {
      setErrors(toErrors(reason));
    } finally {
      setSending(false);
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <h2>Yeni kullanıcı</h2>
        <Field label="E-posta" type="email" autoComplete="off" required {...field("email")} />
        <Field label="Ad" required maxLength={120} {...field("name")} />
        <Field label="İlk parola" type="password" autoComplete="new-password" required {...field("password")} />
        <Select label="Rol" value={role} options={ROLES} onChange={(event) => setRole(event.target.value as Role)} />
        <Button type="submit" disabled={sending}>
          Kullanıcı aç
        </Button>
      </form>
    </Card>
  );
}

function toErrors(reason: unknown): Errors {
  if (reason instanceof ApiError) {
    if (reason.code === "email_taken") return { email: "Bu e-posta kayıtlı." };
    const wrong = reason.fields.map((f) => f.field).filter((f): f is keyof Errors => f in HINTS);
    if (wrong.length > 0) return Object.fromEntries(wrong.map((f) => [f, HINTS[f]]));
  }
  return { email: "Kullanıcı açılamadı. Yeniden deneyin." };
}
