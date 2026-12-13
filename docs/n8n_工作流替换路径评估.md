# n8n 工作流替换路径评估（v1.1）

> 对应需求第 8 条：参考 n8n 开源项目；若重新实现其节点过于麻烦，检索「如何把项目中的工作流直接替换成 n8n 的工作流」。
> 结论日期：2026-12-13；v1.1 修订：2026-12-14
>
> **版本变更**
> - v1.0：初次评估，结论「借鉴而非替换」，给出路径 A/B/C。
> - v1.1：修订第一节中一条过于保守的许可判断，补入官方精确判定标准；新增与 `docs/n8n_FastAPI_架构替换调研.md` 的交叉引用。其余结论不变。

## 一、结论先行

**不建议替换，且本次已按「借鉴而非替换」落地。**

理由：

1. **许可约束**：n8n 主仓库源码采用 **Sustainable Use License（可持续使用许可 / fair-code）**，不是 OSI 开源许可。允许自用、修改、内部业务用途、个人项目与学习研究；但**把 n8n 嵌入自己的产品（官方称 n8n Embed / OEM）、白标、作为服务托管并对外提供工作流编辑能力，需要单独商业协议与付费**。
   > **v1.1 修订**：v1.0 原写「Xore_V2 是带自有编辑器的独立桌面产品，落入需要商业许可的范围」，缺少前提，过于保守。按官方 License FAQ 与支持中心（2026-10-06 更新），**判定标准不是有没有自研 UI，而是谁控制工作流逻辑**：只有组织内成员创建/修改工作流、最终用户仅通过 API/Webhook **触发**预置工作流 → 社区版免费（官方明文允许 "n8n as a backend processing engine in your own product" 与 "Triggering or executing pre-built workflows via API or webhooks is fine"）；若组织外部用户能通过**自定义 UI / n8n API / MCP / AI Agent** 创建或配置工作流 → 需商业授权，且**n8n 是否隐身无关**（"The custom UI layer does not change the nature of the use"）。本项目核心卖点正是用户自编排工作流 + 代码模块 + 动态 API 字典，若对外提供，落入后者；若仅个人/内部自用，则合规无成本。详见 `docs/n8n_FastAPI_架构替换调研.md` 第一、五节。
2. **架构冲突**：本项目核心是「代码模块 → 动态 API → API 字典 → 统一网关 `/invoke/{api_id}` → 工作流 DAG → 工作台 Widget」这条链路，还有 overrides 仅本次运行、独立子进程沙箱、投屏动态 API 等自研机制。换成 n8n 的工作流 JSON 与执行引擎，等于废弃 P0–P5 已验收的大部分底座。
3. **需求性质**：第 1–7 条本质是画布交互问题（右键菜单、框选、快捷键、属性联动、分组目录），用现有 `@xyflow/react` 13.1 即可补齐，不需要换引擎。
4. **节点规模**：n8n 的 400+ 节点里绝大多数是**外部 App 集成节点**（依赖凭据体系与第三方服务），这部分本项目的正确对应物是「动态 API + 代码模块」，复制没有价值。真正通用的核心节点约 30 个，已在本次以内置节点形式实现。

## 二、已完成：借鉴而非替换

- 画布交互按 n8n 风格重做：右键菜单接管画布操作、左键拖拽框选、分组可折叠 + 搜索的添加面板、按点击位置落点、复制/剪切/粘贴/删除快捷键、选中联动属性栏。
- 新增 `desktop/frontend/src/components/workflow/nodeCatalog.ts`，按 n8n 的分组方式组织默认节点：**触发器 / 流 / 数据转换 / 核心**，共 33 个节点，覆盖截图中的 If、Switch、Filter、Merge、Loop Over Items、Wait、Stop and Error、Edit Fields (Set)、Code、Aggregate、Summarize、Sort、Limit、Remove Duplicates、Rename Keys、Split Out、Date & Time、Crypto、Compression、Convert to File、Extract From File、HTML、Markdown、XML、HTTP Request、Execute Sub-Workflow、Webhook、Manual/Form Trigger 等。
- 这些节点**不是装饰**：后端 `WorkflowNode.type` 扩展 `builtin` + `op` 字段，引擎 `_dispatch` 增加分支，`backend/app/services/runner/builtin.py` 用纯标准库实现全部 30 个 op（含 wait 异步、http_request 线程化、文件桥复用 `/files/{id}`）。它们同样支持 `{{$node.X.result}}` 引用、overrides 与进度事件。
- 目录与组件面板都做了**来源解耦**：`registerNodeGroup()` 与弹框的「扩展来源」分组预留后续注入；动态 API 分组由 API 字典实时生成，并按发布状态确定性置灰。
- 回归保证：`tests/test_builtin_nodes.py` 会解析前端目录，断言每个暴露的 op 都有后端实现，防止出现「只有图标、点了没反应」的假节点。

## 三、若将来仍决定替换：三条路径

### 路径 A（推荐，当前状态）— 保留自研引擎，持续借鉴交互与节点语义
- 新增节点：在 `nodeCatalog.ts` 加一条 spec，在 `builtin.py` 的 `OPS` 加同名 handler，跑 `tests/test_builtin_nodes.py` 覆盖检查。
- 新增组件：往 `Workbench.tsx` 的 `pickerGroups` 追加分组/项，或调用目录注册接口。
- 成本最低，且不破坏已验收链路。

### 路径 B — 自托管 n8n 作为「外部执行后端」，保留 Xore_V2 前端画布
适合想用 n8n 的执行能力、但不想重写自己 UI 的场景。

1. 单独部署 n8n Community 实例（Docker / npm），仅内部使用，符合 SUL 的内部业务用途。
2. 在 `backend/app/api/dictionary.py` 的 `invoke_api` 旁增加一个「n8n transport」：把工作流入参映射为 n8n 执行请求。
3. 通过 n8n 公开 REST API 操作（`X-N8N-API-KEY` 认证）：
   - `GET/POST /api/v1/workflows`、`GET/PATCH/DELETE /api/v1/workflows/{id}`
   - `POST /api/v1/workflows/{id}/activate`、`/deactivate`
   - 编辑器内部前端 API：`GET /rest/workflows/{id}` 取完整 workflow JSON（Embed 文档明确使用该端点）
   - 执行记录通过 Executions / API 查询
4. 前端保持现有画布；保存时把 `WorkflowDefinition`（`nodes`/`edges`/`params`/`op`）**双向转换**为 n8n 的 `{nodes:[{type,typeVersion,parameters,position,...}], connections:{...}}`。
5. 主要改造量：映射层、凭据体系、执行状态/进度事件对齐、错误语义对齐。投屏、沙箱、动态 API 字典仍保留。

> 注意：若让**外部用户**通过你的界面/n8n API/MCP/AI Agent 创建或修改工作流逻辑，官方文档明确要求商业许可，无论编辑器是不是 n8n 原生 UI。

### 路径 C — 全量替换成 n8n 编辑器与引擎
1. 先取得 **n8n Embed 商业许可**（官方需签署协议并付费），否则白标/产品内嵌不符许可。
2. 前端：Electron 壳改为加载自托管 n8n 的编辑器页面，或 iframe 嵌入（Embed 方案）。
3. 后端：删除 `services/runner/engine.py`、`sandbox/`、`api/dictionary.py` 等自研执行链；工作台 Widget 的「绑定工作流」改为指向 n8n workflow id。
4. 数据迁移：现有 `workflows.json`、`runs.json`、API 字典、代码模块需要一次性转换或废弃；`overrides` 机制要改用 n8n 的 workflow 输入/表达式。
5. 代价：P0–P5 的 32 项验收与二维码端到端专项基本要重新做；工作台 → 工作流 → 动态 API → 代码模块这条链路不再成立。

## 四、决策建议

- 当前阶段（个人/内部使用、需要自研动态模块能力）：**保持路径 A**。
- 若后续只需要 n8n 的成熟调度与外部集成执行能力：**优先评估路径 B**，改动集中在映射层。
- 只有当产品定位变成「对外提供工作流自动化 SaaS」且已谈妥 Embed 商业许可时，才考虑路径 C。

## 五、参考来源（检索于 2026-12-13）

- n8n 官方许可说明：<https://docs.n8n.io/sustainable-use-license>、<https://docs.n8n.io/n8n-community-license/community-license/license-faq>
- n8n 支持中心「Which license do I need for my use case?」：<https://support.n8n.io/article/can-i-use-your-license-for-my-use-case>（明确外部用户可打开编辑器/修改工作流逻辑需商业许可）
- n8n Embed 工作流管理（含 `/rest/workflows/{id}`）：<https://docs.n8n.ac.cn/embed/managing-workflows>
- n8n 公开 REST API（`/api/v1/workflows`、`X-N8N-API-KEY`）：<https://docs.n8n.io/api/>
- n8n 内置核心节点文档（Switch 等）：<https://docs.n8n.io/integrations/builtin/core-nodes/>

**v1.1 补充来源（2026-12-14）**：
- License FAQ 的 "n8n as a backend engine in your own product" 与 "Workflow building, credentials and control" 两节：<https://docs.n8n.io/n8n-community-license/community-license/license-faq>
- n8n 支持中心（2026-10-06 更新）：<https://support.n8n.io/article/can-i-use-your-license-for-my-use-case>
- 后续架构级调研（含 n8n + FastAPI 全量替换的能力映射与三大矛盾）：`docs/n8n_FastAPI_架构替换调研.md`
