import { Handle, Position } from "@xyflow/react";
import type { Node, NodeProps } from "@xyflow/react";
import { Code2, Clock3, GitBranch, Box } from "lucide-react";
import type { WorkflowNode } from "../../types/contracts";
import { groupName, specForNode } from "./nodeCatalog";

export type EditorNodeData = { wfNode: WorkflowNode };
export type EditorNode = Node<EditorNodeData, "wfNode">;

const STYLE: Record<string, { border: string; label: string; Icon: typeof Box }> = {
  api: { border: "border-blue-300", label: "动态 API", Icon: Box },
  code: { border: "border-violet-300", label: "代码节点", Icon: Code2 },
  timer: { border: "border-amber-300", label: "定时节点", Icon: Clock3 },
  subworkflow: { border: "border-green-300", label: "子工作流", Icon: GitBranch },
};

const GROUP_BORDER: Record<string, string> = {
  trigger: "border-emerald-300",
  flow: "border-amber-300",
  transform: "border-violet-300",
  core: "border-blue-300",
};

export function WfNode({ data, selected }: NodeProps<EditorNode>) {
  const { wfNode } = data;
  const spec = specForNode(wfNode);
  const legacy = STYLE[wfNode.type] ?? STYLE.api;
  const Icon = spec?.icon ?? legacy.Icon;
  const label = spec ? groupName(spec.group) : legacy.label;
  const border = spec ? (GROUP_BORDER[spec.group] ?? "border-gray-300") : legacy.border;
  return (
    <div
      className={`min-w-[140px] rounded-md border bg-white px-3 py-2 shadow-sm ${border} ${
        selected ? "ring-2 ring-blue-400" : ""
      }`}
    >
      <Handle type="target" position={Position.Left} className="!h-2 !w-2 !bg-gray-400" />
      <div className="flex items-center gap-1.5 text-[10px] text-gray-400">
        <Icon size={11} /> {label}
      </div>
      <div className="mt-0.5 text-sm font-medium text-gray-800">{wfNode.name}</div>
      {wfNode.type === "api" && (
        <div className="mt-0.5 truncate text-[10px] text-gray-400">{wfNode.apiId}</div>
      )}
      {wfNode.type === "builtin" && (
        <div className="mt-0.5 truncate text-[10px] text-gray-400">{wfNode.op}</div>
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
