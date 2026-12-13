import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ReactFlow, Background, Controls } from "@xyflow/react";
import type { Connection, Edge as FlowEdge, EdgeChangeset, NodeChangeset } from "@xyflow/react";
import { Plus, Save, Trash2, Link2, Layers, Unlink } from "lucide-react";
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

const nodeTypes = { widget: CanvasWidget };
const TERMINAL = ["success", "failed", "cancelled"];

function stringify(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  try { return JSON.stringify(value, null, 2); } catch { return String(value); }
}

export function Workbench() {
  const [layout, setLayout] = useState<WorkbenchLayout>({
    schemaVersion: WIDGET_SCHEMA_VERSION, widgets: [], edges: [],
  });
  const [workflows, setWorkflows] = useState<WorkflowDefinition[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [runs, setRuns] = useState<Record<string, WidgetRuntime>>({});
  const [previews, setPreviews] = useState<Record<string, WorkflowPreview>>({});
  const [hoverId, setHoverId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [dialog, setDialog] = useState<{ source: string; target: string; kind: Edge["binding"]["kind"] } | null>(null);
  const [field, setField] = useState("");
  const [fieldKind, setFieldKind] = useState<FieldKind>("string");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [buttonChoice, setButtonChoice] = useState("");
  const wsRef = useRef<Map<string, WebSocket>>(new Map());
  const terminalRef = useRef<Set<string>>(new Set());
  const attemptsRef = useRef<Record<string, number>>({});
  const dragOrigin = useRef<{
    id: string; x: number; y: number;
    others: { id: string; x: number; y: number }[];
  } | null>(null);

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

  const nodes = useMemo<WidgetNode[]>(() => layout.widgets.map((w) => {
    const { displayValue, displayError } = resolveDisplay(w);
    return {
      id: w.id,
      type: "widget",
      position: { x: w.bounds.x, y: w.bounds.y },
      style: { width: w.bounds.width, height: w.bounds.height },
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
  }), [layout.widgets, resolveDisplay, runs, listItems, values, previews, onInput, onRun, onHover]);

  const flowEdges = useMemo<FlowEdge[]>(() => layout.edges.map((e) => ({
    id: e.id,
    source: e.from.widgetId,
    target: e.to.widgetId,
    label: e.binding.field || (e.binding.kind === "input" ? "入参" : e.binding.kind === "state" ? "状态" : "结果"),
    style: { stroke: e.binding.kind === "input" ? "#93c5fd" : "#fca5a5", strokeWidth: 2 },
  })), [layout.edges]);

  // ---- canvas changes map back to widget bounds (xyflow v13 changesets) ----
  const onNodesChange = (changes: NodeChangeset<WidgetNode>) => {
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
  const addWidget = (type: WidgetType) => {
    const widget = newWidget(type, layout.widgets.length);
    setLayout((prev) => ({ ...prev, widgets: [...prev.widgets, widget] }));
    if (type === "input") setValues((v) => ({ ...v, [widget.id]: "" }));
    setNotice(`已添加${WIDGET_LABELS[type]}`);
  };
  const addWorkflowButton = () => {
    if (!buttonChoice) { setError("请先选择工作流"); return; }
    const wf = workflows.find((w) => w.id === buttonChoice);
    const widget = newWidget("workflow_button", layout.widgets.length, {
      props: { name: wf?.name ?? "工作流", workflowId: buttonChoice, label: "工作流按钮" },
    });
    setLayout((prev) => ({ ...prev, widgets: [...prev.widgets, widget] }));
    setNotice(`已添加工作流按钮：${wf?.name}`);
  };
  const selected = layout.widgets.find((w) => w.id === selectedIds[0]) ?? null;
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
  const removeWidget = (id: string) => {
    setLayout((prev) => ({
      ...prev,
      widgets: prev.widgets.filter((w) => w.id !== id),
      edges: prev.edges.filter((e) => e.from.widgetId !== id && e.to.widgetId !== id),
    }));
    setSelectedIds([]);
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

  const hoverPreview = hoverId ? previews[hoverId] : null;

  return (
    <div className="flex h-full">
      <div className="relative flex min-w-0 flex-1 flex-col">
        {/* 工具栏 */}
        <div className="flex flex-wrap items-center gap-2 border-b border-gray-200 px-4 py-2">
          <span className="text-xs text-gray-500">添加组件</span>
          {ADDABLE.map((type) => (
            <button
              key={type}
              onClick={() => addWidget(type)}
              className="rounded-md border border-gray-200 px-2 py-1 text-xs text-gray-600 hover:bg-gray-50"
            >
              {WIDGET_LABELS[type]}
            </button>
          ))}
          <select
            value={buttonChoice}
            onChange={(e) => setButtonChoice(e.target.value)}
            className="rounded-md border border-gray-200 px-2 py-1 text-xs"
          >
            <option value="">选择工作流</option>
            {workflows.map((wf) => <option key={wf.id} value={wf.id}>{wf.name}</option>)}
          </select>
          <button onClick={addWorkflowButton} className="flex items-center gap-1 rounded-md border border-blue-300 bg-blue-50 px-2 py-1 text-xs text-blue-600">
            <Plus size={12} /> 工作流按钮
          </button>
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
        <div className="min-h-0 flex-1">
          <ReactFlow
            nodes={nodes}
            edges={flowEdges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onSelectionChange={({ nodes: picked }) => setSelectedIds(picked.map((n: { id: string }) => n.id))}
            onNodeDragStart={onNodeDragStart}
            onNodeDrag={onNodeDrag}
            onNodeDragStop={() => { dragOrigin.current = null; }}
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
          <p className="mt-2 text-xs text-gray-400">选中组件后可编辑文字、尺寸、绑定工作流；多选可打组同移。</p>
        ) : (
          <div className="mt-3 space-y-3">
            <div className="text-xs text-gray-500">{WIDGET_LABELS[selected.type]} · {selected.id.slice(0, 12)}</div>
            {(selected.type === "label") && (
              <TextField label="标签文本" value={String(selected.props.text ?? "")} onChange={(v) => patchProps(selected.id, { text: v })} />
            )}
            {(selected.type === "input" || selected.type === "text_display" || selected.type === "image_display" || selected.type === "list") && (
              <TextField label="标题" value={String(selected.props.label ?? "")} onChange={(v) => patchProps(selected.id, { label: v })} />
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
              <TextField
                label="宽度"
                value={String(selected.bounds.width)}
                onChange={(v) => patchWidget(selected.id, { bounds: { ...selected.bounds, width: Number(v) || 220 } })}
              />
              <TextField
                label="高度"
                value={String(selected.bounds.height)}
                onChange={(v) => patchWidget(selected.id, { bounds: { ...selected.bounds, height: Number(v) || 110 } })}
              />
            </div>
            <div className="flex flex-wrap gap-1">
              <button onClick={groupSelected} className="flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs hover:bg-gray-50">
                <Layers size={12} /> 打组
              </button>
              <button onClick={ungroupSelected} className="flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs hover:bg-gray-50">
                <Unlink size={12} /> 解组
              </button>
              <button onClick={() => removeWidget(selected.id)} className="flex items-center gap-1 rounded border border-red-200 px-2 py-1 text-xs text-red-500 hover:bg-red-50">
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

      {/* 连线绑定对话框（含类型校验） */}
      {dialog && dialogWidgets && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/20" onClick={() => setDialog(null)}>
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
