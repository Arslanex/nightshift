import { Route, Routes } from "react-router";

import { SessionProvider, useAuth } from "../features/auth/session";
import { AccountPage } from "../pages/account";
import { ContactDetailPage } from "../pages/contact-detail";
import { ContactListPage } from "../pages/contact-list";
import { ForgotPasswordPage } from "../pages/forgot-password";
import { LoginPage } from "../pages/login";
import { NotFoundPage } from "../pages/not-found";
import { MemberListPage } from "../pages/member-list";
import { ResetPasswordPage } from "../pages/reset-password";
import { SignupPage } from "../pages/signup";
import { TenantListPage } from "../pages/tenant-list";
import { ErrorState, LoadingState } from "../ui";
import { Shell, type NavItem } from "./shell/Shell";

export function AppRoutes() {
  return (
    <SessionProvider>
      <Routes>
        {/* Oturumsuz da açılan sayfalar yalnız bunlardır; kalan her adres Guarded'dan geçer. */}
        <Route element={<Shell layout="tek-sutun" />}>
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
        </Route>
        <Route path="*" element={<Guarded />} />
      </Routes>
    </SessionProvider>
  );
}

// Oturum koruması: girmemiş kişi hangi adresi açarsa açsın giriş sayfasını, kurumu seçili olmayan
// kişi kurum seçimini görür; ikisi de sonra o adreste kalır.
function Guarded() {
  const { state } = useAuth();
  if (state.status === "loading") return <LoadingState />;
  if (state.status === "error") return <ErrorState message="Sunucuya ulaşılamadı. Sayfayı yenileyin." />;
  if (state.status !== "ready") {
    return (
      <Routes>
        <Route element={<Shell layout="tek-sutun" />}>
          <Route path="*" element={<LoginPage />} />
        </Route>
      </Routes>
    );
  }

  const { tenant } = state.session;
  if (!tenant) {
    const nav: NavItem[] = [
      { to: "/tenants", label: "Kurumlar" },
      { to: "/account", label: "Hesabım" },
    ];
    return (
      <Routes key={state.session.user_id}>
        <Route element={<Shell layout="ust-gezinme" nav={nav} />}>
          <Route path="/account" element={<AccountPage />} />
          <Route path="*" element={<TenantListPage />} />
        </Route>
      </Routes>
    );
  }

  const nav: NavItem[] = [
    { to: "/", label: "Kişiler" },
    ...(tenant.can_manage_members ? [{ to: "/members", label: "Üyeler" }] : []),
    { to: "/tenants", label: tenant.name },
    { to: "/account", label: "Hesabım" },
  ];
  // Rota → sayfa. Yerleşimi sayfa değil, bu dosya seçer. Kişi veya kurum değişince (key) açık sayfa baştan kurulur;
  // öncekinin verisi ekranda kalmaz.
  return (
    <Routes key={`${state.session.user_id}:${tenant.id}`}>
      <Route element={<Shell layout="yan-menu" nav={nav} />}>
        <Route path="/" element={<ContactListPage />} />
        <Route path="/contacts/:id" element={<ContactDetailPage />} />
        <Route path="/members" element={<MemberListPage />} />
        <Route path="/tenants" element={<TenantListPage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
