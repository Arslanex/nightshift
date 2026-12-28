import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";

import { actAs, ApiError, sessionChanged, sessionLost } from "../../api/client";
import { Button, Card } from "../../ui";
import { getSession, type Session } from "./api";

type State = { status: "loading" | "anonymous" | "error" } | { status: "ready"; session: Session };
type Tenant = NonNullable<Session["tenant"]>;
type Value = { state: State; enter: (session: Session) => void; leave: () => void };

const Context = createContext<Value | null>(null);

const identity = (session: Session) => session.tenant ? `${session.user_id}:${session.tenant.id}` : session.user_id;

// Kimin girdiğini tutan tek yer. Yetkiyi arka uç denetler; buradaki bilgi yalnız neyin gösterileceğini seçer.
export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const [replaced, setReplaced] = useState(false);
  const shown = useRef<{ turn: number; who?: string }>({ turn: 0 });
  const show = (next: State) => {
    const who = next.status === "ready" ? identity(next.session) : undefined;
    shown.current = { turn: shown.current.turn + 1, who };
    actAs(who);
    setReplaced(false);
    setState(next);
  };
  const leave = () => show({ status: "anonymous" });

  useEffect(() => {
    // Cevap gelene kadar giriş, çıkış veya değişiklik olduysa eski cevap atılır.
    const load = (failed: (error: unknown) => void) => {
      const { turn } = shown.current;
      const current = () => shown.current.turn === turn;
      getSession().then(
        (session) => {
          if (!current()) return;
          const { who } = shown.current;
          show({ status: "ready", session });
          setReplaced(who !== undefined && who !== identity(session));
        },
        (error) => { if (current()) failed(error); },
      );
    };
    load((error) => show({ status: error instanceof ApiError && error.status === 401 ? "anonymous" : "error" }));
    // Kişi veya seçili kurum başka pencerede değişmiş olabilir; pencere öne gelince yeniden bakılır.
    const refresh = () => {
      if (document.visibilityState === "visible" && shown.current.who) load(() => {}); // oturum bittiyse sessionLost haber verir
    };
    sessionLost.addEventListener("lost", leave);
    sessionChanged.addEventListener("changed", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      sessionLost.removeEventListener("lost", leave);
      sessionChanged.removeEventListener("changed", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);

  return (
    <Context.Provider value={{ state, enter: (session) => show({ status: "ready", session }), leave }}>
      {replaced && (
        <Card>
          <p role="status">Başka bir pencerede kişi veya kurum değişti. Ekran yenilendi; kaydetmediğiniz yazılar silindi.</p>
          <Button onClick={() => setReplaced(false)}>Tamam</Button>
        </Card>
      )}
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
