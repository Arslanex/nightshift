import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { ApiError, sessionLost, tenantLost } from "../../api/client";
import { getSession, type Session } from "./api";

type State = { status: "loading" | "anonymous" | "error" } | { status: "ready"; session: Session };
type Tenant = NonNullable<Session["tenant"]>;
type Value = { state: State; enter: (session: Session) => void; leave: () => void };

const Context = createContext<Value | null>(null);

// Kimin girdiğini tutan tek yer. Yetkiyi arka uç denetler; buradaki bilgi yalnız neyin gösterileceğini seçer.
export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const leave = () => setState({ status: "anonymous" });

  useEffect(() => {
    getSession().then(
      (session) => setState({ status: "ready", session }),
      (error) => setState({ status: error instanceof ApiError && error.status === 401 ? "anonymous" : "error" }),
    );
    // Seçili kurum oturumdadır ve başka sekmede değişmiş olabilir; sekme öne gelince yeniden bakılır.
    const refresh = () => {
      if (document.visibilityState !== "visible") return;
      getSession().then(
        (session) => setState((now) => (now.status === "ready" ? { status: "ready", session } : now)),
        () => {}, // oturum bittiyse sessionLost haber verir
      );
    };
    sessionLost.addEventListener("lost", leave);
    tenantLost.addEventListener("lost", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      sessionLost.removeEventListener("lost", leave);
      tenantLost.removeEventListener("lost", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);

  return (
    <Context.Provider value={{ state, enter: (session) => setState({ status: "ready", session }), leave }}>
      {children}
    </Context.Provider>
  );
}

export function useAuth(): Value {
  const value = useContext(Context);
  if (!value) throw new Error("SessionProvider dışında kullanıldı");
  return value;
}

/** Girmiş kullanıcının oturumu. Yalnız router'ın oturum koruması altındaki sayfalarda çağrılır. */
export function useSession(): Session {
  const { state } = useAuth();
  if (state.status !== "ready") throw new Error("oturum yok");
  return state.session;
}

/** Seçili kurum ve oradaki yetkiler. Yalnız kurum içindeki sayfalarda çağrılır. */
export function useTenant(): Tenant {
  const { tenant } = useSession();
  if (!tenant) throw new Error("kurum seçilmemiş");
  return tenant;
}
