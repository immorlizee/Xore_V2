/**
 * Front-end data contracts — aligned with backend/app/schemas/*.py (Pydantic).
 * Single source of truth is Pydantic; this file mirrors it.
 * Later: generate via `datamodel-codegen` from OpenAPI to avoid manual drift.
 */

export type PublishStatus = "draft" | "published" | "disabled";
export type RunState = "pending" | "running" | "success" | "failed" | "cancelled";
export type WidgetType =
  | "label"
  | "input"
  | "text_display"
  | "image_display"
  | "list"
  | "workflow_button";
export type FieldType = "string" | "number" | "boolean" | "url" | "object" | "array";
export type EdgeKind = "input" | "result" | "state";

export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T | null;
}

export interface PageParams {
  page: number;
  page_size: number;
}

/* ---------- API dictionary / dynamic module ---------- */

export interface SchemaField {
  name: string;
  type: FieldType;
  required: boolean;
  description?: string | null;
  default?: unknown;
  format?: string | null; // e.g. "uri" for image/url fields
}

export interface ApiSchema {
  inputs: SchemaField[];
  outputs: SchemaField[];
}

export interface ApiGroup {
  id: string;
  name: string;
  description?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ApiGroupCreate {
  name: string;
  description?: string | null;
}

export interface DynamicApi {
  id: string;
  name: string;
  slug: string;
  group_id: string | null; // null => "未分组"
  module_id: string;
  schema: ApiSchema;
  status: PublishStatus;
  version: number;
  description?: string | null;
}

export interface DynamicApiCreate {
  name: string;
  slug: string;
  group_id?: string | null;
  module_id: string;
  schema?: ApiSchema | null;
  description?: string | null;
}

export interface DynamicApiUpdate {
  name?: string | null;
  slug?: string | null;
  group_id?: string | null;
  module_id?: string | null;
  schema?: ApiSchema | null;
  status?: PublishStatus | null;
  description?: string | null;
}

export interface CodeModule {
  id: string;
  name: string;
  code: string;
  declaredSchema: ApiSchema;
  reuse_count: number;
  description?: string | null;
}

export interface ModuleExecuteRequest {
  inputs: Record<string, unknown>;
  timeout: number;
  memoryMb: number;
}

export interface ModuleExecuteResult {
  success: boolean;
  moduleId?: string | null;
  result: unknown;
  extras: Record<string, unknown>;
  logs: string;
  error?: string | null;
  durationMs: number;
  timedOut: boolean;
  limitsApplied: string[];
}

/* ---------- Workbench canvas ---------- */

export const WIDGET_SCHEMA_VERSION = 1;

export interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Widget {
  id: string;
  type: WidgetType;
  props: Record<string, unknown>;
  bounds: Bounds;
  groupId?: string | null;
  schemaVersion: number;
}

export interface EdgeEndpoint {
  widgetId: string;
  port: string;
}

export interface EdgeBinding {
  kind: EdgeKind;
  field?: string | null;
  fieldType?: "string" | "number" | "boolean" | "url" | "object" | "array" | "state" | null;
}

export interface Edge {
  id: string;
  from: EdgeEndpoint;
  to: EdgeEndpoint;
  binding: EdgeBinding;
}

export interface WorkbenchLayout {
  schemaVersion: number;
  widgets: Widget[];
  edges: Edge[];
}

export interface WorkflowPreview {
  workflowId: string;
  name: string;
  nodeCount: number;
  nodes: string[];
  lastRunState?: RunState | null;
}

export interface ProgressEvent {
  runId: string;
  done: number;
  total: number;
  state: RunState;
  lastNode?: string | null;
  error?: string | null;
  message?: string | null;
}

/* ---------- Workflow / DAG ---------- */

export interface NodeParam {
  name: string;
  value?: unknown;
  ref?: string | null; // {{$node.A.p1}}
}

export interface WorkflowNode {
  id: string;
  type: "api" | "code" | "timer" | "subworkflow" | "builtin";
  name: string;
  /** Built-in (n8n-style) operation id when type === "builtin". */
  op?: string | null;
  apiId?: string | null;
  code?: string | null;
  refWorkflowId?: string | null;
  timerExpr?: string | null;
  params: NodeParam[];
  position: { x: number; y: number };
}

export interface WorkflowEdge {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string | null;
  targetHandle?: string | null;
}

export interface WorkflowDefinition {
  id: string;
  name: string;
  description?: string | null;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  parentWorkflowId?: string | null;
  enabled: boolean;
}

export interface WorkflowCreate {
  name: string;
  description?: string | null;
  parentWorkflowId?: string | null;
}

export interface WorkflowUpdate {
  name?: string | null;
  description?: string | null;
  nodes?: WorkflowNode[] | null;
  edges?: WorkflowEdge[] | null;
  enabled?: boolean | null;
}

export interface ExecuteRequest {
  overrides: Record<string, unknown>; // this run only, never persisted
  triggeredBy: string;
}

export interface ExecuteResponse {
  runId: string;
  state: RunState;
  workflowId: string;
}

export interface RunRecord {
  runId: string;
  workflowId: string;
  state: RunState;
  done: number;
  total: number;
  lastNode?: string | null;
  failedNodeId?: string | null;
  triggeredBy?: string;
  created_at?: string | null;
  updated_at?: string | null;
  result?: {
    error?: string;
    lastNode?: string;
    outputs?: Record<string, unknown>;
    nodes?: Record<string, Record<string, unknown>>;
  } | null;
  error?: string | null;
}

export interface SubWorkflowCreate {
  name: string;
  description?: string | null;
  position?: { x: number; y: number };
}

export interface SubWorkflowCreated {
  parentWorkflowId: string;
  childWorkflowId: string;
  nodeId: string;
  node: WorkflowNode;
}

export interface ScheduleCreate {
  intervalSeconds: number;
  enabled: boolean;
}

export interface ScheduleInfo {
  workflowId: string;
  intervalSeconds: number;
  enabled: boolean;
}
