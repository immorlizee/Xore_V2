import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DragEvent } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  Controls,
  addEdge,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import type { Edge } from "@xyflow/react";
import {
  Plus, Save, Copy, Scissors, ClipboardPaste, Trash2, GitBranch, Box, MousePointer2,
} from "lucide-react";
import { apiGet, apiSend, errorMessage, notifyRefresh, REFRESH_EVENT } from "../../lib/api";
import type {
  ApiGroup,
  DynamicApi,
  WorkflowDefinition,
  WorkflowNode,
} from "../../types/contracts";
import { WfNode } from "./WfNode";
import type { EditorNode } from "./WfNode";
import { NodeInspector } from "./NodeInspector";
import { CanvasContextMenu } from "../canvas/CanvasContextMenu";
import type { CanvasMenuEntry } from "../canvas/CanvasContextMenu";
import { GroupedPickerModal } from "../canvas/GroupedPickerModal";
import type { PickerGroup, PickerItem } from "../canvas/GroupedPickerModal";
import { useCanvasShortcuts } from "../canvas/useCanvasShortcuts";
import { CANVAS_SELECTION_PROPS } from "../canvas/canvasOptions";
import { allBuiltinGroups, createNodeFromSpec, findSpec, uidNode } from "./nodeCatalog";

const nodeTypes = { wfNode: WfNode };
const DRAG_MIME = "application/xore-node";

type Clipboard = { nodes: WorkflowNode[]; edges: Edge[] };

function asFlowNodes(wf: WorkflowDefinition): EditorNode[] {
  return wf.nodes.map((n) => ({
    id: n.id,
    type: "wfNode",
    position: { x: n.position?.x ?? 0, y: n.position?.y ?? 0 },
    data: { wfNode: n },
  }));
}

function asFlowEdges(wf: WorkflowDefinition): Edge[] {
  return wf.edges.map((e) => ({ id: e.id, source: e.source, target: e.target }));
}

export function WorkflowEditor({ initialWorkflowId }: { initialWorkflowId: string | null }) {
  return (
    <ReactFlowProvider>
      <EditorInner initialWorkflowId={initialWorkflowId} />
    </ReactFlowProvider>
  );
}

function EditorInner({ initialWorkflowId }: { initialWorkflowId: string | null }) {
  const [workflows, setWorkflows] = useState<WorkflowDefinition[]>([]);
  const [workflowId, setWorkflowId] = useState(initialWorkflowId ?? "");
  const [apis, setApis] = useState<DynamicApi[]>([]);
  const [groups, setGroups] = useState<ApiGroup[]>([]);
  const [nodes, setNodes, onNodesChange] = useNodesState<EditorNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [menu, setMenu] = useState<{ x: number; y: number; nodeId?: string } | null>(null);
  const [pickerAt, setPickerAt] = useState<{ x: number; y: number } | null>(null);
  const [clipboard, setClipboard] = useState<Clipboard | null>(null);
  const [modal, setModal] = useState<"existing" | "new" | null>(null);
  const [newName, setNewName] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const pointerRef = useRef<{ x: number; y: number } | null>(null);
  const { screenToFlowPosition } = useReactFlow();

  const loadMeta = useCallback(async () => {
    try {
      const [wfs, apiList, groupList] = await Promise.all([
        apiGet<WorkflowDefinition[]>("/api/v1/workflows"),
        apiGet<DynamicApi[]>("/api/v1/api-dictionary"),
        apiGet<ApiGroup[]>("/api/v1/api-groups"),
      ]);
      setWorkflows(wfs);
      setApis(apiList);
      setGroups(groupList);
      setWorkflowId((current) => current || wfs[0]?.id || "");
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  const loadWorkflow = useCallback(async () => {
    if (!workflowId) {
      setNodes([]);
      setEdges([]);
      return;
    }
    try {
      const wf = await apiGet<WorkflowDefinition>(`/api/v1/workflows/${workflowId}`);
      setNodes(asFlowNodes(wf));
      setEdges(asFlowEdges(wf));
      setSelectedIds([]);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }, [workflowId, setNodes, setEdges]);

  useEffect(() => {
    void loadMeta();
    const handler = () => void loadMeta();
    window.addEventListener(REFRESH_EVENT, handler);
    return () => window.removeEventListener(REFRESH_EVENT, handler);
  }, [loadMeta]);
  useEffect(() => { void loadWorkflow(); }, [loadWorkflow]);

  const selected = nodes.find((n) => n.id === selectedIds[0]) ?? null;

  const groupedApis = useMemo(() => {
    const map = new Map<string, { name: string; apis: DynamicApi[] }>();
    for (const group of groups) map.set(group.id, { name: `分组 · ${group.name}`, apis: [] });
    map.set("__ungrouped__", { name: "未分组", apis: [] });
    for (const api of apis) {
      const key = api.group_id && map.has(api.group_id) ? api.group_id : "__ungrouped__";
      map.get(key)!.apis.push(api);
    }
    return [...map.entries()].filter(([, v]) => v.apis.length > 0 || v.name !== "未分组");
  }, [apis, groups]);

  const disabledReason = (api: DynamicApi): string => {
    if (api.status !== "published") return "未发布 / 草稿 / 禁用";
    if (!api.schema?.inputs?.length || !api.schema?.outputs?.length) return "schema 不完整";
    return "";
  };

  const addNode = (wfNode: WorkflowNode) => {
    setNodes((nds) => [
      ...nds,
      { id: wfNode.id, type: "wfNode", position: wfNode.position, data: { wfNode } },
    ]);
  };

  const makeNode = (type: WorkflowNode["type"], name: string, extra: Partial<WorkflowNode> = {}) => ({
    id: uidNode(),
    type,
    name,
    params: [],
    position: { x: 80, y: 60 },
    ...extra,
  } as WorkflowNode);

  const updateNode = (id: string, patch: Partial<WorkflowNode>) => {
    setNodes((nds) =>
      nds.map((n) =>
        n.id === id ? { ...n, data: { wfNode: { ...n.data.wfNode, ...patch } } } : n,
      ),
    );
  };

  const removeSelected = () => {
    if (!selectedIds.length) return;
    const ids = new Set(selectedIds);
    setNodes((nds) => nds.filter((n) => !ids.has(n.id)));
    setEdges((eds) => eds.filter((e) => !ids.has(e.source) && !ids.has(e.target)));
    setSelectedIds([]);
    setNotice(`已删除 ${ids.size} 个节点`);
  };

  const copySelection = () => {
    const ids = new Set(selectedIds);
    const picked = nodes.filter((n) => ids.has(n.id)).map((n) => ({
      ...n.data.wfNode, params: n.data.wfNode.params.map((p) => ({ ...p })),
    }));
    if (!picked.length) return;
    setClipboard({
      nodes: picked,
      edges: edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => ({ ...e })),
    });
    setNotice(`已复制 ${picked.length} 个节点`);
  };

  const cutSelection = () => {
    if (!selectedIds.length) return;
    copySelection();
    removeSelected();
  };

  const pasteClipboard = () => {
    if (!clipboard?.nodes.length) return;
    const anchor = pointerRef.current ? screenToFlowPosition(pointerRef.current) : null;
    const minX = Math.min(...clipboard.nodes.map((n) => n.position?.x ?? 0));
    const minY = Math.min(...clipboard.nodes.map((n) => n.position?.y ?? 0));
    const dx = anchor ? anchor.x - minX : 40;
    const dy = anchor ? anchor.y - minY : 40;
    const idMap = new Map<string, string>();
    const pasted: WorkflowNode[] = clipboard.nodes.map((n) => {
      const id = uidNode();
      idMap.set(n.id, id);
      return {
        ...n, id, name: `${n.name} 副本`,
        params: n.params.map((p) => ({ ...p })),
        position: { x: (n.position?.x ?? 0) + dx, y: (n.position?.y ?? 0) + dy },
      };
    });
    pasted.forEach((n) => addNode(n));
    const newEdges = clipboard.edges.map((e) => ({
      ...e,
      id: uidNode(),
      source: idMap.get(e.source) ?? e.source,
      target: idMap.get(e.target) ?? e.target,
    }));
    setEdges((eds) => [...eds, ...newEdges]);
    setSelectedIds(pasted.map((n) => n.id));
    setNotice(`已粘贴 ${pasted.length} 个节点`);
  };

  useCanvasShortcuts({
    copy: copySelection,
    cut: cutSelection,
    paste: pasteClipboard,
    remove: removeSelected,
    selectAll: () => setSelectedIds(nodes.map((n) => n.id)),
  });

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    const raw = event.dataTransfer.getData(DRAG_MIME);
    if (!raw) return;
    let payload: { kind: string; apiId?: string };
    try { payload = JSON.parse(raw); } catch { return; }
    if (payload.kind !== "api" || !payload.apiId) return;
    const api = apis.find((a) => a.id === payload.apiId);
    if (!api) return;
    const reason = disabledReason(api);
    if (reason) {
      setError(`拖入被拒绝：${api.name}（${reason}）`);
      return;
    }
    const position = screenToFlowPosition({ x: event.clientX, y: event.clientY });
    addNode(makeNode("api", api.name, { apiId: api.id, position }));
    setNotice(`已加入节点：${api.name}`);
  };

  // ---- grouped + searchable node picker (builtin catalog + dynamic APIs) ----
  const pickerGroups = useMemo<PickerGroup[]>(() => [
    ...allBuiltinGroups().map<PickerGroup>((g) => ({
      id: `catalog:${g.id}`,
      name: `${g.name} · ${g.description}`,
      defaultCollapsed: g.defaultCollapsed,
      items: g.specs.map((spec) => {
        const Icon = spec.icon;
        return {
          key: `builtin:${spec.key}`,
          name: spec.name,
          description: spec.description,
          icon: <Icon size={14} />,
          group: g.name,
        };
      }),
    })),
    ...groupedApis.map<PickerGroup>(([key, group]) => ({
      id: `api:${key}`,
      name: `动态 API · ${group.name}`,
      items: group.apis.map((api) => {
        const reason = disabledReason(api);
        return {
          key: `api:${api.id}`,
          name: api.name,
          description: `${api.slug} · ${api.schema?.inputs?.length ?? 0} 入参 / ${api.schema?.outputs?.length ?? 0} 出参`,
          icon: <Box size={14} />,
          disabled: Boolean(reason),
          hint: reason || undefined,
          group: "动态 API",
        };
      }),
    })),
    {
      id: "extensible", name: "扩展来源", defaultCollapsed: true,
      items: [{
        key: "__reserved__", name: "通过代码模块 / 插件注册的节点",
        description: "分组结构已解耦，调用 registerNodeGroup() 即可注入新节点来源",
        icon: <GitBranch size={14} />, disabled: true, hint: "预留占位",
      }],
    },
  ], [groupedApis]);

  const handlePick = (item: PickerItem) => {
    if (!pickerAt || item.disabled) return;
    const position = screenToFlowPosition(pickerAt);
    if (item.key.startsWith("api:")) {
      const api = apis.find((a) => a.id === item.key.slice(4));
      if (!api) return;
      const reason = disabledReason(api);
      if (reason) { setError(`添加被拒绝：${api.name}（${reason}）`); return; }
      addNode(makeNode("api", api.name, { apiId: api.id, position }));
      setNotice(`已加入节点：${api.name}`);
      return;
    }
    if (item.key.startsWith("builtin:")) {
      const spec = findSpec(item.key.slice(8));
      if (!spec) return;
      if (spec.dispatch === "subworkflow") { setModal("existing"); return; }
      addNode(createNodeFromSpec(spec, position));
      setNotice(`已加入节点：${spec.name}`);
    }
  };

  const openMenu = (
    event: { preventDefault: () => void; clientX: number; clientY: number },
    nodeId?: string,
  ) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, nodeId });
    if (nodeId && !selectedIds.includes(nodeId)) setSelectedIds([nodeId]);
  };

  const menuEntries: CanvasMenuEntry[] = [
    { kind: "header", label: menu?.nodeId ? "节点操作" : "画布操作" },
    {
      kind: "item", label: "添加节点…", icon: <Plus size={12} />,
      onClick: () => setPickerAt(menu ? { x: menu.x, y: menu.y } : { x: 400, y: 300 }),
    },
    { kind: "separator" },
    { kind: "item", label: "复制", icon: <Copy size={12} />, shortcut: "Ctrl+C", disabled: !selectedIds.length, onClick: copySelection },
    { kind: "item", label: "剪切", icon: <Scissors size={12} />, shortcut: "Ctrl+X", disabled: !selectedIds.length, onClick: cutSelection },
    { kind: "item", label: "粘贴", icon: <ClipboardPaste size={12} />, shortcut: "Ctrl+V", disabled: !clipboard?.nodes.length, onClick: pasteClipboard },
    { kind: "item", label: "删除节点", icon: <Trash2 size={12} />, shortcut: "Del", danger: true, disabled: !selectedIds.length, onClick: removeSelected },
    { kind: "item", label: "全选", icon: <MousePointer2 size={12} />, shortcut: "Ctrl+A", disabled: !nodes.length, onClick: () => setSelectedIds(nodes.map((n) => n.id)) },
    { kind: "separator" },
    { kind: "item", label: "添加子工作流", icon: <GitBranch size={12} />, onClick: () => setModal("existing") },
    { kind: "item", label: "新建为子工作流 → 加入画布", icon: <Plus size={12} />, onClick: () => setModal("new") },
  ];

  const createSubworkflow = async () => {
    if (!workflowId || !newName.trim()) return;
    try {
      const result = await apiSend<{ node: WorkflowNode; childWorkflowId: string }>(
        `/api/v1/workflows/${workflowId}/subworkflows`,
        "POST",
        { name: newName.trim() },
      );
      addNode(result.node);
      setModal(null);
      setNewName("");
      setNotice("子工作流已创建，并立即插入引用节点");
      notifyRefresh();
      await loadMeta();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const save = async () => {
    if (!workflowId) {
      setError("请先新建或选择一个工作流");
      return;
    }
    const payload = {
      nodes: nodes.map((n) => ({
        ...n.data.wfNode,
        position: { x: n.position.x, y: n.position.y },
      })),
      edges: edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: null,
        targetHandle: null,
      })),
    };
    try {
      await apiSend(`/api/v1/workflows/${workflowId}`, "PUT", payload);
      setNotice("编排已保存");
      setError("");
      notifyRefresh();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const createWorkflow = async () => {
    const name = window.prompt("新工作流名称");
    if (!name?.trim()) return;
    try {
      const wf = await apiSend<WorkflowDefinition>("/api/v1/workflows", "POST", { name: name.trim() });
      await loadMeta();
      setWorkflowId(wf.id);
      setNodes([]);
      setEdges([]);
      notifyRefresh();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="flex h-full">
      {/* 左栏：节点字典（只做字典展示与拖入，画布操作一律走右键菜单） */}
      <aside className="flex w-56 shrink-0 flex-col border-r border-gray-200 bg-gray-50">
        <div className="border-b border-gray-200 p-3">
          <h2 className="text-sm font-semibold">节点字典</h2>
          <p className="mt-1 text-[11px] leading-4 text-gray-400">
            拖入画布，或右键画布 →「添加节点」按分组搜索添加（按发布状态置灰）
          </p>
        </div>
        <div className="flex-1 overflow-auto p-3">
          {groupedApis.map(([key, group]) => (
            <div key={key} className="mb-4">
              <div className="mb-2 text-[11px] text-gray-400">{group.name}</div>
              <div className="space-y-2">
                {group.apis.map((api) => {
                  const reason = disabledReason(api);
                  return (
                    <div
                      key={api.id}
                      draggable={!reason}
                      onDragStart={(e) => {
                        e.dataTransfer.setData(DRAG_MIME, JSON.stringify({ kind: "api", apiId: api.id }));
                        e.dataTransfer.effectAllowed = "move";
                      }}
                      title={reason ? `置灰：${reason}` : `拖入画布：${api.name} (${api.slug})`}
                      className={`rounded-md border px-3 py-2 text-xs ${
                        reason
                          ? "cursor-not-allowed border-gray-200 bg-gray-100 text-gray-400"
                          : "cursor-grab border-gray-300 bg-white text-gray-700 hover:border-blue-400"
                      }`}
                    >
                      {api.name}
                      {reason && <div className="mt-0.5 text-[10px]">{reason}</div>}
                    </div>
                  );
                })}
                {group.apis.length === 0 && <div className="text-[11px] text-gray-300">暂无节点</div>}
              </div>
            </div>
          ))}
        </div>
        <div className="border-t border-gray-200 p-3 text-[10px] leading-4 text-gray-400">
          画布：右键添加 · 左键拖拽框选 · Ctrl+C/X/V · Del
        </div>
      </aside>

      {/* 中栏：画布 */}
      <div className="relative flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-gray-200 px-3 py-2">
          <span className="text-xs text-gray-500">工作流编排</span>
          <select
            value={workflowId}
            onChange={(e) => setWorkflowId(e.target.value)}
            className="rounded border border-gray-200 px-2 py-1 text-xs"
          >
            <option value="">选择工作流</option>
            {workflows.map((wf) => <option key={wf.id} value={wf.id}>{wf.name}</option>)}
          </select>
          <button onClick={() => void createWorkflow()} className="flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs hover:bg-gray-50">
            <Plus size={12} /> 新建工作流
          </button>
          <button onClick={() => void save()} className="flex items-center gap-1 rounded bg-blue-500 px-2 py-1 text-xs text-white hover:bg-blue-600">
            <Save size={12} /> 保存编排
          </button>
          {notice && <span className="truncate text-xs text-green-600">{notice}</span>}
          {error && <span className="truncate text-xs text-red-600" title={error}>{error}</span>}
        </div>
        <div
          className="min-h-0 flex-1"
          onDrop={onDrop}
          onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = "move"; }}
          onMouseMove={(e) => { pointerRef.current = { x: e.clientX, y: e.clientY }; }}
          onContextMenu={(e) => {
            if ((e.target as HTMLElement).closest(".react-flow__node")) return;
            openMenu(e);
          }}
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={(c) => setEdges((eds) => addEdge({ ...c, id: uidNode() }, eds))}
            onSelectionChange={({ nodes: picked }) => setSelectedIds(picked.map((n) => n.id))}
            onPaneClick={() => setMenu(null)}
            onNodeContextMenu={(e, n) => openMenu(e, n.id)}
            {...CANVAS_SELECTION_PROPS}
            fitView
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
      </div>

      {/* 右栏：schema / catalog 驱动配置 */}
      <aside className="w-64 shrink-0 border-l border-gray-200 bg-white">
        <NodeInspector
          node={selected}
          selectedCount={selectedIds.length}
          apis={apis}
          workflows={workflows}
          onChange={(patch) => selectedIds.length === 1 && updateNode(selectedIds[0], patch)}
        />
      </aside>

      {/* 画布右键菜单 */}
      {menu && (
        <CanvasContextMenu x={menu.x} y={menu.y} entries={menuEntries} onClose={() => setMenu(null)} />
      )}

      {/* 分组 + 搜索的节点选择弹框，按右键点击位置落点 */}
      {pickerAt && (
        <GroupedPickerModal
          title="添加节点"
          subtitle="内置节点按 n8n 风格分组 · 动态 API 按发布状态置灰"
          placeholder="搜索节点…"
          groups={pickerGroups}
          onPick={handlePick}
          onClose={() => setPickerAt(null)}
        />
      )}

      {/* 子工作流弹窗 */}
      {modal && (
        <div className="xore-modal fixed inset-0 z-50 flex items-center justify-center bg-black/20" onClick={() => setModal(null)}>
          <div className="w-80 rounded-lg border border-gray-200 bg-white p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-sm font-semibold">
              {modal === "existing" ? "添加子工作流" : "新建为子工作流"}
            </h3>
            {modal === "existing" ? (
              <div className="mt-3 max-h-60 space-y-1 overflow-auto">
                {workflows.filter((wf) => wf.id !== workflowId).map((wf) => (
                  <button
                    key={wf.id}
                    onClick={() => {
                      const position = menu ? screenToFlowPosition({ x: menu.x, y: menu.y }) : { x: 80, y: 60 };
                      addNode(makeNode("subworkflow", wf.name, { refWorkflowId: wf.id, position }));
                      setModal(null);
                    }}
                    className="block w-full rounded border border-gray-200 px-3 py-2 text-left text-xs hover:bg-blue-50"
                  >
                    {wf.name}<span className="ml-2 text-gray-400">{wf.id}</span>
                  </button>
                ))}
                {workflows.filter((wf) => wf.id !== workflowId).length === 0 && (
                  <div className="text-xs text-gray-400">暂无其它工作流，可先「新建工作流」或改用新建子工作流。</div>
                )}
                <button onClick={() => setModal("new")} className="mt-2 text-xs text-blue-500 hover:underline">
                  + 新建子工作流
                </button>
              </div>
            ) : (
              <div className="mt-3">
                <input
                  autoFocus
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter") void createSubworkflow(); }}
                  placeholder="子工作流名称"
                  className="w-full rounded border border-gray-200 px-2 py-1.5 text-xs"
                />
                <button
                  onClick={() => void createSubworkflow()}
                  className="mt-3 rounded bg-blue-500 px-3 py-1.5 text-xs text-white hover:bg-blue-600"
                >
                  创建并插入引用节点
                </button>
              </div>
            )}
            <button onClick={() => setModal(null)} className="mt-3 block text-xs text-gray-400 hover:underline">取消</button>
          </div>
        </div>
      )}
    </div>
  );
}
