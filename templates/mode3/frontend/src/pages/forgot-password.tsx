import { Link } from "react-router";

import { forgotPassword } from "../features/auth/api";
import { EmailLinkForm } from "../features/auth/EmailLinkForm";
import { PageHeader } from "../ui";

export function ForgotPasswordPage() {
  return (
    <>
      <PageHeader title="Parolamı unuttum" lead="E-postanıza yeni parola belirleme bağlantısı gönderilir." />
      {/* Adresin kayıtlı olup olmadığı söylenmez. */}
      <EmailLinkForm send={forgotPassword} sent="Bu adresle bir hesap varsa bağlantı birkaç dakika içinde gelir. Bir saat geçerlidir." />
      <p>
        <Link to="/">Girişe dön</Link>
      </p>
    </>
  );
}
