import { Link } from "react-router";

import { ForgotForm } from "../features/auth/ForgotForm";
import { PageHeader } from "../ui";

export function ForgotPasswordPage() {
  return (
    <>
      <PageHeader title="Parolamı unuttum" lead="E-postanıza yeni parola belirleme bağlantısı gönderilir." />
      <ForgotForm />
      <p>
        <Link to="/">Girişe dön</Link>
      </p>
    </>
  );
}
