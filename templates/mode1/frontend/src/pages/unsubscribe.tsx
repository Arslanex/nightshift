import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { unsubscribe } from "../features/subscribers/api";
import { Button, EmptyState, ErrorState, PageHeader } from "../ui";

const back = <Link to="/">Bültenlere dön</Link>;

// Çıkış sayfa açılınca değil, düğmeye basınca yapılır: bağlantıyı önceden açan araçlar kimseyi çıkarmasın.
export function UnsubscribePage() {
  const token = useSearchParams()[0].get("token") ?? "";
  const [status, setStatus] = useState<"idle" | "sending" | "done" | "error">(token ? "idle" : "error");

  async function confirm() {
    setStatus("sending");
    try {
      await unsubscribe({ token });
      setStatus("done");
    } catch {
      setStatus("error");
    }
  }

  return (
    <>
      <PageHeader title="Abonelikten çıkış" />
      {status === "error" && <ErrorState message="Bu bağlantı geçersiz." action={back} />}
      {status === "done" && <EmptyState message="Abonelikten çıktınız. Artık bülten gelmeyecek." action={back} />}
      {(status === "idle" || status === "sending") && (
        <>
          <p>Bültenden çıkmak istediğinizi onaylayın.</p>
          <Button onClick={confirm} disabled={status === "sending"}>
            Abonelikten çık
          </Button>
        </>
      )}
    </>
  );
}
