# 部署基线报告 v1（第 1 阶段交付）

> 日期：2026-12-01；冻结 tag：`phase1-baseline-20261201`（提交 SHA 见 tag）
> 范围：单实例部署 + 单用户顺序基线。不含并发/容量结论；不含流式（第 2 阶段）。
> 本报告的**第一读者是第 2 阶段（感知延迟/流式）**：第 1 节给结论，第 7 节是交接清单。

---

## 1. 结论摘要

- 单实例、单租户、共享密码的 demo 部署成立：容器重启后会话/笔记/索引/记忆都在；`/healthz` 可探活。
- **时间几乎全花在 LLM 生成**：qa 的 server 耗时 95% 是 `llm_call`；检索+embedding <5%，不是热点。
- qa 单轮（n=100）：客户端 P50 **5.47s** / P95 **8.80s**；首条可见反馈（SSE `progress`）P50 **0.22s**——SSE 经反向代理逐条到达，问题不在"有没有反馈"，在"反馈之后要等整段生成完"。
- coach 的 P95 长尾（51s）来自**工具轮**（单 run 最多 3 次 LLM、5.07 万 tokens），不是聊天本身；流式文本无法解决工具等待。
- collect / read 在本部署未开放（未配置 key）；note 的沉淀路径依赖 read/collect 产出的 report，**无 key 下不可测**。三者如实标 N/A。
- 单用户下无 429、无 OOM、无 SQLite 写锁；出现过 1 次 93s 的 provider 慢响应（成功）。

## 2. 测试环境

| 项 | 值 |
|---|---|
| 拓扑 | Internet → Caddy（:8080，HTTP，basic auth，noindex）→ uvicorn 单 worker → 命名卷 `/data` |
| 服务器 | 阿里云 ECS 经济型 e（2 vCPU / 2 GB / 40 GB ESSD Entry，5 Mbps 按流量），Ubuntu 24.04，2 GB swap |
| 容器 | Docker 29.10 / compose v5；app 内存上限 1.5 GiB；时区 Asia/Shanghai |
| chat 模型 | `deepseek-flash`（DeepSeek OpenAI 兼容端点） |
| embedding 模型 | `text-embedding-v3`（阿里云百炼 OpenAI 兼容端点） |
| 代码版本 | tag `phase1-baseline-20261201`；部署镜像带 `GIT_COMMIT` 标记，`/healthz.commit` 可核对 |
| 语料 | 合成 demo 语料 24 篇（redis / spring-boot / docker 各 8），正文约 24.9k 字符，分块 114 个 |
| 语料校验和 | sha256 `1ea74be877d9042eecf751ae47d58582f02f477f2d55470ad8bfedb0b8694698` |
| 问题集 | 固定 20 条（7/7/6），sha256 `473c3e62c7f8ed5a6c4bcca563bc33aead06be9a5d6211f12f8f3979306c03ee`（原文不公开） |

## 3. 指标契约

| 指标 | 定义 | 来源 |
|---|---|---|
| client T_end | POST /run 前 → SSE `final`/`interrupt`/`error` 到达 | 测量脚本单调时钟 |
| server T_end | worker 内耗时（`web_run_end.elapsed_s`） | 审计日志 |
| first_visible | POST /run 前 → 首条 SSE `progress` | 脚本；服务端 `first_progress_s` 对照 |
| **T_first_token** | **第 1 阶段不存在（无 LLM 流式）→ N/A** | —— |
| 成功率 | 成功终态占比；qa 以 `final`、coach/note 以 `interrupt` 为成功；错误样本计入分母 | 脚本 |
| P50/P95 | **nearest-rank**（`ceil(q/100×n)-1`） | 脚本 |
| tokens | 同 `run_id` 的 `llm_call.prompt/completion` 求和 | 审计日志 |
| 配对 | 客户端每 run/resume 段 ↔ `web_run_end`，按 thread 顺序一一对应；warmup 参与配对、不进统计 | 脚本 |

## 4. 结果（2026-12-01，单用户顺序）

| 场景 | n | 成功率 | client P50 | client P95 | server P95 | first_visible P50/P95 | tokens 中位 in/out | LLM 耗时占比 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **qa 单轮** | 100 | 100% | 5.47s | 8.80s | 7.5s | 0.22/0.24s | 3322/782 | **95%** |
| qa 多轮（10 会话×3） | 30 | 100% | 6.20s | 11.20s | 10.6s | 0.20/0.22s | 2820/806 | 96% |
| coach（route+12 轮 resume） | 13 | 100% | 6.28s | 51.27s | 50.3s | 9.28/24.23s | 2384/598 | 97% |
| note | — | — | **不可测**：只沉淀 read/collect 的 report；无 key 下为空路径（0.2s） | | | | | |
| collect / read | — | — | **N/A：功能未开放**（未配置 Tavily/Firecrawl key） | | | | | |

- 客户端与 server 差约 1s（SSE 1 秒轮询 + 网络）；qa 多轮第 2、3 轮把历史带进 prompt，P95 比单轮高约 2.4s。
- 时间归因其余部分：图调度/SQLite 写与检索各占个位数百分比，详见第 5 节。
- **coach 行的解读注意**：13 段来自**同一个会话**（route + 12 次 resume），其中 7 段是问卷阶段（每段 1 次 LLM，1–6s）、6 段是授课轮（每段 1–3 次 LLM，18–51s，tokens 随历史与工具轮增长到 1.5–5.1 万）。P50/P95 混合了两个阶段，且样本共享上下文、**不构成独立分布**——该行只用于机制验证（interrupt/resume、工具轮、长尾成因），不作为 coach 延迟承诺或优化目标。

## 5. 时间归因与异常记录（计划 6.4 对照）

| 现象 | 实测 | 结论/交接 |
|---|---|---|
| `llm_call.elapsed_s` 占大头 | 是：95%/96%/97% | 第 2 阶段流式的主要收益空间在此 |
| 检索/embedding 慢 | 否：合计 <5%；单次查询 embedding 0.02–0.3s | 不做检索定向修复；复测勿改分块/召回参数 |
| 首进度慢但 LLM 快 | qa 否（0.22s）；**coach 首进度 P50 9.3s 来自工具轮**；SSE 1s 轮询对每个事件最多加 ~1s | 第 2 阶段改事件通知（低成本）；工具等待用进度上报缓解，不宣称流式能治 |
| 单用户 429/超时 | 无 429；1 次 provider 慢响应（单次调用 93.1s，成功） | 记录即可；限流留第 3 阶段 |
| `database is locked` | 未出现（单用户顺序） | 维持已知限制 |
| 内存/CPU 持续上升 | 否：CPU avg 3.09% / max 110.65%；内存 avg 12.17% / max 14.45%（212MiB / 1.5GiB）；无 OOM | 只记录，不作容量结论 |

## 6. 异常与排除

1. **collect / read 未开放**（无 key）：S4/S5 未测量，不视为漏跑；直接调用会得到 SDK 原始报错（已知限制）。
2. **note 不可测**：`note` 命令只沉淀 read/collect 产出的 report，本部署无法产出 report → 冒烟只能验证空路径。
3. **coach 会真实调用工具**：12 轮里调用了 roadmap 更新、里程碑验收与 note 工具，单 run 最多 3 次 LLM / 5.07 万 tokens / 50.3s——基线教练场景包含了工具轮的真实成本。coach 基线只有 1 个会话；测量里其余"单轮会话"来自冒烟与并发验证（S7），不进基线表；qa 的 3 次热身在同一会话内，没有单独成会话。
4. 该次 note 工具写入了知识库（新增 1 篇、合并 1 篇语料笔记）；**已从测量前备份恢复语料**，sha256 与上表一致。qa/qa_multi 两波均早于写入，数字对应冻结语料。
5. **thread_id 同秒碰撞**：`learn-YYYYMMDD-HHMMSS` 秒级 ID，两个会话同秒创建会得到同一 ID，第二个 `/run` 返回 409。错开 1 秒后两会话并发 ask 均成功（6.4s / 8.4s，无事件串扰）。修复属第 3 阶段（用户前缀）。
6. 观测口径瑕疵：resume 段的 `web_run_end.command` 记为 `note`（runner 对 Command 载荷的固定取值），服务端按 command 聚合会把 coach resume 误计——客户端场景表不受影响；列入第 2 阶段修复。

## 7. 给第 2 阶段的输入（交接重点）

### 7.1 流式收益的评估基线

- qa 单轮 P50 5.47s 中约 95% 是一次非流式 LLM 生成；用户在此期间**没有任何增量文本**（只有 progress 心跳类事件）。
- 首条 progress 已经 0.22s 到达，说明瓶颈不是"前端收不到事件"，而是**生成完才出现答案**。
- 流式的目标口径：`T_first_token`（第 1 阶段为 N/A）+ 现有 `first_visible`；**总延迟允许不变，不允许用感知延迟冒充总延迟**。

### 7.2 有证据的定向修复候选（按收益排序）

1. **SSE 1 秒轮询改事件通知**：服务端 `first_progress_s` 与客户端 `first_visible` 之差 ≤~1s 的直接来源；对所有命令生效，低成本。
2. **qa 流式**（主工作项）：`stream=True` + SSE 增量事件；预期把"答案开始出现"的时间从 ~5s 降到首 token 级（以 provider 首 token 为准，需实测）。
3. **coach 工具轮进度**：首进度 P50 9.3s 是工具执行导致；可评估工具开始时主动推 progress（现有 `pipeline_step` 事件可复用），**不要**指望文本流式改善工具等待。
4. 不做：检索参数、分块、top_k、模型切换——本批数据显示它们不是延迟热点。

### 7.3 第 2 阶段必须一起做的观测改造

- 修 `resume` 段 `web_run_end.command` 被记成 `note` 的口径问题（或单独记 `kind=resume`）。
- 新增 `llm_first_token` 类事件（耗时、site、run_id 不变）。
- 保持 `run_id` 聚合口径与 pairing 规则不变，保证本报告可同口径对比。

### 7.4 同口径复测方法

- 语料/问题集 checksum 见第 2 节；复测前先核对语料 sha256 未变。
- 测量脚本在私有目录 `scripts/deploy_baseline/`（不进公开仓库）；命令模板：
  `measure.py --scenarios qa --samples 100 --warmup 3`（附 `--audit` 归因）。
- 变量锁死：模型、提示词、温度、分块、召回参数在 before/after 两轮必须完全一致。
- 若在测量中触发了 coach 的写工具，测完需按第 6.4 节方式恢复语料并核对 checksum。

### 7.5 继承的已知限制（第 2 阶段开工前先看一眼)

- 单进程单 worker；SSE 单消费者 + 1 秒轮询；thread_id 秒级、同秒碰撞。
- 共享 basic auth（无用户体系）；SQLite 单文件（本批未出现写锁）。
- collect/read 未开放；note 依赖 read/collect report，当前不可测。
- 语料为合成 demo；不含个人真实笔记。

## 8. 成本口径

- 本批 token：qa/qa_multi/coach 两波有效测量 chat 68.2 万 + embedding 0.36 万；全周期（含建索引、验证、冒烟）累计 **76.3 万 tokens**（阶段预算上限 100 万，停止线 80 万，未触发）。
- 单次 qa 成本 ≈ 3322 输入 + 782 输出 tokens（中位）；coach 工具轮 run 最高 5.07 万 tokens。
- **单价未在本报告固化**：对外分享前需按 provider 当期价目表（DeepSeek / 阿里云百炼）核对并填入；本报告只保证 token 口径。

## 9. 附：数据与产物位置（私有）

- 原始数据与审计导出：`scripts/eval_runs/deploy_baseline_20261201_*`（raw.jsonl / summary.csv / audit-export.jsonl / report.md）。
- 服务器备份：测量前 / 测量后各一份（命名卷 tar，恢复演练已做过一次）。
- 实施细节（含服务器操作与踩坑）：`docs/internal/plan/DEPLOY_IMPL_LOG.md`。
