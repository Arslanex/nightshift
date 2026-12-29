import { Link } from "react-router";

import { LoginForm } from "../features/auth/LoginForm";
import { useAuth } from "../features/auth/session";
import { PageHeader } from "../ui";

export function LoginPage() {
  const { enter } = useAuth();
  return (
    <>
      <PageHeader title="Giriş" />
      <LoginForm onEnter={enter} />
      <p>
        <Link to="/signup">Hesap aç</Link> · <Link to="/forgot-password">Parolamı unuttum</Link>
      </p>
    </>
  );
}
