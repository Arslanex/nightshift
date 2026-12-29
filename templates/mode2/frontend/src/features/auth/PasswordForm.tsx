import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field } from "../../ui";
import { changePassword } from "./api";

const MIN_LENGTH = 15;
const WEAK = `En az ${MIN_LENGTH} karakter yazın; yaygın bir parola olmasın.`;
type Errors = { current?: string; next?: string };

export function PasswordForm() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "done">("idle");
  const [errors, setErrors] = useState<Errors>({});

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (next.length < MIN_LENGTH) return setErrors({ next: WEAK });
    setStatus("sending");
    setErrors({});
    try {
      await changePassword({ current_password: current, new_password: next });
      setCurrent("");
      setNext("");
      setStatus("done");
    } catch (reason) {
      const code = reason instanceof ApiError ? reason.code : "";
      if (code === "password_wrong") setErrors({ current: "Şu anki parola hatalı." });
      else setErrors({ next: code === "validation_error" ? WEAK : "Parola değiştirilemedi. Yeniden deneyin." });
      setStatus("idle");
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <Field label="Şu anki parola" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} error={errors.current} />
        <Field label="Yeni parola" type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} error={errors.next} />
        <Button type="submit" disabled={status === "sending"}>
          Parolayı değiştir
        </Button>
        {status === "done" && <p role="status">Parolanız değişti. Diğer cihazlardaki oturumlar kapandı.</p>}
      </form>
    </Card>
  );
}
