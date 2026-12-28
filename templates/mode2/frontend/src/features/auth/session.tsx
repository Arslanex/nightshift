import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { ApiError, sessionLost } from "../../api/client";
import { getSession, type Session } from "./api";

type State = { status: "loading" | "anonymous" | "error" } | { status: "ready"; session: Session };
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
    sessionLost.addEventListener("lost", leave);
    return () => sessionLost.removeEventListener("lost", leave);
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
