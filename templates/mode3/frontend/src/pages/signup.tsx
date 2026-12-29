import { Link, useLocation, useNavigate } from "react-router";

import { register, type Session } from "../features/auth/api";
import { EmailLinkForm } from "../features/auth/EmailLinkForm";
import { useAuth } from "../features/auth/session";
import { SignupForm } from "../features/auth/SignupForm";
import { PageHeader } from "../ui";

// Adres yazılır, bağlantı gelir; bağlantı bu sayfayı belirteçle açar ve hesap orada oluşur.
export function SignupPage() {
  const token = useLocation().hash.slice(1);
  const { enter } = useAuth();
  const navigate = useNavigate();

  function onEnter(session: Session) {
    enter(session);
    navigate("/", { replace: true });
  }

  return (
    <>
      <PageHeader title="Hesap aç" lead={token ? undefined : "E-postanıza hesabınızı açacağınız bağlantı gönderilir."} />
      {token ? (
        <SignupForm token={token} onEnter={onEnter} />
      ) : (
        <EmailLinkForm send={register} sent="Bağlantı birkaç dakika içinde e-postanıza gelir. Bir saat geçerlidir." />
      )}
      <p>
        <Link to={token ? "/signup" : "/"}>{token ? "Yeni bağlantı iste" : "Girişe dön"}</Link>
      </p>
    </>
  );
}
