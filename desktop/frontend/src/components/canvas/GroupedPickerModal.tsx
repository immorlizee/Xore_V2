import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { ChevronDown, ChevronRight, Search, X } from "lucide-react";

/** One selectable entry in the grouped picker. Kept source-agnostic so new
 *  component/node sources can be registered later without touching the UI. */
export type PickerItem = {
  key: string;
  name: string;
  description?: string;
  icon?: ReactNode;
  disabled?: boolean;
  hint?: string;
  group?: string;
};

export type PickerGroup = {
  id: string;
  name: string;
  items: PickerItem[];
  defaultCollapsed?: boolean;
};

type Props = {
  title: string;
  subtitle?: string;
  placeholder?: string;
  groups: PickerGroup[];
  onPick: (item: PickerItem) => void;
  onClose: () => void;
};

/** n8n-style searchable, collapsible, grouped additive panel. */
export function GroupedPickerModal({
  title, subtitle, placeholder = "搜索…", groups, onPick, onClose,
}: Props) {
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(groups.filter((g) => g.defaultCollapsed).map((g) => [g.id, true])),
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return groups;
    return groups
      .map((g) => ({
        ...g,
        items: g.items.filter((i) =>
          `${i.name} ${i.description ?? ""} ${i.group ?? ""}`.toLowerCase().includes(q)),
      }))
      .filter((g) => g.items.length > 0);
  }, [groups, query]);

  const total = groups.reduce((sum, g) => sum + g.items.length, 0);

  return (
    <div className="fixed inset-0 z-60 flex items-center justify-center bg-black/25" onMouseDown={onClose}>
      <div
        className="flex max-h-[78vh] w-[420px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-2xl"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between border-b border-gray-100 px-4 pb-3 pt-4">
          <div>
            <h3 className="text-sm font-semibold text-gray-800">{title}</h3>
            {subtitle && <p className="mt-0.5 text-[11px] text-gray-400">{subtitle}</p>}
          </div>
          <button onClick={onClose} className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-600">
            <X size={14} />
          </button>
        </div>

        <div className="px-4 py-3">
          <div className="flex items-center gap-2 rounded-md border border-violet-400 px-2.5 py-2 ring-2 ring-violet-100">
            <Search size={14} className="shrink-0 text-gray-400" />
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}
              placeholder={placeholder}
              className="w-full text-xs outline-none placeholder:text-gray-400"
            />
            <span className="shrink-0 text-[10px] text-gray-400">{total}</span>
          </div>
        </div>

        <div className="flex-1 overflow-auto px-2 pb-3">
          {filtered.length === 0 && (
            <div className="px-3 py-8 text-center text-xs text-gray-400">没有匹配的项，换个关键词试试</div>
          )}
          {filtered.map((group) => {
            const isCollapsed = !query && collapsed[group.id];
            return (
              <div key={group.id} className="mb-2">
                <button
                  onClick={() => setCollapsed((prev) => ({ ...prev, [group.id]: !prev[group.id] }))}
                  className="flex w-full items-center gap-1 px-2 py-1.5 text-[11px] font-semibold text-gray-500 hover:text-gray-700"
                >
                  {isCollapsed ? <ChevronRight size={12} /> : <ChevronDown size={12} />}
                  {group.name}
                  <span className="ml-auto font-normal text-gray-300">{group.items.length}</span>
                </button>
                {!isCollapsed && (
                  <div className="space-y-0.5">
                    {group.items.map((item) => (
                      <button
                        key={item.key}
                        disabled={item.disabled}
                        onClick={() => { onPick(item); onClose(); }}
                        className={`group flex w-full items-start gap-2.5 rounded-md px-2 py-2 text-left transition-colors ${
                          item.disabled ? "cursor-not-allowed opacity-50" : "hover:bg-blue-50"
                        }`}
                      >
                        <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded border ${
                          item.disabled ? "border-gray-200 bg-gray-50 text-gray-400" : "border-gray-200 bg-white text-gray-600 group-hover:border-blue-300"
                        }`}>
                          {item.icon}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-xs font-medium text-gray-800">{item.name}</span>
                          {item.description && (
                            <span className="mt-0.5 block text-[11px] leading-4 text-gray-400">{item.description}</span>
                          )}
                          {item.hint && <span className="mt-0.5 block text-[10px] text-amber-500">{item.hint}</span>}
                        </span>
                        {!item.disabled && <ChevronRight size={12} className="mt-2 shrink-0 text-gray-300 group-hover:text-blue-400" />}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
        <div className="border-t border-gray-100 px-4 py-2 text-[10px] text-gray-400">
          Esc 关闭 · 选中后将添加到右键点击的位置
        </div>
      </div>
    </div>
  );
}
