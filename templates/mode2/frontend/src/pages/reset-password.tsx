import { useState } from "react";
import { Link, useLocation } from "react-router";

import { ResetForm } from "../features/auth/ResetForm";
import { useAuth } from "../features/auth/session";
import { ErrorState, PageHeader } from "../ui";

export function ResetPasswordPage() {
  const token = useLocation().hash.slice(1);
  const { leave } = useAuth();
  const [done, setDone] = useState(false);

  function onDone() {
    leave(); // arka uç bu tarayıcıdaki oturumu da kapattı, başkasınınki olsa bile
    setDone(true);
  }

  return (
    <>
      <PageHeader title="Yeni parola" />
      {done && <p role="status">Parolanız değişti. Yeni parolanızla giriş yapın.</p>}
      {!done && token && <ResetForm token={token} onDone={onDone} />}
      {!done && !token && <ErrorState message="Bağlantı eksik. E-postadaki bağlantıyı yeniden açın." />}
      <p>
        <Link to={done || token ? "/" : "/forgot-password"}>{done || token ? "Girişe dön" : "Yeni bağlantı iste"}</Link>
      </p>
    </>
  );
}
