# 「n8n + FastAPI 完全替代后端与中间层，只构筑前端」架构调研（v1.0）

> 调研日期：2026-12-14
> 调研范围：许可合规性、现有系统职责迁移映射、技术集成方式、桌面端部署形态、方案对比与决策点
> 关联文档：`docs/n8n_工作流替换路径评估.md`（v1.1 已同步修订）、`项目架构骨架方案_待审核.md` v13.1
> 说明：本文是技术调研与风险分析，不构成法律意见；涉及对外分发时以 n8n 书面回复（`license@n8n.io`）为准。

---

## 〇、结论先行

**技术上可行，但对本项目的当前定位，不建议直接全量替换；且这次调研推翻了我上一轮评估中一句过于保守的判断。**

三个核心结论：

1. **上一轮「只要是带自有编辑器的独立桌面产品，就落入需商业许可范围」的说法不准确，此处修订。** n8n 官方 License FAQ 明确写有：

   > *You can use n8n as a backend processing engine in your own product under the Community license, as long as only your backend communicates with n8n, and end users do not access n8n UI or configure n8n workflows.*

   也就是说，**「自研前端 + n8n 隐身后台 + 只有你的后端与 n8n 通信」正是官方点名允许的架构**，社区版免费。真正判定标准不是「有没有自研 UI」，而是 **谁控制工作流逻辑（who controls the workflow logic）**。

2. **但恰恰是这条标准，让本项目的核心卖点踩在红线上。** 官方同页的反例正是「SaaS platform with embedded workflow builder」：用户通过**自定义 UI** 搭自己的自动化、n8n 在后台跑、用户看不到 n8n 界面 —— 官方判定 **This is not allowed**，并明确：

   > *The custom UI layer does not change the nature of the use.*
   > *The SUL test is not about UI visibility — it is about who controls the workflow logic.*
   > *Triggering or executing pre-built workflows via API or webhooks is fine.*

   Xore_V2 的产品价值正是「用户自己编排工作流 + 一等公民代码模块 + 动态 API 字典 + `/invoke/{id}` 网关 + 工作台连线绑定」。因此：
   - **个人 / 组织内部自用** → 社区版免费，任何架构都合规；
   - **对外提供、让最终用户自己编排** → 需要商业授权（Enterprise / OEM），且**换成 n8n 隐身后台并不能规避**，反而因为执行引擎真的变成 n8n，让「产品价值是否实质上来自 n8n 功能」这一条更难辩解。

3. **「n8n + FastAPI 完全替代后端和中间层」并不会让 FastAPI 变薄，反而会变厚，同时新增一整套基础设施。** n8n 是**执行引擎**，不是**管理平面**：API 字典、代码模块、归属分组、slug 白名单、发布状态、schema 双向定义、版本快照/回滚、投屏 service、工作台布局、配置日志——这些在 n8n 里**没有任何对应概念**，必须全部由 FastAPI 重新实现或保留。净效果是：删掉约 60% 自研后端 → 用 FastAPI 重写中间层 → 再额外运维一个 n8n 实例（3.0 起强制 Docker）。

**建议的调研推进方向**：先锁定第九节的三个决策点（产品定位 / 是否保留前端编排 / 能否接受 Docker），再决定走第六节的哪条方案。在决策点未定前动代码，返工成本极高。

---

## 一、上一轮评估的修订记录

`docs/n8n_工作流替换路径评估.md` v1.0 第 12 行写的是：

> *Xore_V2 是带自有编辑器的独立桌面产品，落入需要商业许可的范围。*

**修订为**：这一判断缺少「工作流逻辑由谁控制」的前提。按 2026-10-06 更新的官方支持文章与 License FAQ：

| 事实 | 判定 |
| --- | --- |
| 只有你或组织内成员创建/修改工作流 | 社区版免费 |
| 最终用户**触发**你预先搭好的工作流（API / Webhook） | 社区版免费，官方明文 *Triggering ... is fine* |
| 最终用户通过**自定义 UI / n8n API / MCP / AI Agent** 创建或配置自己的工作流 | 需商业授权，**与是否看得见 n8n 界面无关** |
| 凭据是用户自己的还是你方的 | **次要因素**（FAQ 2026 版已明确「key question is not whose credentials are used, but who controls the workflow logic」；早期社区口径更严，若涉及租户凭据仍建议书面确认） |
| 白标 / 去掉 n8n 品牌 | 任何授权都买不到；OEM 要求保留 n8n branding |

其余结论（n8n 工作流 JSON 与本项目契约冲突、节点规模以外部集成节点为主、第 1–7 条本质是画布交互问题）依然成立，不修订。

---

## 二、现有系统职责清单（基于实际代码）

### 2.1 后端 / 中间层路由盘点

| 模块 | 文件 | 端点（摘要） |
| --- | --- | --- |
| 系统 | `api/system.py` | `/health`、`/api/v1/info` |
| 动态 API 字典 | `api/dictionary.py` | `/api/v1/api-groups` CRUD、`/api/v1/api-dictionary` CRUD、`/{id}/versions`、`/{id}/rollback`、`/api/v1/code-modules` CRUD、`/code-modules/{id}/test-run`、**根路径** `POST /invoke/{api_id}` |
| 工作流 | `api/workflow.py` | `/api/v1/workflows` CRUD、`/{id}/preview`、`/{id}/execute`、`/{id}/runs`、`/{id}/schedule`、`/api/v1/runs`、子工作流 |
| 工作台 | `api/workbench.py` | `/api/v1/workbench/layout` GET/PUT |
| 文件 | `api/files.py` | `GET /files/{id}`、`POST/GET /api/v1/files` |
| 进度 / 投屏流 | `api/ws.py` | `WS /ws/run/{run_id}/progress`、`WS /ws/screen/{serial}` |
| 投屏状态 | `api/deck_state.py` | `/deck/state` GET/POST（乐观锁） |
| 投屏服务 | `api/mirror.py` | `/api/v1/mirror/transports`、`/status`、`/sessions/{serial}/open|close` |

### 2.2 服务与核心机制

- `services/runner/engine.py`：DAG 拓扑、`$node` 上下文、overrides 本次运行注入、子工作流递归与环检测、失败透传。
- `services/runner/builtin.py`：30 个 n8n 风格内置 op（纯标准库）。
- `services/runner/scheduler.py` / `progress.py`：定时器、run_id 进度事件与断线补发。
- `sandbox/executor.py` + `sandbox/child_runner.py`：`python -I` 独立子进程、import 白名单、超时强杀、Windows Job Object 内存限制、`xore.put_file()` 文件桥。
- `services/files/store.py`：文件 ID、路径穿越防护、`/files/{id}` 静态服务。
- `services/mirror/service.py` + `transports/{base,mock,scrcpy}.py`：投屏协议抽象。
- `core/{store,persistence,seed}.py`：JSON 原子写、版本快照/回滚、重启持久化。
- `core/config.py`：`127.0.0.1:8000` 单端口，serve 前端构建产物 + `/admin` 管理页。
- 前端：`desktop/frontend/src`（Electron 加载 `http://127.0.0.1:8000`），`scripts/start.bat` / `stop.bat` 一键启停。

---

## 三、目标架构长什么样

```
Electron / React 前端（只认 FastAPI 的 OpenAPI）
        │  HTTP + WS/SSE
        ▼
FastAPI 网关（BFF：鉴权、参数校验、契约输出、进度桥、文件桥、布局、投屏）
        │                                  │
        │ X-N8N-API-KEY（管理面）             │ POST /webhook/<path>（触发面）
        ▼                                  ▼
n8n main（编辑器/REST API/触发器）  ←→  n8n webhook/worker
        │  WebSocket task broker
        ▼
n8nio/runners sidecar（JS/Python Task Runner，external mode）
        │
   PostgreSQL + Redis（queue mode）／SQLite（仅开发）
```

**关键约束**：n8n 只在内网/独立 Docker 网络暴露，公网/前端入口只有 FastAPI；前端永远拿不到 n8n 的 URL、`executionId` 也只作不透明字符串。这是官方 FAQ「only your backend communicates with n8n」要求的技术落地形式。

---

## 四、逐项能力映射矩阵

图例：✅ 原生对应 ｜ 🔁 需映射/适配层 ｜ 🧱 必须由 FastAPI 重写或保留 ｜ ❌ 社区版不具备/需商业授权

| # | 现有能力 | n8n + FastAPI 承载方式 | 判定 |
| --- | --- | --- | --- |
| 1 | 代码模块一等公民（独立 CRUD、复用计数、schema 声明） | n8n Code 节点代码内嵌在 workflow JSON，**不是可复用实体**；近似方案：community node 包、或 FastAPI 自管模块表 + HTTP Request 回调 | 🧱 概念丢失，FastAPI 重写 |
| 2 | 动态 API 字典（分组、slug 白名单、发布状态、版本、描述） | n8n 只有 workflow + tags + active，**无 slug / 双 schema / 发布态** | 🧱 FastAPI 重写 |
| 3 | API 版本快照 + 回滚 | 社区版仅 **24 小时**工作流历史；完整版本历史与 Git source control 需 Enterprise | 🧱 保留自管 / ❌ |
| 4 | schema 双向定义（代码声明默认 + 中间层表单覆盖） | n8n 节点 `parameters` + 表达式，无「声明式默认 + 表单覆盖」语义 | 🔁 前端编排表单需重做 |
| 5 | 统一网关 `POST /invoke/{api_id}` | n8n Webhook（每工作流一个 path）或 FastAPI 路由转发；可等价但需重写映射、鉴权、错误码 | 🔁 |
| 6 | 独立子进程沙箱（`python -I`、白名单、超时、Job Object） | **Task Runner external mode**：`n8nio/runners` sidecar + broker，`N8N_RUNNERS_STDLIB_ALLOW` / `EXTERNAL_ALLOW` 白名单，可扩 `numpy/pandas` | ✅ 更强，但要 Docker sidecar |
| 7 | `xore.put_file()` → `/files/{id}` 二维码链路 | `Respond to Webhook` 可回 Binary File（不落盘）；S3 外部二进制存储**仅 Business/Enterprise** | 🧱 建议文件仍由 FastAPI 保管，n8n 只回 URL/base64 |
| 8 | DAG runner、`$node` 上下文、overrides | n8n items / `$('Node').all()` 表达式、Webhook 入参 + Set 节点；语义相近但不等价 | 🔁 映射层 |
| 9 | 子工作流 / 定时节点 / Wait | `Execute Sub-Workflow`、`Schedule Trigger`、`Wait` | ✅ 原生且更成熟 |
| 10 | 进度 WS `/ws/run/{run_id}/progress` + 断线补发 | 公开 API 无进度流；`/rest/push` 是**编辑器内部契约**（SSE/WS，非公开、升级易变）。可用 `GET /api/v1/executions/{id}` 轮询，或 n8n 回调 FastAPI 再推 SSE/WS | 🔁 自建进度桥 |
| 11 | 投屏 service + TransportAdapter + `/ws/screen/{serial}` | n8n 无对应概念；scrcpy 是需要长生命周期本地进程的场景 | 🧱 保留 FastAPI / 独立进程 |
| 12 | 工作台布局、Widget schemaVersion、连线绑定 | 与 n8n 完全无关 | 🧱 保留（FastAPI 或纯前端存储） |
| 13 | 配置日志、重启持久化、失败回滚 | n8n 存 PostgreSQL/SQLite，运维模型不同；执行数据需定期 prune | 🧱 保留自管 + 新增运维项 |
| 14 | 中间层 Web 管理页 `/admin` | 若让最终用户访问 n8n 编辑器 → **许可红线**；否则仍需自建管理页 | 🧱 / ❌ |
| 15 | 400+ 第三方集成节点、凭据体系、重试、队列模式 | **上一轮 `builtin.py` 只有 30 个纯标准库 op，完全不覆盖** | ✅ 这是换 n8n 的最大收益 |
| 16 | Electron 一键启停、单端口 8000、离线可用 | n8n 3.0 起强制 Docker，官方建议 2 vCPU / 4 GB | ❌ 见第五节矛盾 B |

**统计**：16 项中，n8n 原生可覆盖 3 项、需映射层 4 项、必须由 FastAPI 重写/保留 8 项、社区版不满足 1 项。**n8n 替换的是「执行引擎」，不是「后端 + 中间层」。**

---

## 五、三个决定性矛盾

### 矛盾 A：许可 —— 这是产品定位问题，不是架构问题

官方判定是**媒介中立**的：不管用户用 n8n 编辑器、你的自研界面、n8n API、MCP 还是 AI Agent，只要「组织外部的人能创建或配置工作流逻辑」就要商业授权。反过来说，**触发预置工作流是明确允许的**。

对本项目的直接推论：

| 若产品是 | 结论 |
| --- | --- |
| 个人/内部工具，你自己搭工作流，前端工作台只填参、点按钮、看结果/二维码/投屏 | 社区版免费，**n8n 隐身后台方案完全合规**；但要砍掉或内部化「用户编排工作流/建代码模块/建动态 API」这些界面 |
| 对外产品，客户在自研画布上编排、创建代码模块与动态 API | **需商业授权**，且 n8n 隐身不规避；OEM 还要求保留 n8n 品牌、按年度执行量签约（第三方口径约 5 万美元/年起，官方未公开定价，需 `sales@n8n.io` 询价） |

> 注意一个反直觉点：**换成 n8n 之后，「产品价值是否实质上来自 n8n 功能」变得更容易被主张**，因为执行引擎确实是 n8n 了。原本自研引擎时这条还与 n8n 无关。

### 矛盾 B：桌面端形态从「单个应用」变成「本地服务器集群」

| 维度 | 现在 | 换 n8n 后 |
| --- | --- | --- |
| 启动 | `start.bat`：Python venv + Electron | Docker Compose：n8n main + runner sidecar + PostgreSQL + Redis（queue mode）+ FastAPI + Electron |
| 资源 | 单进程，无硬性要求 | 官方 Docker Compose 建议 2 vCPU / 4 GB；代码沙箱还需 sidecar |
| 安装方式 | 3.0（2026-11-26 稳定于 3.4.1）**强制 Docker 部署**，npm/npx 安装已废除 | 用户机器必须装 Docker Desktop（Windows 上还涉及 WSL2 / Hyper-V） |
| 端口 | 8000 单端口 | 5678（n8n）、5679（broker）、FastAPI、Redis、PostgreSQL |
| 持久化 | JSON 原子写 | 数据库 + `N8N_ENCRYPTION_KEY` 灾备（丢了 key，所有凭据不可解密） |
| 升级 | 无外部依赖 | 需跑 Settings → Migration Report；3.0 移除了 Function/Function Item 等节点，需迁成 Code 节点 |

这会让「桌面应用一键安装、离线可用」的核心体验直接消失。

### 矛盾 C：沙箱不是「换了就更安全」，而是换了一类风险

自研沙箱是 `python -I` + import 白名单 + 超时强杀 + Windows Job Object，边界清晰、无外部 CVE 面。n8n 的 Python Code 节点由 Task Runner 隔离，官方明确 **internal mode 不安全、3.0 起废弃，生产必须 external mode**；而 2026 年已出现多个 Python 沙箱逃逸公告：

- `GHSA-9pq8-m8gp-4p53` / `CVE-2026-0863`：Python Task Runner 沙箱逃逸 → 任意代码执行（修复于 1.123.48 / 2.21.8 / 2.22.4）
- `CVE-2026-27494`：内置 Python 对象限制不足 → 读文件/RCE（修复于 2.10.1 / 2.9.3 / 1.123.22）

即换来更强隔离的同时，也换来**必须持续跟进 n8n 安全公告与版本升级**的运维义务。

---

## 六、方案对比

| 方案 | 描述 | 保留的前端 | 需要重写的 | 许可 | 部署 |
| --- | --- | --- | --- | --- | --- |
| **0 现状演进** | 保留自研引擎，继续按 `nodeCatalog.ts` + `builtin.py` 加节点；需要第三方集成时写 HTTP/Code 节点 | 100% | 无 | 无外部约束 | 现在的一键启停 |
| **1 n8n 作为可选执行后端（推荐先验证）** | 自研引擎与 n8n 并存；FastAPI 加一层 transport，把「n8n 型工作流」映射成 webhook 触发，前端画布不变 | ~95%（只改 `lib/api.ts` 契约与执行入口） | 适配层、进度桥、文件桥、凭据、映射/反向映射 | 内部自用合规；对外仍受红线 | 新增一个可选 n8n 实例，桌面端默认可不启 |
| **2 用户提出的全量替换** | n8n + FastAPI 承担全部后端/中间层，前端只做界面 | ~90%（工作台/画布/交互可复用，编排页语义需重做） | 中间层几乎全部重写 + 契约映射 + 进度/文件/投屏桥 + 部署脚本 + 验收 | 见矛盾 A | Docker 集群 |
| **3 产品化对外** | 先谈 Enterprise/OEM 商业授权，再决定 B 或 C | 视授权而定 | 同方案 2 + 品牌/SSO/凭据覆盖 | 需签约付费 | 服务器化 |

**方案 1 是本次调研建议的下一步**：它能在**不触碰许可红线、不破坏已验收链路**的前提下，用最小成本实测 n8n 是否能带来想要的收益（第三方集成、成熟调度、重试、队列）。如果实测后确认收益足够，再决定要不要走到方案 2。

---

## 七、若走方案 2：技术集成要点（可直接作为实施清单）

1. **触发面**：`POST /webhook/<path>`（生产 URL 需 workflow Active 后注册；别用 `/webhook-test`）。响应模式：短任务用 `When Last Node Finishes`，长任务用 `Respond Immediately` + 返回 `{{ $execution.id }}`，FastAPI 侧 `202 + job_id`。
2. **管理面**：`X-N8N-API-KEY`，`/api/v1/workflows`、`/api/v1/executions`、`/api/v1/credentials`。自托管所有版本都有 Public API；**≥2.14.0 才有 API Key scopes**（低版本非企业 Key 是账户全权限，要用独立 service user）；2.47.0 起支持 per-key 限流（默认 1200 读 / 600 写每分钟）。
3. **不要用 `/login` 拿 session 再调接口**，会撞暴力破解防护返回 429。
4. **进度**：`GET /api/v1/executions/{id}?includeData=true` 轮询或 n8n 回调 FastAPI → SSE/WS 给前端；**不要依赖 `/rest/push`**，那是编辑器内部契约。含 Wait 的长任务注意 `Respond to Webhook` 在 Wait 超过约 64 秒时不可靠。
5. **文件**：二维码这类产物让 FastAPI 继续提供 `/files/{id}`，n8n 只回 URL/base64；社区版无 S3 外部二进制存储（Business/Enterprise 才有）。
6. **沙箱**：`N8N_RUNNERS_MODE=external` + `n8nio/runners` sidecar（版本必须与 `n8nio/n8n` 一致），白名单走 `n8n-task-runners.json`；queue mode 下每个 worker 都要自己的 sidecar。
7. **凭据**：第三方密钥只放 n8n Credential 或 FastAPI Vault，`N8N_ENCRYPTION_KEY` 固定并纳入灾备；若涉及「租户凭据由 n8n 节点代为发起鉴权调用」，把这类调用留在 FastAPI 侧，可降低落入 Embed 判定的风险。
8. **网络**：n8n 不暴露公网；双向签名（HMAC + 时间戳）；`N8N_PAYLOAD_SIZE_MAX` 默认 16 MB。
9. **版本固定 + 回归**：升级前跑 Migration Report；把二维码端到端、36 项 pytest、14 项浏览器交互检查改成对 n8n 链路的等价验收。

---

## 八、工作量与风险小结

- **可复用**：工作台运行时画布、两个画布交互层（`components/canvas/*`）、Widget 模型、Electron 壳、投屏 UI、设置页、界面图与验收截图。
- **需废弃**：`engine.py`、`builtin.py`（30 op）、`sandbox/*`、`dictionary.py`、`scheduler.py`、`core/*` 的 JSON 持久化语义。
- **需新增**：FastAPI 中间层重写、n8n workflow JSON ↔ 本项目 `WorkflowDefinition` 双向映射、进度桥、文件桥、凭据与鉴权、Docker Compose/启停脚本、数据库迁移。
- **需重做验收**：36 项 pytest、二维码端到端 `QR_END_TO_END_OK`、14 项真实浏览器交互、重启持久化。
- **新增长期成本**：n8n 版本升级与 breaking changes、安全公告跟进、数据库/Redis 运维、执行数据 prune、加密 key 灾备。

---

## 九、需要你拍板的三个决策点

调研到这里，后续结论完全取决于以下三个回答：

1. **产品定位**：这个产品是**你个人/组织内部自用**，还是将来要**对外提供/售卖**？
   - 内部自用 → 社区版免费，方案 1/2 都合规，可放心继续调研；
   - 对外 → 先解决商业授权，否则架构做得再漂亮也过不了许可红线。
2. **核心能力取舍**：是否必须保留「用户在前端编排工作流 / 创建代码模块 / 定义动态 API」？
   - 必须保留 → 对外场景需商业授权，且前端不可能「只做界面」；
   - 可以砍掉（改成开发者在 n8n 内部预置流程，前端只做触发展示）→ 方案 2 立刻变得干净且合规，但产品性质变了。
3. **部署形态**：能否接受「用户机器必须装 Docker、应用变成本地服务器集群」？
   - 不能接受 → 方案 2 基本被否决，方案 1 的「n8n 作为可选远程/外部实例」更现实。

补充一个定位问题，会影响收益判断：**你主要想从 n8n 拿到什么？** 是 400+ 第三方集成节点、成熟调度/重试/队列、还是只想省掉自研引擎的维护？三者对应的最小方案并不相同。

---

## 十、参考来源（检索于 2026-12-14）

| 主题 | 来源 |
| --- | --- |
| 许可判定（核心） | <https://docs.n8n.io/n8n-community-license/community-license/license-faq>（含 "n8n as a backend engine in your own product"、"SaaS platform with embedded workflow builder"、"Workflow building, credentials and control" 三节） |
| 许可判定（支持中心，2026-10-06 更新） | <https://support.n8n.io/article/can-i-use-your-license-for-my-use-case> |
| SUL 三条限制 / `.ee.` 文件 | <https://docs.n8n.io/n8n-community-license/community-license/> |
| OEM / Embed 与品牌要求 | <https://n8nlogic.com/blog/n8n-white-label-embed-licence-2026>、<https://nordflux.de/en/guides/n8n-embed-oem-embedding-n8n-into-your-own-product> |
| API 认证与 scopes | <https://docs.n8n.io/connect/n8n-api/authentication/> |
| API 限流（2.47.0） | <https://docs.n8n.io/connect/n8n-api/rate-limits> |
| Webhook 响应模式 / 16 MB | <https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook> |
| Task Runner（internal/external、白名单） | <https://docs.n8n.io/deploy/host-n8n/configure-n8n/set-up-task-runners> |
| Python 沙箱逃逸公告 | <https://github.com/n8n-io/n8n/security/advisories/GHSA-9pq8-m8gp-4p53>、<https://nvd.nist.gov/vuln/detail/CVE-2026-27494> |
| queue mode / 二进制存储限制 | <https://docs.n8n.io/deploy/host-n8n/configure-n8n/scaling/enable-queue-mode> |
| S3 外部存储（Business/Enterprise） | <https://docs.n8n.io/hosting/scaling/external-storage> |
| 工作流历史（社区版 24h） | <https://docs.n8n.io/build/manage-workflows/view-change-history> |
| 自托管与 3.0 重大变更 | <https://n8n.io/hosting>、<https://docs.n8n.io/changelog/v30-breaking-changes> |
| 本项目契约 | `项目架构骨架方案_待审核.md` v13.1、`backend/app/api/*`、`backend/app/schemas/*` |
