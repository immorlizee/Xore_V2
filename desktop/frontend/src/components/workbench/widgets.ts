import type { Edge, Widget, WidgetType, WorkbenchLayout } from "../../types/contracts";
import { WIDGET_SCHEMA_VERSION } from "../../types/contracts";

export const WIDGET_LABELS: Record<WidgetType, string> = {
  label: "标签",
  input: "输入框",
  text_display: "文本展示框",
  image_display: "图片展示框",
  list: "列表",
  workflow_button: "工作流按钮",
};

export const ADDABLE: WidgetType[] = [
  "label", "input", "text_display", "image_display", "list",
];

export type FieldKind = "string" | "number" | "url" | "object" | "array" | "state";

/** Which field kinds a display component may be bound to. */
export const ACCEPTED: Record<string, FieldKind[]> = {
  input: ["string", "number", "url"],
  image_display: ["url"],
  text_display: ["string", "number", "url"],
  list: ["object", "array", "state"],
};

export function uid(prefix: string): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 10)}`;
}

export function newWidget(type: WidgetType, index: number, extra?: Partial<Widget>): Widget {
  const base: Widget = {
    id: uid("w"),
    type,
    props: {},
    bounds: { x: 40 + (index % 3) * 260, y: 40 + Math.floor(index / 3) * 170, width: 220, height: 110 },
    groupId: null,
    schemaVersion: WIDGET_SCHEMA_VERSION,
  };
  if (type === "label") base.props = { text: "标签文本" };
  if (type === "input") base.props = { label: "参数", defaultValue: "" };
  if (type === "text_display") base.props = { label: "文本展示 · 结果" };
  if (type === "image_display") base.props = { label: "图片展示 · 结果 url" };
  if (type === "list") base.props = { label: "列表 · 工作流状态" };
  if (type === "workflow_button") {
    base.props = { name: "工作流", workflowId: "" };
    base.bounds = { ...base.bounds, width: 240, height: 130 };
  }
  return { ...base, ...extra, props: { ...base.props, ...(extra?.props ?? {}) } };
}

/** Read-time migration of a versioned layout contract. */
export function migrateLayout(raw: unknown): WorkbenchLayout {
  const data = (raw ?? {}) as Partial<WorkbenchLayout>;
  const widgets: Widget[] = (Array.isArray(data.widgets) ? data.widgets : []).map((w) => {
    const item = w as Widget;
    return {
      id: String(item.id ?? uid("w")),
      type: item.type,
      props: item.props ?? {},
      bounds: {
        x: Number(item.bounds?.x ?? 0),
        y: Number(item.bounds?.y ?? 0),
        width: Number(item.bounds?.width ?? 220),
        height: Number(item.bounds?.height ?? 110),
      },
      groupId: item.groupId ?? null,
      schemaVersion: WIDGET_SCHEMA_VERSION,
    };
  });
  const ids = new Set(widgets.map((w) => w.id));
  const edges: Edge[] = (Array.isArray(data.edges) ? data.edges : [])
    .filter((e) => ids.has(e.from?.widgetId) && ids.has(e.to?.widgetId))
    .map((e) => ({
      id: String(e.id ?? uid("edge")),
      from: { widgetId: e.from.widgetId, port: e.from.port ?? "default" },
      to: { widgetId: e.to.widgetId, port: e.to.port ?? "default" },
      binding: {
        kind: e.binding?.kind ?? "input",
        field: e.binding?.field ?? null,
        fieldType: e.binding?.fieldType,
      },
    }));
  return { schemaVersion: WIDGET_SCHEMA_VERSION, widgets, edges };
}

export function inferFieldKind(name: string, value?: unknown): FieldKind {
  const lower = name.toLowerCase();
  if (/url|uri|image|img|file|pic/.test(lower)) return "url";
  if (typeof value === "number") return "number";
  if (Array.isArray(value)) return "array";
  if (value && typeof value === "object") return "object";
  return "string";
}

/** Direction + type check for a new connection. Returns an error or null. */
export function checkConnection(
  source: Widget,
  target: Widget,
  field: string,
  fieldKind: FieldKind,
): string | null {
  if (source.id === target.id) return "不能连到自身";
  if (source.type === "label" || target.type === "label") return "标签组件不参与连线";

  const inputDirection = target.type === "workflow_button" && source.type === "input";
  const imageInputDirection = target.type === "workflow_button" && source.type === "image_display";
  const resultDirection = source.type === "workflow_button" && ACCEPTED[target.type];

  if (inputDirection || imageInputDirection) {
    if (!field) return "请选择要覆盖的工作流入参";
    if (fieldKind === "url" && source.type !== "image_display" && source.type !== "input") {
      return "url 入参只可由图片组件（或输入 url 文本）绑定";
    }
    if (fieldKind === "number" && source.type !== "input") return "数字入参只可由输入框绑定";
    return null;
  }
  if (resultDirection) {
    if (target.type === "list") return null; // state / result collection
    if (!ACCEPTED[target.type]!.includes(fieldKind)) {
      return `${WIDGET_LABELS[target.type]} 不接受 ${fieldKind} 类型字段（接受：${ACCEPTED[target.type]!.join(" / ")}）`;
    }
    if (target.type === "image_display" && fieldKind !== "url") {
      return "图片展示框必须绑定 url 字符串字段";
    }
    return null;
  }
  return "连线方向不合法：输入框/图片 → 工作流（入参），工作流 → 展示组件（结果）";
}
