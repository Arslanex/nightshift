import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field } from "../../ui";
import { createTenant, type TenantItem } from "./api";

export function TenantForm({ onCreated }: { onCreated: (tenant: TenantItem) => Promise<void> }) {
  const [name, setName] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError("");
    try {
      const tenant = await createTenant({ name });
      setName("");
      await onCreated(tenant);
    } catch (reason) {
      const invalid = reason instanceof ApiError && reason.code === "validation_error";
      setError(invalid ? "Kurumun adını yazın." : "Kurum açılamadı. Yeniden deneyin.");
    } finally {
      setSending(false);
    }
  }

  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <h2>Yeni kurum</h2>
        <Field label="Kurumun adı" autoComplete="organization" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} error={error} />
        <Button type="submit" disabled={sending}>
          Kurum aç
        </Button>
      </form>
    </Card>
  );
}
