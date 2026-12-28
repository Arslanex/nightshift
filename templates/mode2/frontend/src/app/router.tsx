import { Route, Routes } from "react-router";

import { SessionProvider, useAuth } from "../features/auth/session";
import { AccountPage } from "../pages/account";
import { ContactDetailPage } from "../pages/contact-detail";
import { ContactListPage } from "../pages/contact-list";
import { LoginPage } from "../pages/login";
import { NotFoundPage } from "../pages/not-found";
import { UserListPage } from "../pages/user-list";
import { ErrorState, LoadingState } from "../ui";
import { Shell, type NavItem } from "./shell/Shell";

export function AppRoutes() {
  return (
    <SessionProvider>
      <Guarded />
    </SessionProvider>
  );
}

// Oturum koruması: girmemiş kişi hangi adresi açarsa açsın giriş sayfasını görür, girince o adreste kalır.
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

  const nav: NavItem[] = [
    { to: "/", label: "Kişiler" },
    ...(state.session.can_manage_users ? [{ to: "/users", label: "Kullanıcılar" }] : []),
    { to: "/account", label: "Hesabım" },
  ];
  // Rota → sayfa. Yerleşimi sayfa değil, bu dosya seçer.
  return (
    <Routes>
      <Route element={<Shell layout="yan-menu" nav={nav} />}>
        <Route path="/" element={<ContactListPage />} />
        <Route path="/contacts/:id" element={<ContactDetailPage />} />
        <Route path="/users" element={<UserListPage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
