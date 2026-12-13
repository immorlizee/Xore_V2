import { useEffect, useRef } from "react";

export type CanvasShortcutHandlers = {
  copy: () => void;
  cut: () => void;
  paste: () => void;
  remove: () => void;
  selectAll?: () => void;
};

/** Never hijack shortcuts while the user is typing in a field or modal. */
function isTypingTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || typeof el.closest !== "function") return false;
  return Boolean(el.closest("input, textarea, select, [contenteditable='true'], [role='textbox'], .xore-modal"));
}

export function useCanvasShortcuts(handlers: CanvasShortcutHandlers, enabled = true) {
  const ref = useRef(handlers);
  ref.current = handlers;

  useEffect(() => {
    if (!enabled) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (isTypingTarget(event.target)) return;
      const mod = event.ctrlKey || event.metaKey;
      const key = event.key.toLowerCase();
      if (mod && key === "a" && ref.current.selectAll) {
        event.preventDefault();
        ref.current.selectAll();
        return;
      }
      if (mod && key === "c") { event.preventDefault(); ref.current.copy(); return; }
      if (mod && key === "x") { event.preventDefault(); ref.current.cut(); return; }
      if (mod && key === "v") { event.preventDefault(); ref.current.paste(); return; }
      if (!mod && (event.key === "Delete" || event.key === "Backspace")) {
        event.preventDefault();
        ref.current.remove();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enabled]);
}
