import { useCallback, useEffect, useMemo, useState } from "react";
import type { DragEvent, ReactNode } from "react";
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
import { Code2, Clock3, GitBranch, X, Plus, Save, Copy, Scissors, ClipboardPaste, Trash2 } from "lucide-react";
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

const nodeTypes = { wfNode: WfNode };
const DRAG_MIME = "application/xore-node";

function uid(prefix: string): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 10)}`;
}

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
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; nodeId?: string } | null>(null);
  const [clipboard, setClipboard] = useState<WorkflowNode | null>(null);
  const [modal, setModal] = useState<"existing" | "new" | null>(null);
  const [newName, setNewName] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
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

  const selected = nodes.find((n) => n.id === selectedId) ?? null;
  const selectedNode = nodes.find((n) => n.id === menu?.nodeId) ?? selected;

  const grouped = useMemo(() => {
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

  const makeNode = (type: WorkflowNode["type"], name: string, extra: Partial<WorkflowNode> = {}) => {
    const index = nodes.length;
    return {
      id: uid("node"),
      type,
      name,
      params: [],
      position: { x: 80 + (index % 3) * 190, y: 60 + Math.floor(index / 3) * 130 },
      ...extra,
    } as WorkflowNode;
  };

  const updateNode = (id: string, patch: Partial<WorkflowNode>) => {
    setNodes((nds) =>
      nds.map((n) =>
        n.id === id ? { ...n, data: { wfNode: { ...n.data.wfNode, ...patch } } } : n,
      ),
    );
  };

  const removeNode = (id: string) => {
    setNodes((nds) => nds.filter((n) => n.id !== id));
    setEdges((eds) => eds.filter((e) => e.source !== id && e.target !== id));
    if (selectedId === id) setSelectedId(null);
  };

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

  const openMenu = (
    event: { preventDefault: () => void; clientX: number; clientY: number },
    nodeId?: string,
  ) => {
    event.preventDefault();
    setMenu({ x: event.clientX, y: event.clientY, nodeId });
    if (nodeId) setSelectedId(nodeId);
  };

  const menuAction = async (action: string) => {
    const target = selectedNode;
    setMenu(null);
    if (action === "copy" && target) setClipboard({ ...target.data.wfNode });
    if (action === "cut" && target) {
      setClipboard({ ...target.data.wfNode });
      removeNode(target.id);
    }
    if (action === "paste" && clipboard) {
      const original = clipboard;
      addNode({
        ...original,
        id: uid("node"),
        name: `${original.name} 副本`,
        position: { x: (original.position?.x ?? 0) + 40, y: (original.position?.y ?? 0) + 40 },
        params: original.params.map((p) => ({ ...p })),
      });
    }
    if (action === "delete" && target) removeNode(target.id);
    if (action === "add-sub") setModal("existing");
    if (action === "new-sub") setModal("new");
  };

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
      {/* 左栏：节点字典 */}
      <aside className="flex w-56 shrink-0 flex-col border-r border-gray-200 bg-gray-50">
        <div className="border-b border-gray-200 p-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">节点字典</h2>
            <div className="flex gap-1">
              <MiniButton title="代码节点" onClick={() => addNode(makeNode("code", "代码节点", { code: "result = None" }))}><Code2 size={12} /></MiniButton>
              <MiniButton title="定时节点" onClick={() => addNode(makeNode("timer", "定时节点", { timerExpr: "every 30s" }))}><Clock3 size={12} /></MiniButton>
              <MiniButton title="子工作流" onClick={() => setModal("existing")}><GitBranch size={12} /></MiniButton>
              <MiniButton title="删除选中节点" danger onClick={() => selectedId && removeNode(selectedId)}><X size={12} /></MiniButton>
            </div>
          </div>
          <p className="mt-1 text-[11px] text-gray-400">可拖入画布（按发布状态置灰）</p>
        </div>
        <div className="flex-1 overflow-auto p-3">
          {grouped.map(([key, group]) => (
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
        <div className="border-t border-gray-200 p-3 text-[10px] text-gray-400">小图标 hover 显示名称</div>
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
          onContextMenu={(e) => openMenu(e)}
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={(c) => setEdges((eds) => addEdge({ ...c, id: uid("edge") }, eds))}
            onNodeClick={(_, n) => setSelectedId(n.id)}
            onPaneClick={() => { setSelectedId(null); setMenu(null); }}
            onNodeContextMenu={(e, n) => openMenu(e, n.id)}
            onPaneContextMenu={(e) => openMenu(e)}
            fitView
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
      </div>

      {/* 右栏：schema 驱动配置 */}
      <aside className="w-64 shrink-0 border-l border-gray-200 bg-white">
        <NodeInspector
          node={selected}
          apis={apis}
          workflows={workflows}
          onChange={(patch) => selectedId && updateNode(selectedId, patch)}
        />
      </aside>

      {/* 画布右键菜单 */}
      {menu && (
        <div
          className="fixed z-50 w-52 rounded-md border border-gray-200 bg-white py-1 text-xs shadow-lg"
          style={{ left: menu.x, top: menu.y }}
          onMouseLeave={() => setMenu(null)}
        >
          <div className="flex gap-1 border-b border-gray-100 px-2 py-1.5">
            <MenuAction disabled={!selectedNode} onClick={() => void menuAction("copy")} icon={<Copy size={12} />}>复制</MenuAction>
            <MenuAction disabled={!selectedNode} onClick={() => void menuAction("cut")} icon={<Scissors size={12} />}>剪切</MenuAction>
            <MenuAction disabled={!clipboard} onClick={() => void menuAction("paste")} icon={<ClipboardPaste size={12} />}>粘贴</MenuAction>
          </div>
          <MenuItem onClick={() => void menuAction("add-sub")}>添加子工作流</MenuItem>
          <MenuItem onClick={() => void menuAction("new-sub")}>新建为子工作流 → 加入画布</MenuItem>
          {menu.nodeId && (
            <MenuItem danger onClick={() => void menuAction("delete")} icon={<Trash2 size={12} />}>删除节点</MenuItem>
          )}
        </div>
      )}

      {/* 子工作流弹窗 */}
      {modal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/20" onClick={() => setModal(null)}>
          <div className="w-80 rounded-lg border border-gray-200 bg-white p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-sm font-semibold">
              {modal === "existing" ? "添加子工作流" : "新建为子工作流"}
            </h3>
            {modal === "existing" ? (
              <div className="mt-3 max-h-60 space-y-1 overflow-auto">
                {workflows.filter((wf) => wf.id !== workflowId).map((wf) => (
                  <button
                    key={wf.id}
                    onClick={() => { addNode(makeNode("subworkflow", wf.name, { refWorkflowId: wf.id })); setModal(null); }}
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

function MiniButton({
  title, onClick, danger, children,
}: { title: string; onClick: () => void; danger?: boolean; children: ReactNode }) {
  return (
    <button
      title={title}
      onClick={onClick}
      className={`rounded border border-gray-200 bg-white p-1 ${danger ? "text-red-500" : "text-gray-600"} hover:bg-gray-100`}
    >
      {children}
    </button>
  );
}

function MenuAction({
  onClick, disabled, icon, children,
}: { onClick: () => void; disabled?: boolean; icon: ReactNode; children: ReactNode }) {
  return (
    <button
      disabled={disabled}
      onClick={onClick}
      className="flex items-center gap-1 rounded px-2 py-1 text-xs hover:bg-gray-100 disabled:text-gray-300"
    >
      {icon}{children}
    </button>
  );
}

function MenuItem({
  onClick, danger, icon, children,
}: { onClick: () => void; danger?: boolean; icon?: ReactNode; children: ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`flex w-full items-center gap-1.5 px-3 py-2 text-left text-xs hover:bg-gray-100 ${danger ? "text-red-500" : "text-gray-700"}`}
    >
      {icon}{children}
    </button>
  );
}
