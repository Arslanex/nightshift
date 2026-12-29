import { useState, type FormEvent } from "react";

import { ApiError } from "../../api/client";
import { Button, Card, Field } from "../../ui";
import { subscribe } from "./api";

type State = { status: "idle" | "sending" | "done" } | { status: "error"; message: string };

export function SubscribeForm() {
  const [email, setEmail] = useState("");
  const [state, setState] = useState<State>({ status: "idle" });

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setState({ status: "sending" });
    try {
      await subscribe({ email });
      setState({ status: "done" });
    } catch (error) {
      const message =
        error instanceof ApiError && error.code === "validation_error"
          ? "Geçerli bir e-posta adresi yazın."
          : "Şu an abone olunamıyor. Biraz sonra yeniden deneyin.";
      setState({ status: "error", message });
    }
  }

  if (state.status === "done") {
    return (
      <Card>
        <p role="status">Teşekkürler. Yeni bültenler bu adrese gelecek.</p>
      </Card>
    );
  }
  return (
    <Card>
      <form onSubmit={onSubmit} noValidate>
        <Field
          label="E-posta"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          error={state.status === "error" ? state.message : undefined}
        />
        <Button type="submit" disabled={state.status === "sending"}>
          Abone ol
        </Button>
      </form>
    </Card>
  );
}
