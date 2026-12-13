import type { LucideIcon } from "lucide-react";
import {
  Play, Radio, Clock3, FileText, GitBranch, Filter, Merge, Hourglass,
  Code2, Braces, CalendarDays, Hash, ArrowDownUp, ListFilter, Layers, KeyRound,
  Archive, FileDown, FileUp, Globe, Database, Repeat2, CircleDot, Split,
  Shuffle, Sigma, Type, Settings2, Copy, AlertTriangle,
} from "lucide-react";
import type { WorkflowNode } from "../../types/contracts";

/**
 * n8n-inspired built-in node catalog.
 *
 * The catalog is source-agnostic: groups are data, not hard-coded UI, so new
 * node sources (dynamic APIs, plugins, generated modules) can be appended by
 * calling registerNodeGroup(). External "app" nodes in n8n are intentionally
 * NOT copied here — they belong to this project's dynamic API dictionary.
 */
export type BuiltinField = {
  name: string;
  label: string;
  type: "string" | "number" | "boolean" | "json" | "textarea";
  description?: string;
  default?: unknown;
};

export type BuiltinNodeSpec = {
  key: string;
  name: string;
  description: string;
  group: string;
  icon: LucideIcon;
  fields: BuiltinField[];
  /** Legacy engine types keep their original shape; everything else -> builtin op. */
  nodeType?: "code" | "timer" | "subworkflow";
  legacyCode?: string;
  legacyTimerExpr?: string;
  /** Marked for sources that are dispatched through a separate flow. */
  dispatch?: "subworkflow";
};

export type BuiltinNodeGroup = {
  id: string;
  name: string;
  description: string;
  specs: BuiltinNodeSpec[];
  defaultCollapsed?: boolean;
};

const F = {
  items: { name: "items", label: "输入数据", type: "json", default: [], description: "JSON 数组；可用 {{$node.X.result}} 引用上游输出" } as BuiltinField,
  field: { name: "field", label: "字段名", type: "string", default: "", description: "要读取/写入的字段" } as BuiltinField,
  operator: { name: "operator", label: "运算符", type: "string", default: "eq", description: "eq/ne/gt/gte/lt/lte/contains/startswith/regex/exists/is_empty" } as BuiltinField,
  value: { name: "value", label: "比较值", type: "string", default: "" } as BuiltinField,
  count: { name: "count", label: "数量", type: "number", default: 10 } as BuiltinField,
  order: { name: "order", label: "顺序", type: "string", default: "asc", description: "asc / desc" } as BuiltinField,
  payload: { name: "payload", label: "载荷", type: "json", default: {}, description: "触发器携带的初始数据" } as BuiltinField,
};

export const BUILTIN_GROUPS: BuiltinNodeGroup[] = [
  {
    id: "trigger", name: "触发器", description: "工作流的入口",
    specs: [
      { key: "manual_trigger", name: "Manual Trigger", description: "手动触发，可由工作台 overrides 注入参数", group: "trigger", icon: Play, fields: [F.payload] },
      { key: "webhook", name: "Webhook", description: "接收外部 HTTP 事件载荷作为起点", group: "trigger", icon: Radio, fields: [F.payload] },
      { key: "timer", name: "Schedule Trigger", description: "按间隔定时触发工作流", group: "trigger", icon: Clock3, nodeType: "timer", legacyTimerExpr: "every 30s", fields: [] },
      { key: "form_trigger", name: "Form Trigger", description: "表单提交触发，载荷为表单字段", group: "trigger", icon: FileText, fields: [F.payload] },
    ],
  },
  {
    id: "flow", name: "流", description: "条件、分支、循环与流程控制",
    specs: [
      { key: "if", name: "If", description: "布尔条件二选一分支（true / false）", group: "flow", icon: GitBranch, fields: [F.items, F.field, F.operator, F.value] },
      { key: "switch", name: "Switch", description: "按多条规则路由到不同输出", group: "flow", icon: Split, fields: [F.items, { name: "rules", label: "路由规则", type: "json", default: [], description: "[{field, operator, value, output}]" }] },
      { key: "filter", name: "Filter", description: "只保留满足条件的条目", group: "flow", icon: Filter, fields: [F.items, F.field, F.operator, F.value] },
      { key: "merge", name: "Merge", description: "合并多路数据（append / combine / multiplex）", group: "flow", icon: Merge, fields: [{ name: "sources", label: "数据源", type: "json", default: [], description: "多个数组或对象" }, { name: "mode", label: "模式", type: "string", default: "append" }] },
      { key: "split_in_batches", name: "Loop Over Items", description: "把数据按批次拆分循环处理", group: "flow", icon: Repeat2, fields: [F.items, { name: "batchSize", label: "每批数量", type: "number", default: 10 }] },
      { key: "wait", name: "Wait", description: "暂停指定秒数后继续（上限 10s）", group: "flow", icon: Hourglass, fields: [{ name: "seconds", label: "等待秒数", type: "number", default: 1 }] },
      { key: "stop_and_error", name: "Stop and Error", description: "抛出错误并终止本次运行", group: "flow", icon: AlertTriangle, fields: [{ name: "message", label: "错误信息", type: "string", default: "Stopped by workflow" }] },
      { key: "compare_datasets", name: "Compare Datasets", description: "比较两组数据的差异", group: "flow", icon: Copy, fields: [{ name: "left", label: "数据集 A", type: "json", default: [] }, { name: "right", label: "数据集 B", type: "json", default: [] }, F.field] },
    ],
  },
  {
    id: "transform", name: "数据转换", description: "字段整理、聚合、排序与格式转换",
    specs: [
      { key: "edit_fields", name: "Edit Fields (Set)", description: "新增、修改或仅保留指定字段", group: "transform", icon: Braces, fields: [F.items, { name: "fields", label: "字段映射", type: "json", default: {}, description: "{字段名: 值}" }, { name: "mode", label: "模式", type: "string", default: "merge", description: "merge / keep" }] },
      { key: "code", name: "Code", description: "在隔离沙箱中运行 Python 代码", group: "transform", icon: Code2, nodeType: "code", legacyCode: "result = inputs", fields: [] },
      { key: "aggregate", name: "Aggregate", description: "把多条数据聚合成单条", group: "transform", icon: Layers, fields: [F.items, F.field, { name: "action", label: "聚合方式", type: "string", default: "collect", description: "collect / sum / avg / min / max / count" }] },
      { key: "summarize", name: "Summarize", description: "按字段分组后再聚合", group: "transform", icon: Sigma, fields: [F.items, { name: "groupBy", label: "分组字段", type: "string", default: "" }, F.field, { name: "action", label: "聚合方式", type: "string", default: "count" }] },
      { key: "sort", name: "Sort", description: "按字段升序或降序排列", group: "transform", icon: ArrowDownUp, fields: [F.items, F.field, F.order] },
      { key: "limit", name: "Limit", description: "只保留前 N 条", group: "transform", icon: ListFilter, fields: [F.items, F.count] },
      { key: "remove_duplicates", name: "Remove Duplicates", description: "按字段值去重", group: "transform", icon: Shuffle, fields: [F.items, F.field] },
      { key: "rename_keys", name: "Rename Keys", description: "按映射重命名条目字段", group: "transform", icon: KeyRound, fields: [F.items, { name: "mapping", label: "重命名映射", type: "json", default: {}, description: "{旧名: 新名}" }] },
      { key: "split_out", name: "Split Out", description: "把条目内嵌列表展开成多条", group: "transform", icon: Split, fields: [F.items, F.field] },
      { key: "date_time", name: "Date & Time", description: "读取/格式化/解析时间值", group: "transform", icon: CalendarDays, fields: [{ name: "action", label: "操作", type: "string", default: "now", description: "now / format / parse" }, { name: "value", label: "时间值", type: "string", default: "" }] },
      { key: "crypto", name: "Crypto", description: "哈希、HMAC 与 Base64 编解码", group: "transform", icon: Hash, fields: [{ name: "action", label: "操作", type: "string", default: "sha256", description: "md5/sha1/sha256/sha512/hmac/b64encode/b64decode" }, { name: "value", label: "输入", type: "string", default: "" }, { name: "secret", label: "密钥", type: "string", default: "" }] },
      { key: "compression", name: "Compression", description: "zlib 压缩 / 解压（Base64 传输）", group: "transform", icon: Archive, fields: [{ name: "action", label: "操作", type: "string", default: "compress", description: "compress / decompress" }, { name: "value", label: "输入", type: "string", default: "" }] },
      { key: "convert_to_file", name: "Convert to File", description: "把数据写成静态文件并返回 /files/{id}", group: "transform", icon: FileDown, fields: [{ name: "content", label: "内容", type: "textarea", default: "" }, { name: "filename", label: "文件名", type: "string", default: "data.json" }] },
      { key: "extract_from_file", name: "Extract From File", description: "读取 /files/{id} 并解析 JSON / 文本", group: "transform", icon: FileUp, fields: [{ name: "url", label: "文件地址", type: "string", default: "" }] },
      { key: "html", name: "HTML", description: "去除标签或提取文本", group: "transform", icon: Type, fields: [{ name: "action", label: "操作", type: "string", default: "to_text" }, { name: "value", label: "HTML", type: "textarea", default: "" }] },
      { key: "markdown", name: "Markdown", description: "Markdown 转简单 HTML", group: "transform", icon: FileText, fields: [{ name: "value", label: "Markdown", type: "textarea", default: "" }] },
      { key: "xml", name: "XML", description: "XML 解析为字典", group: "transform", icon: Settings2, fields: [{ name: "value", label: "XML", type: "textarea", default: "" }] },
    ],
  },
  {
    id: "core", name: "核心", description: "通用请求、子流程与运行数据",
    specs: [
      { key: "http_request", name: "HTTP Request", description: "发起任意 HTTP 请求（超时 10s）", group: "core", icon: Globe, fields: [{ name: "url", label: "URL", type: "string", default: "" }, { name: "method", label: "方法", type: "string", default: "GET" }, { name: "body", label: "请求体", type: "textarea", default: "" }, { name: "headers", label: "请求头", type: "json", default: {} }] },
      { key: "subworkflow", name: "Execute Sub-Workflow", description: "调用另一条工作流并取其输出", group: "core", icon: GitBranch, nodeType: "subworkflow", dispatch: "subworkflow", fields: [] },
      { key: "execution_data", name: "Execution Data", description: "透传当前运行上下文与时间戳", group: "core", icon: Database, fields: [F.payload] },
      { key: "noop", name: "NoOp (Do nothing)", description: "原样透传输入，用于占位与调试", group: "core", icon: CircleDot, fields: [F.payload] },
    ],
  },
];

/** Extra groups can be registered at runtime by dynamic APIs / plugins. */
const extraGroups: BuiltinNodeGroup[] = [];

export function registerNodeGroup(group: BuiltinNodeGroup): void {
  const index = extraGroups.findIndex((g) => g.id === group.id);
  if (index >= 0) extraGroups[index] = group; else extraGroups.push(group);
}

export function allBuiltinGroups(): BuiltinNodeGroup[] {
  return [...BUILTIN_GROUPS, ...extraGroups];
}

export function groupName(groupId: string | undefined): string {
  return allBuiltinGroups().find((g) => g.id === groupId)?.name ?? "节点";
}

export function findSpec(key: string): BuiltinNodeSpec | undefined {
  for (const group of allBuiltinGroups()) {
    const spec = group.specs.find((s) => s.key === key);
    if (spec) return spec;
  }
  return undefined;
}

/** Resolve a node's catalog spec (builtin op key, or legacy type). */
export function specForNode(node: WorkflowNode): BuiltinNodeSpec | undefined {
  if (node.type === "builtin" && node.op) return findSpec(node.op);
  return findSpec(node.type);
}

export function uidNode(): string {
  return `node_${Math.random().toString(36).slice(2, 10)}`;
}

export function createNodeFromSpec(spec: BuiltinNodeSpec, position: { x: number; y: number }): WorkflowNode {
  const params = spec.fields.map((f) => ({
    name: f.name,
    value: f.default ?? (f.type === "json" ? [] : f.type === "number" ? 0 : ""),
  }));
  return {
    id: uidNode(),
    type: spec.nodeType ?? "builtin",
    op: spec.nodeType ? null : spec.key,
    name: spec.name,
    params,
    position,
    ...(spec.legacyCode ? { code: spec.legacyCode } : {}),
    ...(spec.legacyTimerExpr ? { timerExpr: spec.legacyTimerExpr } : {}),
  };
}
