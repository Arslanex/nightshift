import { Link, NavLink, Outlet } from "react-router";

import "./shell.css";

export type Layout = "tek-sutun" | "ust-gezinme" | "yan-menu";
export type NavItem = { to: string; label: string };

const SITE_NAME = import.meta.env.VITE_SITE_NAME ?? "Bülten";

// Sayfa iskeleti. Üç yerleşim stratejisi vardır; hangisinin kullanılacağını router seçer.
export function Shell({ layout, nav = [] }: { layout: Layout; nav?: NavItem[] }) {
  return (
    <div className={`shell shell--${layout}`}>
      <a className="shell__skip" href="#icerik">
        İçeriğe geç
      </a>
      <header className="shell__bar">
        <Link className="shell__brand" to="/">
          {SITE_NAME}
        </Link>
        {nav.length > 0 && (
          <nav className="shell__nav" aria-label="Ana gezinme">
            {nav.map((item) => (
              <NavLink key={item.to} to={item.to}>
                {item.label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main id="icerik" className="shell__main">
        <Outlet />
      </main>
    </div>
  );
}
