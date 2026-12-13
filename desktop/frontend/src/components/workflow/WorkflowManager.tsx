import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Plus, Play, Pencil, Power, Trash2, RefreshCw } from "lucide-react";
import { apiGet, apiSend, errorMessage, notifyRefresh, REFRESH_EVENT } from "../../lib/api";
import type { ExecuteResponse, WorkflowDefinition } from "../../types/contracts";

export function WorkflowManager({ onEdit }: { onEdit: (id: string) => void }) {
  const [workflows, setWorkflows] = useState<WorkflowDefinition[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      setWorkflows(await apiGet<WorkflowDefinition[]>("/api/v1/workflows"));
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    void load();
    window.addEventListener(REFRESH_EVENT, load);
    return () => window.removeEventListener(REFRESH_EVENT, load);
  }, [load]);

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      setNotice(ok);
      setError("");
      notifyRefresh();
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="h-full overflow-auto p-5">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold">工作流管理</h1>
          <p className="mt-1 text-xs text-gray-400">工作流列表 / 新建 / 启停 / 运行 / 进入编排</p>
        </div>
        <button onClick={() => void load()} className="rounded border border-gray-200 p-1.5 text-gray-500 hover:bg-gray-50" title="刷新">
          <RefreshCw size={14} />
        </button>
      </div>

      <div className="mt-4 flex gap-2">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && name.trim()) {
              void act(async () => {
                await apiSend("/api/v1/workflows", "POST", { name: name.trim() });
                setName("");
              }, "工作流已创建");
            }
          }}
          placeholder="新工作流名称"
          className="w-64 rounded-md border border-gray-200 px-3 py-2 text-sm outline-none focus:border-blue-400"
        />
        <button
          onClick={() => {
            if (!name.trim()) return;
            void act(async () => {
              await apiSend("/api/v1/workflows", "POST", { name: name.trim() });
              setName("");
            }, "工作流已创建");
          }}
          className="flex items-center gap-1 rounded-md bg-blue-500 px-3 py-2 text-xs text-white hover:bg-blue-600"
        >
          <Plus size={14} /> 新建
        </button>
      </div>

      {error && <div className="mt-3 rounded border border-red-200 bg-red-50 p-2 text-xs text-red-700">{error}</div>}
      {notice && <div className="mt-3 rounded border border-green-200 bg-green-50 p-2 text-xs text-green-700">{notice}</div>}

      <div className="mt-4 overflow-hidden rounded-lg border border-gray-200">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 text-xs text-gray-500">
            <tr>
              <th className="px-4 py-2.5 text-left font-normal">名称</th>
              <th className="px-4 py-2.5 text-left font-normal">节点数</th>
              <th className="px-4 py-2.5 text-left font-normal">状态</th>
              <th className="px-4 py-2.5 text-right font-normal">操作</th>
            </tr>
          </thead>
          <tbody>
            {workflows.length === 0 && (
              <tr><td colSpan={4} className="px-4 py-8 text-center text-xs text-gray-400">暂无工作流</td></tr>
            )}
            {workflows.map((wf) => (
              <tr key={wf.id} className="border-t border-gray-100">
                <td className="px-4 py-3">
                  <div>{wf.name}</div>
                  <div className="text-xs text-gray-400">{wf.id}{wf.parentWorkflowId ? ` · 子工作流` : ""}</div>
                </td>
                <td className="px-4 py-3 text-gray-600">{wf.nodes.length}</td>
                <td className="px-4 py-3">
                  <span className={`rounded px-2 py-0.5 text-xs ${wf.enabled ? "bg-green-50 text-green-700" : "bg-gray-100 text-gray-500"}`}>
                    {wf.enabled ? "启用" : "停用"}
                  </span>
                </td>
                <td className="px-4 py-3">
                  <div className="flex justify-end gap-1">
                    <IconButton title="编排" onClick={() => onEdit(wf.id)}><Pencil size={14} /></IconButton>
                    <IconButton
                      title="运行"
                      onClick={() => void act(
                        () => apiSend<ExecuteResponse>(`/api/v1/workflows/${wf.id}/execute`, "POST", {}),
                        `已触发运行：${wf.name}`,
                      )}
                    ><Play size={14} /></IconButton>
                    <IconButton
                      title={wf.enabled ? "停用" : "启用"}
                      onClick={() => void act(
                        () => apiSend(`/api/v1/workflows/${wf.id}`, "PUT", { enabled: !wf.enabled }),
                        "状态已更新",
                      )}
                    ><Power size={14} /></IconButton>
                    <IconButton
                      title="删除"
                      danger
                      onClick={() => {
                        if (window.confirm(`删除工作流「${wf.name}」？`)) {
                          void act(() => apiSend(`/api/v1/workflows/${wf.id}`, "DELETE"), "已删除");
                        }
                      }}
                    ><Trash2 size={14} /></IconButton>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function IconButton({
  title, onClick, danger, children,
}: { title: string; onClick: () => void; danger?: boolean; children: ReactNode }) {
  return (
    <button
      title={title}
      onClick={onClick}
      className={`rounded border border-gray-200 p-1.5 hover:bg-gray-50 ${danger ? "text-red-500" : "text-gray-600"}`}
    >
      {children}
    </button>
  );
}
