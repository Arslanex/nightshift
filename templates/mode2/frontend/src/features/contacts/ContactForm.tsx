import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field } from "../../ui";
import type { Contact } from "./api";

type Values = { name: string; email: string | null };
type Errors = { name?: string; email?: string };

// Ekleme ve düzenleme aynı formdur. `save` başarısız olursa yazılanlar formda kalır.
export function ContactForm({ contact, action, save }: { contact?: Contact; action: string; save: (values: Values) => Promise<unknown> }) {
  const [name, setName] = useState(contact?.name ?? "");
  const [email, setEmail] = useState(contact?.email ?? "");
  const [status, setStatus] = useState<"idle" | "sending" | "done">("idle");
  const [errors, setErrors] = useState<Errors>({});

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setStatus("sending");
    setErrors({});
    try {
      await save({ name, email: email.trim() || null });
      if (!contact) {
        setName("");
        setEmail("");
      }
      setStatus("done");
    } catch (reason) {
      setErrors(toErrors(reason));
      setStatus("idle");
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <Field label="Ad" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />
        <Field label="E-posta" type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
        <Button type="submit" disabled={status === "sending"}>
          {action}
        </Button>
        {status === "done" && <p role="status">Kaydedildi.</p>}
      </form>
    </Card>
  );
}

function toErrors(reason: unknown): Errors {
  if (reason instanceof ApiError) {
    if (reason.code === "stale_record") return { name: "Bu kişiyi az önce başkası değiştirdi. Sayfayı yenileyip tekrar deneyin." };
    if (reason.fields.some((f) => f.field === "email")) return { email: "Geçerli bir e-posta yazın veya boş bırakın." };
    if (reason.fields.some((f) => f.field === "name")) return { name: "Ad yazın." };
  }
  return { name: "Kaydedilemedi. Yeniden deneyin." };
}
