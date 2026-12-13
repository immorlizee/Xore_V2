import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { apiGet, errorMessage, REFRESH_EVENT } from "../../lib/api";
import type { RunRecord, WorkflowDefinition } from "../../types/contracts";

type Row = { workflow: WorkflowDefinition; runs: RunRecord[] };

const STATE_BADGE: Record<string, string> = {
  running: "bg-green-50 text-green-700",
  pending: "bg-blue-50 text-blue-700",
  failed: "bg-red-50 text-red-700",
  success: "bg-blue-50 text-blue-700",
  cancelled: "bg-gray-100 text-gray-600",
};

const STATE_TEXT: Record<string, string> = {
  running: "运行中",
  pending: "待运行",
  failed: "失败",
  success: "待运行",
  cancelled: "已取消",
};

function dayKey(value?: string | null): string | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toDateString();
}

function relative(value?: string | null): string {
  if (!value) return "—";
  const diff = Date.now() - new Date(value).getTime();
  if (Number.isNaN(diff)) return "—";
  if (diff < 60_000) return "刚刚";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`;
  if (diff < 172_800_000) return "昨天";
  return `${Math.floor(diff / 86_400_000)} 天前`;
}

export function Dashboard() {
  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const workflows = await apiGet<WorkflowDefinition[]>("/api/v1/workflows");
      const pairs = await Promise.all(
        workflows.map(async (workflow) => ({
          workflow,
          runs: await apiGet<RunRecord[]>(`/api/v1/workflows/${workflow.id}/runs`).catch(() => []),
        })),
      );
      setRows(pairs);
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

  const allRuns = rows.flatMap((r) => r.runs);
  const today = new Date().toDateString();
  const todayCount = allRuns.filter((r) => dayKey(r.updated_at || r.created_at) === today).length;
  const finished = allRuns.filter((r) => r.state === "success" || r.state === "failed");
  const rate = finished.length
    ? `${Math.round((finished.filter((r) => r.state === "success").length / finished.length) * 100)}%`
    : "—";

  const days = Array.from({ length: 7 }, (_, i) => {
    const date = new Date();
    date.setDate(date.getDate() - (6 - i));
    const key = date.toDateString();
    return {
      key,
      count: allRuns.filter((r) => dayKey(r.updated_at || r.created_at) === key).length,
    };
  });
  const max = Math.max(1, ...days.map((d) => d.count));

  return (
    <div className="h-full overflow-auto bg-white p-5">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold">数据看台</h1>
          <p className="mt-1 text-xs text-gray-400">仅工作流状态总览 + 一个统计图表，不触及运行时数据</p>
        </div>
        <button
          onClick={() => void load()}
          className="flex items-center gap-1 rounded border border-gray-200 px-2 py-1 text-xs text-gray-600 hover:bg-gray-50"
        >
          <RefreshCw size={13} /> 刷新
        </button>
      </div>
      {error && <div className="mb-3 rounded border border-red-200 bg-red-50 p-2 text-xs text-red-700">{error}</div>}

      <div className="grid grid-cols-3 gap-4">
        {[
          { label: "工作流总数", value: String(rows.length) },
          { label: "今日运行", value: String(todayCount) },
          { label: "成功率", value: rate },
        ].map((card) => (
          <div key={card.label} className="rounded-lg bg-gray-100 p-4">
            <div className="text-xs text-gray-500">{card.label}</div>
            <div className="mt-1 text-2xl font-semibold text-gray-900">{card.value}</div>
          </div>
        ))}
      </div>

      <div className="mt-4 rounded-lg border border-gray-200 p-4">
        <div className="text-xs text-gray-500">运行统计（唯一图表）</div>
        <div className="mt-6 flex h-40 items-end justify-around gap-3">
          {days.map((d) => (
            <div
              key={d.key}
              title={`${d.key}：${d.count} 次`}
              className="w-1/8 flex-1 rounded-t bg-blue-300 transition-all"
              style={{ height: `${Math.max(4, (d.count / max) * 100)}%` }}
            />
          ))}
        </div>
        <div className="mt-2 text-center text-xs text-gray-500">近 7 日运行次数</div>
      </div>

      <div className="mt-4 rounded-lg border border-gray-200 p-4">
        <div className="mb-3 text-xs text-gray-500">工作流状态总览</div>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-200 text-xs text-gray-400">
              <th className="py-2 text-left font-normal">工作流</th>
              <th className="py-2 text-left font-normal">状态</th>
              <th className="py-2 text-left font-normal">最近运行</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={3} className="py-6 text-center text-xs text-gray-400">
                  暂无工作流，前往「工作流管理」新建
                </td>
              </tr>
            )}
            {rows.map(({ workflow, runs }) => {
              const last = runs[runs.length - 1];
              const state = !workflow.enabled ? "cancelled" : last?.state ?? "pending";
              return (
                <tr key={workflow.id} className="border-b border-gray-100 last:border-0">
                  <td className="py-2.5">{workflow.name}</td>
                  <td className="py-2.5">
                    <span className={`rounded px-2 py-0.5 text-xs ${STATE_BADGE[state] ?? "bg-gray-100 text-gray-600"}`}>
                      {!workflow.enabled ? "停用" : STATE_TEXT[state] ?? state}
                    </span>
                  </td>
                  <td className="py-2.5 text-gray-500">{relative(last?.updated_at || last?.created_at)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
