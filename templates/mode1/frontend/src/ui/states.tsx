import type { ReactNode } from "react";

// Veri gösteren her sayfanın dört durumu vardır: yükleniyor, boş, hata, dolu. İlk üçü buradadır.

export function LoadingState({ label = "Yükleniyor…" }: { label?: string }) {
  return (
    <p role="status" className="ui-state ui-muted">
      {label}
    </p>
  );
}

export function EmptyState({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <div className="ui-state">
      <p className="ui-muted">{message}</p>
      {action}
    </div>
  );
}

export function ErrorState({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <div role="alert" className="ui-state ui-state--error">
      <p>{message}</p>
      {action}
    </div>
  );
}
