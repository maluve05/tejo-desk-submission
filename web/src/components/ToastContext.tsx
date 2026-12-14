import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Toast } from "./Toast";

// One glass toast at a time, bottom centre, gone after 4 s. No Undo (plan 2, decision 13).
const SHOW_MS = 4000;

type Show = (text: string) => void;
const Ctx = createContext<Show>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ id: number; text: string } | null>(null);
  const timer = useRef(0);
  const seq = useRef(0);

  const close = useCallback(() => {
    window.clearTimeout(timer.current);
    setToast(null);
  }, []);

  const show = useCallback<Show>((text) => {
    window.clearTimeout(timer.current);
    seq.current += 1;
    setToast({ id: seq.current, text });
    timer.current = window.setTimeout(() => setToast(null), SHOW_MS);
  }, []);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <Ctx.Provider value={show}>
      {children}
      <div className="toast-region" role="status" aria-live="polite">
        {toast ? <Toast key={toast.id} text={toast.text} onClose={close} /> : null}
      </div>
    </Ctx.Provider>
  );
}

export function useToast(): Show {
  return useContext(Ctx);
}
