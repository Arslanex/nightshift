import { useEffect, useState } from "react";

import { ApiError } from "./client";

export type Data<T> =
  | { status: "loading" }
  | { status: "error"; error: ApiError }
  | { status: "ready"; data: T };

// Bir okuma çağrısını üç duruma çevirir. `key` değişince yeniden yükler.
export function useData<T>(load: () => Promise<T>, key: string): Data<T> {
  const [state, setState] = useState<Data<T>>({ status: "loading" });

  useEffect(() => {
    let current = true;
    setState({ status: "loading" });
    load().then(
      (data) => current && setState({ status: "ready", data }),
      (error) =>
        current &&
        setState({
          status: "error",
          error: error instanceof ApiError ? error : new ApiError(0, "internal_error", "Beklenmeyen bir hata oluştu."),
        }),
    );
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return state;
}
