import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field } from "../../ui";
import { forgotPassword } from "./api";

export function ForgotForm() {
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "done">("idle");
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setStatus("sending");
    setError("");
    try {
      await forgotPassword({ email });
      setStatus("done");
    } catch (reason) {
      const invalid = reason instanceof ApiError && reason.code === "validation_error";
      setError(invalid ? "Geçerli bir e-posta yazın." : "Şu an gönderilemiyor. Biraz sonra yeniden deneyin.");
      setStatus("idle");
    }
  }

  // Adresin kayıtlı olup olmadığı söylenmez.
  if (status === "done") {
    return <p role="status">Bu adresle bir hesap varsa bağlantı birkaç dakika içinde gelir. Bir saat geçerlidir.</p>;
  }
  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <Field label="E-posta" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} error={error} />
        <Button type="submit" disabled={status === "sending"}>
          Bağlantı gönder
        </Button>
      </form>
    </Card>
  );
}
