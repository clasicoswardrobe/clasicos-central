import * as RT from "@radix-ui/react-toast";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import s from "./overlay.module.css";

interface ToastItem {
  id: number;
  message: ReactNode;
  tone?: "default" | "danger";
  action?: { label: string; onClick: () => void };
  duration?: number;
}
type Show = (t: Omit<ToastItem, "id">) => void;

const Ctx = createContext<Show>(() => {});
let seq = 0;

/** Saves report their result in a toast (Phase 2, 7.3). Screen readers hear it politely. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const show = useCallback<Show>((tt) => setItems((xs) => [...xs.slice(-2), { ...tt, id: ++seq }]), []);
  return (
    <Ctx.Provider value={show}>
      <RT.Provider swipeDirection="down" duration={5000}>
        {children}
        {items.map((it) => (
          <RT.Root
            key={it.id}
            className={s.toast}
            data-tone={it.tone ?? "default"}
            duration={it.duration ?? (it.action ? 10000 : 5000)}
            onOpenChange={(o) => !o && setItems((xs) => xs.filter((x) => x.id !== it.id))}
          >
            <RT.Description className={s.toastBody}>{it.message}</RT.Description>
            {it.action && (
              <RT.Action asChild altText={it.action.label}>
                <button type="button" className={s.toastAction} onClick={it.action.onClick}>
                  {it.action.label}
                </button>
              </RT.Action>
            )}
          </RT.Root>
        ))}
        <RT.Viewport className={s.viewport} />
      </RT.Provider>
    </Ctx.Provider>
  );
}

export function useToast(): Show {
  return useContext(Ctx);
}
