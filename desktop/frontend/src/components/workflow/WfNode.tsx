import { Handle, Position } from "@xyflow/react";
import type { Node, NodeProps } from "@xyflow/react";
import { Code2, Clock3, GitBranch, Box } from "lucide-react";
import type { WorkflowNode } from "../../types/contracts";

export type EditorNodeData = { wfNode: WorkflowNode };
export type EditorNode = Node<EditorNodeData, "wfNode">;

const STYLE: Record<string, { border: string; label: string; Icon: typeof Box }> = {
  api: { border: "border-blue-300", label: "API 节点", Icon: Box },
  code: { border: "border-violet-300", label: "代码节点", Icon: Code2 },
  timer: { border: "border-amber-300", label: "定时节点", Icon: Clock3 },
  subworkflow: { border: "border-green-300", label: "子工作流", Icon: GitBranch },
};

export function WfNode({ data, selected }: NodeProps<EditorNode>) {
  const { wfNode } = data;
  const style = STYLE[wfNode.type] ?? STYLE.api;
  const Icon = style.Icon;
  return (
    <div
      className={`min-w-[140px] rounded-md border bg-white px-3 py-2 shadow-sm ${style.border} ${
        selected ? "ring-2 ring-blue-400" : ""
      }`}
    >
      <Handle type="target" position={Position.Left} className="!h-2 !w-2 !bg-gray-400" />
      <div className="flex items-center gap-1.5 text-[10px] text-gray-400">
        <Icon size={11} /> {style.label}
      </div>
      <div className="mt-0.5 text-sm font-medium text-gray-800">{wfNode.name}</div>
      {wfNode.type === "api" && (
        <div className="mt-0.5 truncate text-[10px] text-gray-400">{wfNode.apiId}</div>
      )}
      {wfNode.type === "timer" && (
        <div className="mt-0.5 text-[10px] text-gray-400">{wfNode.timerExpr || "未设置表达式"}</div>
      )}
      {wfNode.params.length > 0 && (
        <div className="mt-1 text-[10px] text-gray-400">{wfNode.params.length} 个入参</div>
      )}
      <Handle type="source" position={Position.Right} className="!h-2 !w-2 !bg-gray-400" />
    </div>
  );
}
