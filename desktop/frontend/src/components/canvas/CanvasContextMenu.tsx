import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

export type CanvasMenuEntry =
  | {
      kind: "item";
      label: string;
      icon?: ReactNode;
      shortcut?: string;
      disabled?: boolean;
      danger?: boolean;
      onClick: () => void;
    }
  | { kind: "separator" }
  | { kind: "header"; label: string };

type Props = {
  x: number;
  y: number;
  entries: CanvasMenuEntry[];
  onClose: () => void;
};

const MENU_WIDTH = 216;

/** Shared right-click menu for both canvases. Disabled entries are visibly greyed out. */
export function CanvasContextMenu({ x, y, entries, onClose }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: x, top: y });

  useEffect(() => {
    const height = ref.current?.offsetHeight ?? 0;
    setPos({
      left: Math.max(8, Math.min(x, window.innerWidth - MENU_WIDTH - 8)),
      top: Math.max(8, Math.min(y, window.innerHeight - height - 8)),
    });
  }, [x, y]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const run = (entry: Extract<CanvasMenuEntry, { kind: "item" }>) => {
    if (entry.disabled) return;
    onClose();
    entry.onClick();
  };

  return (
    <div className="fixed inset-0 z-50" onMouseDown={onClose} onContextMenu={(e) => { e.preventDefault(); onClose(); }}>
      <div
        ref={ref}
        className="absolute w-54 rounded-md border border-gray-200 bg-white py-1 text-xs shadow-xl"
        style={{ left: pos.left, top: pos.top, width: MENU_WIDTH }}
        onMouseDown={(e) => e.stopPropagation()}
        onContextMenu={(e) => e.preventDefault()}
      >
        {entries.map((entry, index) => {
          if (entry.kind === "header") {
            return <div key={`h${index}`} className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-wide text-gray-400">{entry.label}</div>;
          }
          if (entry.kind === "separator") {
            return <div key={`s${index}`} className="my-1 border-t border-gray-100" />;
          }
          return (
            <button
              key={`i${index}`}
              disabled={entry.disabled}
              onClick={() => run(entry)}
              className={`flex w-full items-center gap-2 px-3 py-1.5 text-left transition-colors ${
                entry.disabled
                  ? "cursor-not-allowed text-gray-300"
                  : entry.danger ? "text-red-600 hover:bg-red-50" : "text-gray-700 hover:bg-blue-50"
              }`}
            >
              <span className="flex w-3.5 shrink-0 justify-center">{entry.icon}</span>
              <span className="flex-1">{entry.label}</span>
              {entry.shortcut && <span className="text-[10px] text-gray-400">{entry.shortcut}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}
