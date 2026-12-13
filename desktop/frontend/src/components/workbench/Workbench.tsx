import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ReactFlow, ReactFlowProvider, Background, Controls, useReactFlow } from "@xyflow/react";
import type { Connection, Edge as FlowEdge, EdgeChangeset, NodeChangeset } from "@xyflow/react";
import {
  Plus, Save, Trash2, Link2, Layers, Unlink, Copy, Scissors, ClipboardPaste,
  Tag, MousePointer2, Type, Image as ImageIcon, List, Play, GitBranch,
} from "lucide-react";
import { apiGet, apiSend, errorMessage, notifyRefresh, wsUrl } from "../../lib/api";
import type {
  Edge,
  ExecuteResponse,
  ProgressEvent,
  RunRecord,
  Widget,
  WidgetType,
  WorkbenchLayout,
  WorkflowDefinition,
  WorkflowPreview,
} from "../../types/contracts";
import { WIDGET_SCHEMA_VERSION } from "../../types/contracts";
import { CanvasWidget } from "./CanvasWidget";
import type { WidgetNode, WidgetRuntime } from "./CanvasWidget";
import {
  ADDABLE,
  WIDGET_LABELS,
  checkConnection,
  inferFieldKind,
  migrateLayout,
  newWidget,
  uid,
} from "./widgets";
import type { FieldKind } from "./widgets";
import { CanvasContextMenu } from "../canvas/CanvasContextMenu";
import type { CanvasMenuEntry } from "../canvas/CanvasContextMenu";
import { GroupedPickerModal } from "../canvas/GroupedPickerModal";
import type { PickerGroup, PickerItem } from "../canvas/GroupedPickerModal";
import { useCanvasShortcuts } from "../canvas/useCanvasShortcuts";
import { CANVAS_SELECTION_PROPS } from "../canvas/canvasOptions";

const nodeTypes = { widget: CanvasWidget };
const TERMINAL = ["success", "failed", "cancelled"];

const WIDGET_DESCRIPTIONS: Record<WidgetType, string> = {
  label: "静态文本，用于画布注释与分区标题",
  input: "运行时输入值，可覆盖同名工作流入参",
  text_display: "展示工作流返回的文本 / url 结果",
  image_display: "按 /files/{id} 地址渲染结果图片",
  list: "展示多个工作流按钮的运行状态集合",
  workflow_button: "点击运行绑定的工作流并展示进度",
};

function WidgetIcon({ type }: { type: WidgetType }): ReactNode {
  const icons: Record<WidgetType, ReactNode> = {
    label: <Tag size={14} />,
    input: <MousePointer2 size={14} />,
    text_display: <Type size={14} />,
    image_display: <ImageIcon size={14} />,
    list: <List size={14} />,
    workflow_button: <Play size={14} />,
  };
  return icons[type];
}

function stringify(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  try { return JSON.stringify(value, null, 2); } catch { return String(value); }
}

type Clipboard = { widgets: Widget[]; edges: Edge[] };

export function Workbench() {
  return (
    <ReactFlowProvider>
      <WorkbenchInner />
    </ReactFlowProvider>
  );
}

function WorkbenchInner() {
  const [layout, setLayout] = useState<WorkbenchLayout>({
    schemaVersion: WIDGET_SCHEMA_VERSION, widgets: [], edges: [],
  });
  const [workflows, setWorkflows] = useState<WorkflowDefinition[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [runs, setRuns] = useState<Record<string, WidgetRuntime>>({});
  const [previews, setPreviews] = useState<Record<string, WorkflowPreview>>({});
  const [hoverId, setHoverId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [menu, setMenu] = useState<{ x: number; y: number; nodeId?: string } | null>(null);
  const [pickerAt, setPickerAt] = useState<{ x: number; y: number } | null>(null);
  const [clipboard, setClipboard] = useState<Clipboard | null>(null);
  const [dialog, setDialog] = useState<{ source: string; target: string; kind: Edge["binding"]["kind"] } | null>(null);
  const [field, setField] = useState("");
  const [fieldKind, setFieldKind] = useState<FieldKind>("string");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loaded, setLoaded] = useState(false);
  const wsRef = useRef<Map<string, WebSocket>>(new Map());
  const terminalRef = useRef<Set<string>>(new Set());
  const attemptsRef = useRef<Record<string, number>>({});
  const pointerRef = useRef<{ x: number; y: number } | null>(null);
  const dragOrigin = useRef<{
    id: string; x: number; y: number;
    others: { id: string; x: number; y: number }[];
  } | null>(null);
  const { screenToFlowPosition } = useReactFlow();

  // ---- load versioned layout + workflow list ----
  useEffect(() => {
    void (async () => {
      try {
        const [raw, wfs] = await Promise.all([
          apiGet<WorkbenchLayout>("/api/v1/workbench/layout"),
          apiGet<WorkflowDefinition[]>("/api/v1/workflows"),
        ]);
        const migrated = migrateLayout(raw);
        setLayout(migrated);
        setWorkflows(wfs);
        const initial: Record<string, string> = {};
        for (const w of migrated.widgets) {
          if (w.type === "input") initial[w.id] = String(w.props.defaultValue ?? "");
        }
        setValues(initial);
        setError("");
        // Only enable debounced auto-save after a successful read: otherwise a
        // transient backend error would persist an empty layout over real data.
        setLoaded(true);
      } catch (err) {
        setError(errorMessage(err));
        setLoaded(false);
      }
    })();
  }, []);

  // ---- debounced layout persistence (runtime input values are NOT persisted) ----
  useEffect(() => {
    if (!loaded) return;
    const timer = window.setTimeout(() => {
      void apiSend("/api/v1/workbench/layout", "PUT", layout).catch(() => {});
    }, 800);
    return () => window.clearTimeout(timer);
  }, [layout, loaded]);

  useEffect(() => () => { wsRef.current.forEach((ws) => ws.close()); }, []);

  // ---- run progress over WS (run_id isolated, reconnect replays snapshot) ----
  const connectProgress = useCallback((runId: string, wfId: string) => {
    wsRef.current.get(runId)?.close();
    const ws = new WebSocket(wsUrl(`/ws/run/${runId}/progress`));
    wsRef.current.set(runId, ws);
    ws.onmessage = (event) => {
      let progress: ProgressEvent;
      try { progress = JSON.parse(event.data as string) as ProgressEvent; } catch { return; }
      setRuns((prev) => ({
        ...prev,
        [wfId]: {
          state: progress.state as WidgetRuntime["state"],
          done: progress.done,
          total: progress.total,
          error: progress.error,
          lastNode: progress.lastNode,
          outputs: prev[wfId]?.outputs,
        },
      }));
      if (TERMINAL.includes(progress.state)) {
        terminalRef.current.add(runId);
        ws.close();
        wsRef.current.delete(runId);
        void apiGet<RunRecord>(`/api/v1/runs/${runId}`)
          .then((record) => {
            setRuns((prev) => ({
              ...prev,
              [wfId]: {
                state: progress.state as WidgetRuntime["state"],
                done: progress.done,
                total: progress.total,
                error: record.error,
                lastNode: record.lastNode,
                outputs: (record.result?.outputs as Record<string, unknown>) ?? {},
              },
            }));
            notifyRefresh();
          })
          .catch(() => {});
      }
    };
    ws.onclose = () => {
      wsRef.current.delete(runId);
      if (terminalRef.current.has(runId)) return;
      const count = attemptsRef.current[runId] ?? 0;
      if (count >= 5) return;
      attemptsRef.current[runId] = count + 1;
      window.setTimeout(() => connectProgress(runId, wfId), 600);
    };
  }, []);

  // ---- widget callbacks ----
  const onInput = useCallback((id: string, value: string) => {
    setValues((prev) => ({ ...prev, [id]: value }));
  }, []);

  const onHover = useCallback((id: string, on: boolean) => {
    setHoverId(on ? id : null);
    if (!on) return;
    setPreviews((prev) => {
      if (prev[id]) return prev;
      const widget = layout.widgets.find((w) => w.id === id);
      const wfId = String(widget?.props.workflowId ?? "");
      if (wfId) {
        void apiGet<WorkflowPreview>(`/api/v1/workflows/${wfId}/preview`)
          .then((p) => setPreviews((all) => ({ ...all, [id]: p })))
          .catch(() => {});
      }
      return prev;
    });
  }, [layout.widgets]);

  const onRun = useCallback((widgetId: string) => {
    const widget = layout.widgets.find((w) => w.id === widgetId);
    if (!widget) return;
    const wfId = String(widget.props.workflowId ?? "");
    if (!wfId) { setError("该工作流按钮未绑定工作流"); return; }
    const current = runs[wfId];
    if (current?.state === "running" || current?.state === "pending") return;

    const overrides: Record<string, unknown> = {};
    for (const edge of layout.edges) {
      if (edge.to.widgetId !== widgetId || edge.binding.kind !== "input" || !edge.binding.field) continue;
      const source = layout.widgets.find((w) => w.id === edge.from.widgetId);
      if (!source) continue;
      const raw = values[source.id] ?? String(source.props.defaultValue ?? "");
      overrides[edge.binding.field] =
        edge.binding.fieldType === "number" && raw !== "" ? Number(raw) : raw;
    }
    void (async () => {
      try {
        const response = await apiSend<ExecuteResponse>(
          `/api/v1/workflows/${wfId}/execute`, "POST", { overrides },
        );
        setRuns((prev) => ({ ...prev, [wfId]: { state: "running", done: 0, total: 0 } }));
        setError("");
        connectProgress(response.runId, wfId);
      } catch (err) {
        setError(errorMessage(err));
      }
    })();
  }, [layout.widgets, layout.edges, runs, values, connectProgress]);

  // ---- derive display content from bound edges + runtime ----
  const resolveDisplay = useCallback((widget: Widget) => {
    const bound = layout.edges.filter(
      (e) => e.to.widgetId === widget.id && (e.binding.kind === "result" || e.binding.kind === "state"),
    );
    let value = "";
    let displayError = "";
    for (const edge of bound) {
      const source = layout.widgets.find((w) => w.id === edge.from.widgetId);
      if (!source) continue;
      const runtime = runs[String(source.props.workflowId ?? "")];
      // Failure replaces normal output and is forwarded to the bound display.
      if (runtime?.state === "failed" && runtime.error) {
        displayError = `失败信息（替代结果，来自最后失败节点）：${runtime.error}`;
        continue;
      }
      const outputs = runtime?.outputs ?? {};
      const picked = edge.binding.field
        ? outputs[edge.binding.field]
        : Object.keys(outputs).length === 1
          ? Object.values(outputs)[0]
          : outputs;
      if (picked !== undefined && Object.keys(outputs).length > 0) {
        value += `${value ? "\n" : ""}${stringify(picked)}`;
      }
    }
    return { displayValue: value, displayError };
  }, [layout.edges, layout.widgets, runs]);

  const listItems = useMemo(() =>
    layout.widgets
      .filter((w) => w.type === "workflow_button")
      .map((w) => {
        const runtime = runs[String(w.props.workflowId ?? "")];
        return {
          name: String(w.props.name ?? "工作流"),
          state: runtime?.state ?? "idle",
          progress: runtime && runtime.state !== "idle"
            ? (runtime.state === "failed" ? "失败" : `执行中 ${runtime.done}/${runtime.total}`)
            : "待运行",
        };
      }),
  [layout.widgets, runs]);

  // `selected` MUST be part of the controlled nodes: without it xyflow can never
  // mark a node as selected, which is why clicking a widget did nothing before.
  const nodes = useMemo<WidgetNode[]>(() => layout.widgets.map((w) => {
    const { displayValue, displayError } = resolveDisplay(w);
    return {
      id: w.id,
      type: "widget",
      position: { x: w.bounds.x, y: w.bounds.y },
      style: { width: w.bounds.width, height: w.bounds.height },
      selected: selectedIds.includes(w.id),
      data: {
        widget: w,
        runtime: w.type === "workflow_button" ? runs[String(w.props.workflowId ?? "")] : undefined,
        displayValue,
        displayError,
        listItems: w.type === "list" ? listItems : undefined,
        inputValue: values[w.id],
        preview: previews[w.id],
        onInput,
        onRun,
        onHover,
      },
    };
  }), [layout.widgets, resolveDisplay, runs, listItems, values, previews, selectedIds, onInput, onRun, onHover]);

  const flowEdges = useMemo<FlowEdge[]>(() => layout.edges.map((e) => ({
    id: e.id,
    source: e.from.widgetId,
    target: e.to.widgetId,
    label: e.binding.field || (e.binding.kind === "input" ? "入参" : e.binding.kind === "state" ? "状态" : "结果"),
    style: { stroke: e.binding.kind === "input" ? "#93c5fd" : "#fca5a5", strokeWidth: 2 },
  })), [layout.edges]);

  // ---- canvas changes map back to widget bounds (xyflow v13 changesets) ----
  const onNodesChange = (changes: NodeChangeset<WidgetNode>) => {
    const selects = changes.getByType("select");
    if (selects.length) {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        for (const change of selects) {
          if (change.selected) next.add(change.id); else next.delete(change.id);
        }
        return [...next];
      });
    }
    const positions = new Map<string, { x: number; y: number }>();
    const removed = new Set<string>();
    for (const change of changes) {
      if (change.type === "position" && change.position) positions.set(change.id, change.position);
      if (change.type === "remove") removed.add(change.id);
    }
    if (positions.size === 0 && removed.size === 0) return;
    setLayout((prev) => ({
      ...prev,
      widgets: prev.widgets
        .filter((w) => !removed.has(w.id))
        .map((w) => {
          const position = positions.get(w.id);
          return position ? { ...w, bounds: { ...w.bounds, x: position.x, y: position.y } } : w;
        }),
      edges: removed.size
        ? prev.edges.filter((e) => !removed.has(e.from.widgetId) && !removed.has(e.to.widgetId))
        : prev.edges,
    }));
  };
  const onEdgesChange = (changes: EdgeChangeset<FlowEdge>) => {
    const removed = new Set<string>();
    for (const change of changes) if (change.type === "remove") removed.add(change.id);
    if (removed.size) {
      setLayout((prev) => ({ ...prev, edges: prev.edges.filter((e) => !removed.has(e.id)) }));
    }
  };

  const onNodeDragStart = (_: MouseEvent | TouchEvent, node: WidgetNode) => {
    const dragged = layout.widgets.find((w) => w.id === node.id);
    if (!dragged) return;
    const group = dragged.groupId;
    dragOrigin.current = {
      id: dragged.id,
      x: node.position.x,
      y: node.position.y,
      others: group
        ? layout.widgets.filter((w) => w.groupId === group && w.id !== dragged.id)
          .map((w) => ({ id: w.id, x: w.bounds.x, y: w.bounds.y }))
        : [],
    };
  };
  const onNodeDrag = (_: MouseEvent | TouchEvent, node: WidgetNode) => {
    const origin = dragOrigin.current;
    if (!origin || origin.id !== node.id || origin.others.length === 0) return;
    const dx = node.position.x - origin.x;
    const dy = node.position.y - origin.y;
    setLayout((prev) => ({
      ...prev,
      widgets: prev.widgets.map((w) => {
        const start = origin.others.find((o) => o.id === w.id);
        return start ? { ...w, bounds: { ...w.bounds, x: start.x + dx, y: start.y + dy } } : w;
      }),
    }));
  };

  // ---- connection binding dialog ----
  const onConnect = (connection: Connection) => {
    const source = layout.widgets.find((w) => w.id === connection.source);
    const target = layout.widgets.find((w) => w.id === connection.target);
    if (!source || !target) return;
    const isInput = target.type === "workflow_button" && (source.type === "input" || source.type === "image_display");
    const isResult = source.type === "workflow_button" &&
      ["text_display", "image_display", "list"].includes(target.type);
    if (!isInput && !isResult) {
      setError("连线方向不合法：输入框/图片 → 工作流（入参），工作流 → 展示组件（结果）");
      return;
    }
    const kind: Edge["binding"]["kind"] = isInput ? "input" : target.type === "list" ? "state" : "result";
    setDialog({ source: source.id, target: target.id, kind });
    setField("");
    setFieldKind(target.type === "image_display" ? "url" : target.type === "list" ? "state" : "string");
    setError("");
  };

  const dialogWidgets = dialog
    ? {
      source: layout.widgets.find((w) => w.id === dialog.source)!,
      target: layout.widgets.find((w) => w.id === dialog.target)!,
    }
    : null;

  const candidateFields = useMemo(() => {
    if (!dialog || dialog.kind !== "input" || !dialogWidgets) return [];
    const wfId = String(dialogWidgets.target.props.workflowId ?? "");
    const wf = workflows.find((w) => w.id === wfId);
    const names = new Map<string, FieldKind>();
    for (const node of wf?.nodes ?? []) {
      for (const param of node.params) {
        names.set(param.name, inferFieldKind(param.name, param.value));
      }
    }
    return [...names.entries()].map(([name, kind]) => ({ name, kind }));
  }, [dialog, dialogWidgets, workflows]);

  const confirmBinding = () => {
    if (!dialog || !dialogWidgets) return;
    const { source, target } = dialogWidgets;
    const reason = checkConnection(source, target, field, fieldKind);
    if (reason) { setError(reason); return; }
    const edge: Edge = {
      id: uid("edge"),
      from: { widgetId: source.id, port: "default" },
      to: { widgetId: target.id, port: "default" },
      binding: { kind: dialog.kind, field: field || null, fieldType: fieldKind },
    };
    setLayout((prev) => ({ ...prev, edges: [...prev.edges, edge] }));
    setDialog(null);
    setError("");
    setNotice("连线已建立（绑定类型校验通过）");
  };

  // ---- editing helpers ----
  const addWidgetAt = (
    type: WidgetType,
    position: { x: number; y: number },
    props?: Record<string, unknown>,
  ) => {
    const base = newWidget(type, layout.widgets.length, props ? { props } : undefined);
    const widget: Widget = { ...base, bounds: { ...base.bounds, x: position.x, y: position.y } };
    setLayout((prev) => ({ ...prev, widgets: [...prev.widgets, widget] }));
    if (type === "input") setValues((v) => ({ ...v, [widget.id]: String(widget.props.defaultValue ?? "") }));
    setSelectedIds([widget.id]);
    setNotice(`已添加${WIDGET_LABELS[type]}`);
  };

  const pickerGroups = useMemo<PickerGroup[]>(() => [
    {
      id: "builtin",
      name: "常用 · 内置组件",
      items: ADDABLE.map((type) => ({
        key: `widget:${type}`,
        name: WIDGET_LABELS[type],
        description: WIDGET_DESCRIPTIONS[type],
        icon: <WidgetIcon type={type} />,
        group: "内置",
      })),
    },
    {
      id: "workflow",
      name: "工作流",
      items: workflows.map((wf) => ({
        key: `workflow:${wf.id}`,
        name: wf.name,
        description: `作为工作流按钮加入画布 · ${wf.nodes.length} 个节点`,
        icon: <Play size={14} />,
        group: "工作流按钮",
      })),
    },
    {
      id: "extensible",
      name: "扩展来源",
      defaultCollapsed: true,
      items: [{
        key: "__reserved__",
        name: "后续通过动态 API / 插件注册的组件",
        description: "分组结构已按来源解耦，新组件只需追加到对应分组即可显示",
        icon: <GitBranch size={14} />,
        disabled: true,
        hint: "预留占位，当前不可添加",
      }],
    },
  ], [workflows]);

  const handlePick = (item: PickerItem) => {
    if (!pickerAt || item.disabled) return;
    const position = screenToFlowPosition(pickerAt);
    if (item.key.startsWith("widget:")) {
      addWidgetAt(item.key.slice(7) as WidgetType, position);
      return;
    }
    if (item.key.startsWith("workflow:")) {
      const wfId = item.key.slice(9);
      const wf = workflows.find((w) => w.id === wfId);
      addWidgetAt("workflow_button", position, {
        name: wf?.name ?? "工作流", workflowId: wfId, label: "工作流按钮",
      });
    }
  };

  const selectedWidgets = useMemo(
    () => layout.widgets.filter((w) => selectedIds.includes(w.id)),
    [layout.widgets, selectedIds],
  );
  const selected = selectedWidgets[0] ?? null;

  const patchWidget = (id: string, patch: Partial<Widget>) => {
    setLayout((prev) => ({
      ...prev,
      widgets: prev.widgets.map((w) => (w.id === id ? { ...w, ...patch } : w)),
    }));
  };
  const patchProps = (id: string, patch: Record<string, unknown>) => {
    const widget = layout.widgets.find((w) => w.id === id);
    if (widget) patchWidget(id, { props: { ...widget.props, ...patch } });
  };

  const removeSelected = () => {
    if (!selectedIds.length) return;
    const ids = new Set(selectedIds);
    setLayout((prev) => ({
      ...prev,
      widgets: prev.widgets.filter((w) => !ids.has(w.id)),
      edges: prev.edges.filter((e) => !ids.has(e.from.widgetId) && !ids.has(e.to.widgetId)),
    }));
    setSelectedIds([]);
    setNotice(`已删除 ${ids.size} 个组件`);
  };

  const copySelection = () => {
    const ids = new Set(selectedIds);
    const widgets = layout.widgets.filter((w) => ids.has(w.id)).map((w) => ({ ...w, props: { ...w.props } }));
    if (!widgets.length) return;
    setClipboard({
      widgets,
      edges: layout.edges
        .filter((e) => ids.has(e.from.widgetId) && ids.has(e.to.widgetId))
        .map((e) => ({ ...e, binding: { ...e.binding } })),
    });
    setNotice(`已复制 ${widgets.length} 个组件`);
  };

  const cutSelection = () => {
    if (!selectedIds.length) return;
    copySelection();
    removeSelected();
  };

  const pasteClipboard = () => {
    if (!clipboard?.widgets.length) return;
    const anchor = pointerRef.current ? screenToFlowPosition(pointerRef.current) : null;
    const minX = Math.min(...clipboard.widgets.map((w) => w.bounds.x));
    const minY = Math.min(...clipboard.widgets.map((w) => w.bounds.y));
    const dx = anchor ? anchor.x - minX : 40;
    const dy = anchor ? anchor.y - minY : 40;
    const idMap = new Map<string, string>();
    const widgets: Widget[] = clipboard.widgets.map((w) => {
      const id = uid("w");
      idMap.set(w.id, id);
      return {
        ...w, id, groupId: null, props: { ...w.props },
        bounds: { ...w.bounds, x: w.bounds.x + dx, y: w.bounds.y + dy },
      };
    });
    const edges: Edge[] = clipboard.edges.map((e) => ({
      ...e,
      id: uid("edge"),
      from: { ...e.from, widgetId: idMap.get(e.from.widgetId) ?? e.from.widgetId },
      to: { ...e.to, widgetId: idMap.get(e.to.widgetId) ?? e.to.widgetId },
      binding: { ...e.binding },
    }));
    setLayout((prev) => ({
      ...prev,
      widgets: [...prev.widgets, ...widgets],
      edges: [...prev.edges, ...edges],
    }));
    setValues((prev) => {
      const next = { ...prev };
      for (const w of widgets) if (w.type === "input") next[w.id] = String(w.props.defaultValue ?? "");
      return next;
    });
    setSelectedIds(widgets.map((w) => w.id));
    setNotice(`已粘贴 ${widgets.length} 个组件`);
  };

  const groupSelected = () => {
    if (selectedIds.length < 2) return;
    const groupId = uid("grp");
    setLayout((prev) => ({
      ...prev,
      widgets: prev.widgets.map((w) => selectedIds.includes(w.id) ? { ...w, groupId } : w),
    }));
    setNotice("已打组：拖动任一组件同组一起移动");
  };
  const ungroupSelected = () => {
    setLayout((prev) => ({
      ...prev,
      widgets: prev.widgets.map((w) => selectedIds.includes(w.id) ? { ...w, groupId: null } : w),
    }));
  };
  const saveLayout = async () => {
    try {
      await apiSend("/api/v1/workbench/layout", "PUT", layout);
      setNotice("布局已保存（含 schemaVersion 与 edges）");
      setError("");
    } catch (err) { setError(errorMessage(err)); }
  };

  useCanvasShortcuts({
    copy: copySelection,
    cut: cutSelection,
    paste: pasteClipboard,
    remove: removeSelected,
    selectAll: () => setSelectedIds(layout.widgets.map((w) => w.id)),
  });

  const openMenu = (
    event: { preventDefault: () => void; clientX: number; clientY: number },
    nodeId?: string,
  ) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, nodeId });
    if (nodeId && !selectedIds.includes(nodeId)) setSelectedIds([nodeId]);
  };

  const menuEntries: CanvasMenuEntry[] = [
    { kind: "header", label: menu?.nodeId ? "组件操作" : "画布操作" },
    {
      kind: "item", label: "添加组件…", icon: <Plus size={12} />,
      onClick: () => setPickerAt(menu ? { x: menu.x, y: menu.y } : { x: 400, y: 300 }),
    },
    { kind: "separator" },
    { kind: "item", label: "复制", icon: <Copy size={12} />, shortcut: "Ctrl+C", disabled: !selectedIds.length, onClick: copySelection },
    { kind: "item", label: "剪切", icon: <Scissors size={12} />, shortcut: "Ctrl+X", disabled: !selectedIds.length, onClick: cutSelection },
    { kind: "item", label: "粘贴", icon: <ClipboardPaste size={12} />, shortcut: "Ctrl+V", disabled: !clipboard?.widgets.length, onClick: pasteClipboard },
    { kind: "item", label: "删除组件", icon: <Trash2 size={12} />, shortcut: "Del", danger: true, disabled: !selectedIds.length, onClick: removeSelected },
    { kind: "separator" },
    { kind: "item", label: "打组", icon: <Layers size={12} />, disabled: selectedIds.length < 2, onClick: groupSelected },
    { kind: "item", label: "解组", icon: <Unlink size={12} />, disabled: !selectedWidgets.some((w) => w.groupId), onClick: ungroupSelected },
    { kind: "item", label: "全选", shortcut: "Ctrl+A", disabled: !layout.widgets.length, onClick: () => setSelectedIds(layout.widgets.map((w) => w.id)) },
  ];

  const hoverPreview = hoverId ? previews[hoverId] : null;

  return (
    <div className="flex h-full">
      <div className="relative flex min-w-0 flex-1 flex-col">
        {/* 工具栏：画布操作已迁至右键菜单，这里只保留保存与提示 */}
        <div className="flex flex-wrap items-center gap-2 border-b border-gray-200 px-4 py-2">
          <span className="text-xs text-gray-500">工作台画布</span>
          <span className="text-[11px] text-gray-400">右键画布添加组件 · 左键拖拽框选 · 中键/右键拖拽平移</span>
          <button onClick={() => void saveLayout()} className="ml-auto flex items-center gap-1 rounded-md bg-blue-500 px-2 py-1 text-xs text-white hover:bg-blue-600">
            <Save size={12} /> 保存布局
          </button>
        </div>
        {(notice || error) && (
          <div className={`px-4 py-1 text-xs ${error ? "text-red-600" : "text-green-600"}`}>
            {error || notice}
          </div>
        )}

        {/* 画布 */}
        <div
          className="min-h-0 flex-1"
          onMouseMove={(e) => { pointerRef.current = { x: e.clientX, y: e.clientY }; }}
          onContextMenu={(e) => {
            // xyflow's onPaneContextMenu is swallowed when selectionOnDrag +
            // panOnDrag are both enabled, so own the pane-level event here.
            if ((e.target as HTMLElement).closest(".react-flow__node")) return;
            openMenu(e);
          }}
        >
          <ReactFlow
            nodes={nodes}
            edges={flowEdges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeDragStart={onNodeDragStart}
            onNodeDrag={onNodeDrag}
            onNodeDragStop={() => { dragOrigin.current = null; }}
            onPaneClick={() => setMenu(null)}
            onNodeContextMenu={(e, n) => openMenu(e, n.id)}
            {...CANVAS_SELECTION_PROPS}
            fitView
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>

        {/* hover 节点信息（统一预览接口） */}
        {hoverId && (
          <div className="pointer-events-none absolute right-4 top-16 z-10 w-64 rounded-md border border-gray-200 bg-white/95 p-3 text-xs shadow-md">
            <div className="font-medium">{hoverPreview?.name ?? "节点信息"}</div>
            <div className="mt-1 text-gray-400">
              {hoverPreview ? `${hoverPreview.nodeCount} 节点 · 最近运行 ${hoverPreview.lastRunState ?? "无"}` : "加载预览中…"}
            </div>
            {hoverPreview && <div className="mt-1 text-gray-600">{hoverPreview.nodes.join(" → ")}</div>}
          </div>
        )}
      </div>

      {/* 属性面板 */}
      <aside className="w-64 shrink-0 overflow-auto border-l border-gray-200 bg-white p-4">
        <h2 className="text-sm font-semibold">组件属性</h2>
        {!selected ? (
          <p className="mt-2 text-xs leading-5 text-gray-400">
            点击或框选组件后可编辑属性；右键画布可添加组件、复制/剪切/粘贴/删除。
          </p>
        ) : (
          <div className="mt-3 space-y-3">
            <div className="text-xs text-gray-500">
              {WIDGET_LABELS[selected.type]} · {selected.id.slice(0, 12)}
              {selectedWidgets.length > 1 && (
                <span className="ml-1 rounded bg-blue-50 px-1 text-blue-500">已选 {selectedWidgets.length} 个</span>
              )}
            </div>
            {selected.type === "label" && (
              <TextField label="标签文本" value={String(selected.props.text ?? "")} onChange={(v) => patchProps(selected.id, { text: v })} />
            )}
            {(selected.type === "input" || selected.type === "text_display" || selected.type === "image_display" || selected.type === "list") && (
              <TextField label="标题" value={String(selected.props.label ?? "")} onChange={(v) => patchProps(selected.id, { label: v })} />
            )}
            {selected.type === "workflow_button" && (
              <TextField label="按钮名称" value={String(selected.props.name ?? "")} onChange={(v) => patchProps(selected.id, { name: v })} />
            )}
            {selected.type === "input" && (
              <TextField label="默认值" value={String(selected.props.defaultValue ?? "")} onChange={(v) => {
                patchProps(selected.id, { defaultValue: v });
                setValues((prev) => ({ ...prev, [selected.id]: v }));
              }} />
            )}
            {selected.type === "workflow_button" && (
              <div>
                <label className="mb-1 block text-xs text-gray-500">绑定工作流</label>
                <select
                  value={String(selected.props.workflowId ?? "")}
                  onChange={(e) => patchProps(selected.id, { workflowId: e.target.value })}
                  className="w-full rounded border border-gray-200 px-2 py-1.5 text-xs"
                >
                  <option value="">未绑定</option>
                  {workflows.map((wf) => <option key={wf.id} value={wf.id}>{wf.name}</option>)}
                </select>
              </div>
            )}
            <div className="grid grid-cols-2 gap-2">
              <TextField label="宽度" value={String(selected.bounds.width)}
                onChange={(v) => patchWidget(selected.id, { bounds: { ...selected.bounds, width: Number(v) || 220 } })} />
              <TextField label="高度" value={String(selected.bounds.height)}
                onChange={(v) => patchWidget(selected.id, { bounds: { ...selected.bounds, height: Number(v) || 110 } })} />
              <TextField label="位置 X" value={String(Math.round(selected.bounds.x))}
                onChange={(v) => patchWidget(selected.id, { bounds: { ...selected.bounds, x: Number(v) || 0 } })} />
              <TextField label="位置 Y" value={String(Math.round(selected.bounds.y))}
                onChange={(v) => patchWidget(selected.id, { bounds: { ...selected.bounds, y: Number(v) || 0 } })} />
            </div>
            <div className="flex flex-wrap gap-1">
              <button onClick={groupSelected} disabled={selectedIds.length < 2} className="flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs hover:bg-gray-50 disabled:text-gray-300">
                <Layers size={12} /> 打组
              </button>
              <button onClick={ungroupSelected} className="flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs hover:bg-gray-50">
                <Unlink size={12} /> 解组
              </button>
              <button onClick={removeSelected} className="flex items-center gap-1 rounded border border-red-200 px-2 py-1 text-xs text-red-500 hover:bg-red-50">
                <Trash2 size={12} /> 删除
              </button>
            </div>
          </div>
        )}

        <div className="mt-6 border-t border-gray-100 pt-4">
          <h3 className="flex items-center gap-1 text-xs font-semibold"><Link2 size={12} /> 连线绑定 ({layout.edges.length})</h3>
          <p className="mt-1 text-[10px] leading-4 text-gray-400">
            输入框/图片 → 工作流按钮 = 覆盖同名入参（仅本次运行）；工作流按钮 → 展示组件 = 结果/状态。图片框只接受 url 字符串。
          </p>
          <div className="mt-2 space-y-1">
            {layout.edges.map((edge) => {
              const from = layout.widgets.find((w) => w.id === edge.from.widgetId);
              const to = layout.widgets.find((w) => w.id === edge.to.widgetId);
              return (
                <div key={edge.id} className="flex items-center justify-between rounded border border-gray-100 px-2 py-1 text-[11px]">
                  <span className="truncate">
                    {from ? String(from.props.name ?? WIDGET_LABELS[from.type]) : "?"} → {to ? String(to.props.name ?? WIDGET_LABELS[to.type]) : "?"}
                    <span className="ml-1 text-gray-400">{edge.binding.field ?? edge.binding.kind}</span>
                  </span>
                  <button
                    onClick={() => setLayout((prev) => ({ ...prev, edges: prev.edges.filter((e) => e.id !== edge.id) }))}
                    className="text-red-400 hover:text-red-600"
                    title="删除连线"
                  >×</button>
                </div>
              );
            })}
            {layout.edges.length === 0 && <div className="text-[11px] text-gray-400">拖动组件端口即可连线</div>}
          </div>
        </div>
      </aside>

      {/* 画布右键菜单 */}
      {menu && (
        <CanvasContextMenu x={menu.x} y={menu.y} entries={menuEntries} onClose={() => setMenu(null)} />
      )}

      {/* 分组 + 搜索的组件选择弹框，按右键点击位置落点 */}
      {pickerAt && (
        <GroupedPickerModal
          title="添加组件"
          subtitle="按来源分组 · 后续新增组件只需注册到对应分组"
          placeholder="搜索组件…"
          groups={pickerGroups}
          onPick={handlePick}
          onClose={() => setPickerAt(null)}
        />
      )}

      {/* 连线绑定对话框（含类型校验） */}
      {dialog && dialogWidgets && (
        <div className="xore-modal fixed inset-0 z-50 flex items-center justify-center bg-black/20" onClick={() => setDialog(null)}>
          <div className="w-80 rounded-lg border border-gray-200 bg-white p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-sm font-semibold">配置连线绑定</h3>
            <p className="mt-1 text-xs text-gray-500">
              {WIDGET_LABELS[dialogWidgets.source.type]} → {WIDGET_LABELS[dialogWidgets.target.type]}
              （{dialog.kind === "input" ? "覆盖入参" : dialog.kind === "state" ? "状态集合" : "展示结果"}）
            </p>
            {dialog.kind === "input" ? (
              <div className="mt-3">
                <label className="mb-1 block text-xs text-gray-500">工作流入参</label>
                <select
                  value={field}
                  onChange={(e) => {
                    setField(e.target.value);
                    setFieldKind(candidateFields.find((f) => f.name === e.target.value)?.kind ?? "string");
                  }}
                  className="w-full rounded border border-gray-200 px-2 py-1.5 text-xs"
                >
                  <option value="">请选择入参名</option>
                  {candidateFields.map((f) => <option key={f.name} value={f.name}>{f.name} · {f.kind}</option>)}
                </select>
                {candidateFields.length === 0 && (
                  <p className="mt-1 text-[11px] text-gray-400">该工作流节点尚未声明入参，可直接填写参数名</p>
                )}
                {candidateFields.length === 0 && (
                  <input
                    value={field}
                    onChange={(e) => setField(e.target.value)}
                    placeholder="参数名"
                    className="mt-2 w-full rounded border border-gray-200 px-2 py-1.5 text-xs"
                  />
                )}
              </div>
            ) : (
              <div className="mt-3">
                <label className="mb-1 block text-xs text-gray-500">结果字段（留空 = 整体结果）</label>
                <input
                  value={field}
                  onChange={(e) => setField(e.target.value)}
                  placeholder="如 file_url"
                  className="w-full rounded border border-gray-200 px-2 py-1.5 text-xs"
                />
              </div>
            )}
            <div className="mt-3">
              <label className="mb-1 block text-xs text-gray-500">字段类型（绑定时校验）</label>
              <select
                value={fieldKind}
                onChange={(e) => setFieldKind(e.target.value as FieldKind)}
                className="w-full rounded border border-gray-200 px-2 py-1.5 text-xs"
              >
                {["string", "number", "url", "object", "array", "state"].map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </div>
            {error && <div className="mt-2 text-xs text-red-600">{error}</div>}
            <div className="mt-4 flex gap-2">
              <button onClick={confirmBinding} className="rounded bg-blue-500 px-3 py-1.5 text-xs text-white hover:bg-blue-600">确认连线</button>
              <button onClick={() => setDialog(null)} className="rounded border border-gray-200 px-3 py-1.5 text-xs">取消</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function TextField({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <div>
      <label className="mb-1 block text-xs text-gray-500">{label}</label>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded border border-gray-200 px-2 py-1.5 text-xs outline-none focus:border-blue-400"
      />
    </div>
  );
}
