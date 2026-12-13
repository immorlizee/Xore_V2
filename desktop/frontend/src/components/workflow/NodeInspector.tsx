import type { DynamicApi, NodeParam, WorkflowDefinition, WorkflowNode } from "../../types/contracts";
import type { EditorNode } from "./WfNode";

type Props = {
  node: EditorNode | null;
  apis: DynamicApi[];
  workflows: WorkflowDefinition[];
  onChange: (patch: Partial<WorkflowNode>) => void;
};

const inputClass = "w-full rounded border border-gray-200 px-2 py-1.5 text-xs outline-none focus:border-blue-400";

export function NodeInspector({ node, apis, workflows, onChange }: Props) {
  if (!node) {
    return (
      <div className="flex h-full flex-col p-4">
        <h2 className="text-sm font-semibold">节点参数配置</h2>
        <p className="mt-2 text-xs text-gray-400">选中画布节点后，按 API schema 生成入参控件与返回值展示区。</p>
      </div>
    );
  }

  const wfNode = node.data.wfNode;
  const api = apis.find((a) => a.id === wfNode.apiId);
  const fields = api?.schema?.inputs ?? [];
  const outputs = api?.schema?.outputs ?? [];

  const setParam = (name: string, patch: Partial<NodeParam>) => {
    const existing = wfNode.params.find((p) => p.name === name);
    const nextParam: NodeParam = { ...(existing ?? { name }), ...patch };
    const params = existing
      ? wfNode.params.map((p) => (p.name === name ? nextParam : p))
      : [...wfNode.params, nextParam];
    onChange({ params });
  };

  return (
    <div className="flex h-full flex-col overflow-auto p-4">
      <h2 className="text-sm font-semibold">节点参数配置</h2>
      <p className="mt-1 text-xs text-gray-400">选中 [{wfNode.name}] · {wfNode.type}</p>

      <div className="mt-4">
        <label className="mb-1 block text-xs text-gray-500">节点名称</label>
        <input
          value={wfNode.name}
          onChange={(e) => onChange({ name: e.target.value })}
          className={inputClass}
        />
      </div>

      {wfNode.type === "api" && (
        <>
          <div className="mt-4 text-xs font-medium text-gray-600">入参（schema 驱动）</div>
          {fields.length === 0 && (
            <p className="mt-2 text-xs text-gray-400">该 API 未声明入参 schema</p>
          )}
          {fields.map((field) => {
            const param = wfNode.params.find((p) => p.name === field.name);
            const isRef = Boolean(param?.ref);
            return (
              <div key={field.name} className="mt-3 rounded border border-gray-100 p-2">
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="text-xs text-gray-600">
                    {field.name} <span className="text-gray-400">· {field.type}{field.required ? " · 必填" : ""}</span>
                  </span>
                  <button
                    onClick={() => setParam(field.name, isRef ? { ref: null, value: "" } : { ref: "{{$node.}}" , value: null })}
                    className="text-[10px] text-blue-500 hover:underline"
                  >
                    {isRef ? "改为字面值" : "改为引用"}
                  </button>
                </div>
                {isRef ? (
                  <input
                    value={param?.ref ?? ""}
                    placeholder="{{$node.A.p1}}"
                    onChange={(e) => setParam(field.name, { ref: e.target.value })}
                    className={inputClass}
                  />
                ) : (
                  <input
                    value={param?.value === null || param?.value === undefined ? "" : String(param.value)}
                    placeholder={field.description || "字面值"}
                    onChange={(e) => {
                      const raw = e.target.value;
                      const value = field.type === "number" && raw !== "" ? Number(raw) : raw;
                      setParam(field.name, { value, ref: null });
                    }}
                    className={inputClass}
                  />
                )}
              </div>
            );
          })}
          {wfNode.params.filter((p) => !fields.some((f) => f.name === p.name)).map((p) => (
            <div key={p.name} className="mt-2 flex items-center justify-between rounded border border-gray-100 p-2 text-xs">
              <span>{p.name}（额外参数）</span>
              <button
                className="text-red-500 hover:underline"
                onClick={() => onChange({ params: wfNode.params.filter((x) => x.name !== p.name) })}
              >
                删除
              </button>
            </div>
          ))}

          <div className="mt-5 text-xs font-medium text-gray-600">返回值展示区</div>
          <div className="mt-2 rounded border border-gray-100 p-2">
            {outputs.length === 0 ? (
              <div className="text-xs text-gray-400">该 API 未声明返回值 schema</div>
            ) : (
              outputs.map((o) => (
                <div key={o.name} className="flex justify-between py-1 text-xs text-gray-600">
                  <span>{o.name}</span><span className="text-gray-400">{o.type}</span>
                </div>
              ))
            )}
          </div>
        </>
      )}

      {wfNode.type === "code" && (
        <div className="mt-4">
          <div className="mb-1 text-xs font-medium text-gray-600">沙箱代码（Python）</div>
          <textarea
            value={wfNode.code ?? ""}
            onChange={(e) => onChange({ code: e.target.value })}
            rows={10}
            placeholder={"result = inputs['x']"}
            className={`${inputClass} font-mono`}
          />
        </div>
      )}

      {wfNode.type === "timer" && (
        <div className="mt-4">
          <label className="mb-1 block text-xs text-gray-500">定时表达式</label>
          <input
            value={wfNode.timerExpr ?? ""}
            onChange={(e) => onChange({ timerExpr: e.target.value })}
            placeholder="every 30s"
            className={inputClass}
          />
        </div>
      )}

      {wfNode.type === "subworkflow" && (
        <div className="mt-4">
          <label className="mb-1 block text-xs text-gray-500">引用工作流</label>
          <select
            value={wfNode.refWorkflowId ?? ""}
            onChange={(e) => onChange({ refWorkflowId: e.target.value })}
            className={inputClass}
          >
            <option value="">请选择</option>
            {workflows.map((wf) => <option key={wf.id} value={wf.id}>{wf.name}</option>)}
          </select>
        </div>
      )}

      <p className="mt-auto pt-4 text-[10px] leading-4 text-gray-400">
        修改后点击顶部「保存编排」写回工作流定义；拖入时后端会按 api_id 复核发布状态。
      </p>
    </div>
  );
}
