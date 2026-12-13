import { Handle, Position } from "@xyflow/react";
import type { Node, NodeProps } from "@xyflow/react";
import { Play, Image as ImageIcon, List, Type, Tag, MousePointer2 } from "lucide-react";
import type { Widget, WorkflowPreview } from "../../types/contracts";

export type WidgetRuntime = {
  state: "idle" | "pending" | "running" | "success" | "failed";
  done: number;
  total: number;
  error?: string | null;
  outputs?: Record<string, unknown>;
  lastNode?: string | null;
};

export type WidgetNodeData = {
  widget: Widget;
  runtime?: WidgetRuntime;
  displayValue?: string;
  displayError?: string;
  listItems?: { name: string; state: string; progress?: string }[];
  inputValue?: string;
  preview?: WorkflowPreview | null;
  onInput?: (id: string, value: string) => void;
  onRun?: (id: string) => void;
  onHover?: (id: string, on: boolean) => void;
};

export type WidgetNode = Node<WidgetNodeData, "widget">;

const ICONS: Record<string, typeof Tag> = {
  label: Tag,
  input: MousePointer2,
  text_display: Type,
  image_display: ImageIcon,
  list: List,
  workflow_button: Play,
};

export function CanvasWidget({ data, selected }: NodeProps<WidgetNode>) {
  const { widget, runtime, displayValue, displayError, listItems, inputValue, preview } = data;
  const Icon = ICONS[widget.type] ?? Tag;
  const busy = runtime?.state === "running" || runtime?.state === "pending";
  const handle = "!h-2 !w-2 !bg-gray-400";

  return (
    <div
      className={`flex h-full w-full flex-col rounded-md border bg-white p-2 shadow-sm ${
        widget.type === "workflow_button" ? "border-blue-300" : "border-gray-200"
      } ${selected ? "ring-2 ring-blue-400" : ""} ${busy ? "opacity-70" : ""}`}
      onMouseEnter={() => widget.type === "workflow_button" && data.onHover?.(widget.id, true)}
      onMouseLeave={() => widget.type === "workflow_button" && data.onHover?.(widget.id, false)}
    >
      {(widget.type !== "label" && widget.type !== "input") && (
        <Handle type="target" position={Position.Left} className={handle} />
      )}
      <div className="mb-1 flex items-center gap-1 text-[10px] text-gray-400">
        <Icon size={11} />
        {String(widget.props.label ?? "")}
        {widget.groupId && <span className="ml-auto text-blue-400">组 {widget.groupId.slice(-4)}</span>}
      </div>

      {widget.type === "label" && (
        <div className="flex flex-1 items-center text-base font-semibold text-gray-800">
          {String(widget.props.text ?? "")}
        </div>
      )}

      {widget.type === "input" && (
        <div className="flex flex-1 flex-col">
          <input
            value={inputValue ?? ""}
            onChange={(e) => data.onInput?.(widget.id, e.target.value)}
            placeholder="输入值（运行时覆盖同名入参）"
            className="w-full rounded border border-gray-200 px-2 py-1.5 text-xs outline-none focus:border-blue-400 nodrag"
          />
        </div>
      )}

      {widget.type === "text_display" && (
        <div className="flex-1 overflow-auto text-xs whitespace-pre-wrap text-gray-700">
          {displayError ? (
            <span className="text-red-600">{displayError}</span>
          ) : displayValue ? displayValue : (
            <span className="text-gray-300">等待运行结果…</span>
          )}
        </div>
      )}

      {widget.type === "image_display" && (
        <div className="flex flex-1 items-center justify-center overflow-hidden rounded bg-gray-50">
          {displayError ? (
            <span className="px-2 text-center text-xs text-red-600">{displayError}</span>
          ) : displayValue && (displayValue.startsWith("/") || displayValue.includes("://")) ? (
            <img src={displayValue} alt="结果图片" className="max-h-full max-w-full object-contain" />
          ) : (
            <span className="text-xs text-gray-400">渲染 {displayValue || "/files/…"}</span>
          )}
        </div>
      )}

      {widget.type === "list" && (
        <div className="flex-1 overflow-auto">
          {(listItems ?? []).length === 0 && <div className="text-xs text-gray-300">暂无工作流状态</div>}
          {(listItems ?? []).map((item) => (
            <div key={item.name} className="flex justify-between border-b border-gray-100 py-1 text-xs">
              <span className="text-gray-700">{item.name}</span>
              <span className="text-blue-500">{item.progress || item.state}</span>
            </div>
          ))}
          {displayError && <div className="mt-1 text-xs text-red-600">{displayError}</div>}
        </div>
      )}

      {widget.type === "workflow_button" && (
        <div className="flex flex-1 flex-col">
          <button
            disabled={busy}
            onClick={() => data.onRun?.(widget.id)}
            className={`rounded border px-2 py-1 text-left text-xs ${
              busy ? "cursor-not-allowed border-gray-200 bg-gray-100 text-gray-400" : "border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100"
            }`}
          >
            <div className="font-medium">{String(widget.props.name ?? "工作流")}</div>
            <div className="mt-0.5 text-[10px] opacity-70">
              {preview ? `悬停显示节点信息（${preview.nodeCount} 节点）` : "点击运行"}
            </div>
          </button>
          {preview && (
            <div className="mt-1 truncate text-[10px] text-gray-400">{preview.nodes.join(" → ")}</div>
          )}
          {runtime && runtime.state !== "idle" && (
            <div className={`mt-1 rounded px-2 py-1 text-center text-[11px] ${
              runtime.state === "failed" ? "bg-red-50 text-red-600" : "bg-blue-50 text-blue-600"
            }`}>
              {runtime.state === "failed"
                ? `失败：${runtime.lastNode ?? ""}`
                : `子节点 ${runtime.done}/${runtime.total}`}
            </div>
          )}
        </div>
      )}

      {(widget.type === "workflow_button" || widget.type === "input" || widget.type === "image_display") && (
        <Handle type="source" position={Position.Right} className={handle} />
      )}
    </div>
  );
}
