# 部署基线报告 v1.1（第 1 阶段交付）

> 日期：2026-12-02；冻结 tag：`phase1-baseline-20261201`（提交 SHA 见 tag）
> 范围：单实例部署 + 单用户顺序基线。不含并发/容量结论；不含流式（第 2 阶段）。
> 版本说明：**v1 保留不动（测量快照原样）**；v1.1 只改三处被后续证据推翻/更新的内容——
> ① coach 长尾归因（"工具等待"→"工具轮内的生成等待"）；② coach 感知延迟补充 `max_silence` 补测数据；
> ③ 成本按实际时段与缓存命中重算。其余章节与 v1 逐字一致（细节未删）。

---

## 1. 结论摘要

- 单实例、单租户、共享密码的 demo 部署成立：容器重启后会话/笔记/索引/记忆都在；`/healthz` 可探活。
- **时间几乎全花在 LLM 生成**：qa 的 server 耗时 95% 是 `llm_call`；检索+embedding <5%，不是热点。
- qa 单轮（n=100）：客户端 P50 **5.47s** / P95 **8.80s**；首条可见反馈（SSE `progress`）P50 **0.22s**——SSE 经反向代理逐条到达，问题不在"有没有反馈"，在"反馈之后要等整段生成完"。
- ~~coach 的 P95 长尾（51s）来自工具轮（单 run 最多 3 次 LLM、5.07 万 tokens），不是聊天本身；流式文本无法解决工具等待。~~
  **v1.1 修正**：coach 长尾仍是"工具轮"形态（单 run 1–3 次 LLM、最高 5.07 万 tokens），但补测（2 个完整会话，见 §7.1）证明**工具执行本身 ≤0.2s**，等待来自**工具轮内/纯生成轮的 LLM 生成**——即流式/生成期心跳正是对症手段，而不是无效。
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
| **max_silence**（v1.1 新增） | 每轮三间隔取最大：turn start→首事件、相邻实质事件、末事件→turn end；turn start=客户端发 POST 时刻，turn end=interrupt/final/error 到达（不是 done）；keep-alive/done 不计；零事件轮=整轮静默 | 补测脚本（§7.1） |
| **max_silence_kind** | 最长静默发生的段：start / generation / tool / memory / terminal（由事件类型判断） | 补测脚本 |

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
- **v1.1 补充**：coach 的分布性问题另由 2026-12-01 的 `max_silence` 补测回答（2 个完整会话，§7.1）；本表 coach 行保持测量快照原样，不重算。

## 5. 时间归因与异常记录（计划 6.4 对照）

| 现象 | 实测 | 结论/交接 |
|---|---|---|
| `llm_call.elapsed_s` 占大头 | 是：95%/96%/97% | 第 2 阶段流式的主要收益空间在此 |
| 检索/embedding 慢 | 否：合计 <5%；单次查询 embedding 0.02–0.3s | 不做检索定向修复；复测勿改分块/召回参数 |
| 首进度慢但 LLM 快 | qa 否（0.22s）。coach 的 first_visible 只在 4/13 段有值（含副作用段的选择性子集）；~~来自工具轮~~——**v1.1 修正：补测证明工具执行 ≤0.2s，首进度/长静默的等待几乎全是 LLM 生成**（纯生成轮整轮无事件）。SSE 1s 轮询对每个事件最多加 ~1s | 第 2 阶段改事件通知（低成本）；coach 的方向是**生成期信号（流式/心跳）**，不是工具进度上报 |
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
7. **v1.1 新增｜补测过程异常**：① 首轮补测试跑作废（2 个会话未跑满）——后台沉淀的合并候选确认被旧客户端误标为 survey，且遇 1 次 Caddy→app 瞬时不可达（502，请求从未到达 app，容器无重启/OOM）；修正客户端后重跑。② 补测期间每个会话的后台沉淀都会向知识库新建笔记（属产品行为），已按 §6.4 方式在会话间/结束后恢复语料，三次校验回到上表 sha256 与 114 块。作废轮数据保留但**不并入统计**。

## 7. 给第 2 阶段的输入（交接重点）

### 7.1 流式收益的评估基线

- qa 单轮 P50 5.47s 中约 95% 是一次非流式 LLM 生成；用户在此期间**没有任何增量文本**（只有 progress 心跳类事件）。
- 首条 progress 已经 0.22s 到达，说明瓶颈不是"前端收不到事件"，而是**生成完才出现答案**。
- 流式的目标口径：`T_first_token`（第 1 阶段为 N/A）+ 现有 `first_visible`；**总延迟允许不变，不允许用感知延迟冒充总延迟**。
- **coach 的 `max_silence` before 数据（v1.1 新增，2026-12-01 补测，2 个完整会话 / 30 段）**：
  每会话 route + survey 6 轮快答 + planning 1 轮确认 + coaching 6 条真实内容追问；语料/模型/config 全程锁定、未加 ack/流式。
  - session 级：A 全会话中位 7.0s/最大 25.2s（coaching 中位 20.2s/最大 25.2s，IQR 14.7–22.7，T_end 中位 12.2s）；B 全会话中位 17.2s/最大 25.0s（coaching 中位 18.7s/最大 24.2s，IQR 18.0–21.5，T_end 中位 19.4s）；静默轮 A 11/15、B 9/15。
  - 纯生成 coaching 轮：**13–25s（多数 19–25s）整轮无任何事件**，两会话一致；survey 快答轮 1.2–5.2s 整轮静默，也完全重复。
  - 最长静默 kind（每轮最长间隔）：**generation 20/30（67%）**、terminal 7、start 3；仅 coaching 轮 generation 8/12（67%）。
  - 最长静默原始值前四：25.2s（A 追问·生成）、25.0s（B planning 路线展示·terminal）、24.2s（B 概念·生成）、23.2s（A 概念·生成）——第一与纯生成并列的是 planning 的**路线长文展示**，本质同样是生成。
  - **工具执行 ≤0.2s**（所有 `tool_start→tool_end` 间隔），不构成静默；turn-start 段占 10%（集中在诊断题/路线更新轮）。
  - 跨会话重复性中的一条产品行为：`long_example` 追问在两会话都被后台沉淀的「合并候选确认」中断抢先返回（0.2s），真实回答落在紧随的确认后段（A 20.2s / B 35.3s，含沉淀与工具事件）——补测里唯一的 0.2s 轮来源，不是脚本缺陷。
  - 不一致项（如实记录）：B 的 planning 与后段 coaching 明显更慢更贵（路线展示 26.2s vs A 12.2s；末轮上下文 62k vs 21k tokens），与 LTM 简报更满、工具链调用更多有关；不影响"生成期静默主导"的结论。
  - token 随轮次上涨：A 1.8k→21k；B 1.7k→62k（工具输出注入 + 会话摘要，工具输出截断/上下文压缩是第二优先）。
  - **统计边界**：独立样本只有 2 个 session（30 个 turn 是同一会话内的相关样本），只报中位数/极值/原始值，**不出 P95、不做阶段间比较、不合并 v1 的旧 coach 13 段**；v1 §4 的 coach 行依旧只作机制样本。
  - 该数据即第 2 阶段 **before**；after 用同一脚本、同一 `max_silence` 口径复测（脚本在私有目录）。

### 7.2 有证据的定向修复候选（按收益排序）

1. **SSE 1 秒轮询改事件通知**：服务端 `first_progress_s` 与客户端 `first_visible` 之差 ≤~1s 的直接来源；对所有命令生效，低成本。
2. **qa 流式**（主工作项）：`stream=True` + SSE 增量事件；预期把"答案开始出现"的时间从 ~5s 降到首 token 级（以 provider 首 token 为准，需实测）。
3. ~~**coach 工具轮进度**：首进度 P50 9.3s 是工具执行导致；可评估工具开始时主动推 progress（现有 `pipeline_step` 事件可复用），**不要**指望文本流式改善工具等待。~~
   **v1.1 修正｜coach 生成期信号**：补测证明工具执行 ≤0.2s，长静默是工具轮内/纯生成轮的 LLM 生成（19–25s）。方向改为**生成期流式/心跳**（与 qa 同源），工具进度上报降为不需要；turn-start ack 仅作低成本补充（start 段占 10%）。
4. 不做：检索参数、分块、top_k、模型切换——本批数据显示它们不是延迟热点。

### 7.3 第 2 阶段必须一起做的观测改造

- 修 `resume` 段 `web_run_end.command` 被记成 `note` 的口径问题（或单独记 `kind=resume`）。
- 新增 `llm_first_token` 类事件（耗时、site、run_id 不变）。
- 保持 `run_id` 聚合口径与 pairing 规则不变，保证本报告可同口径对比。

### 7.4 同口径复测方法

- 语料/问题集 checksum 见第 2 节；复测前先核对语料 sha256 未变。
- 测量脚本在私有目录 `scripts/deploy_baseline/`（不进公开仓库）；命令模板：
  `measure.py --scenarios qa --samples 100 --warmup 3`（附 `--audit` 归因）；
  coach 感知延迟用 `--scenarios coach_content --coach-content-sessions 2`（`max_silence` 口径见 §3）。
- 变量锁死：模型、提示词、温度、分块、召回参数在 before/after 两轮必须完全一致。
- 若在测量中触发了 coach 的写工具，测完需按第 6.4 节方式恢复语料并核对 checksum。

### 7.5 继承的已知限制（第 2 阶段开工前先看一眼)

- 单进程单 worker；SSE 单消费者 + 1 秒轮询；thread_id 秒级、同秒碰撞。
- 共享 basic auth（无用户体系）；SQLite 单文件（本批未出现写锁）。
- collect/read 未开放；note 依赖 read/collect report，当前不可测。
- 语料为合成 demo；不含个人真实笔记。

## 8. 成本口径（v1.1：按实际时段与缓存命中重算）

- **单价来源**（2026-12-02 核对）：
  - chat：DeepSeek 官方价目表 `https://api-docs.deepseek.com/zh-cn/quick_start/pricing`——
    `deepseek-flash` 每百万 tokens：输入（缓存命中）空闲 0.02 元 / 高峰 0.04 元；输入（未命中）空闲 1 元 / 高峰 2 元；输出空闲 4 元 / 高峰 8 元。高峰 = 周一至周五 9:00–12:00、14:00–18:00（北京时间），其余为空闲。
  - embedding：阿里云百炼 `text-embedding-v3`——官方价格页（国际区）$0.07/百万 tokens；内地页 2026-12-02 已不再单列 v3（推荐迁移 `text-embedding-v4`，$0.072/百万），内地实际单价以百炼控制台账单为准（本批 token 量极小，不影响结论）。
- **实际成本（按审计日志逐次调用、当次时段、`cached_tokens` 计算）**：
  - 基线阶段（截至补测前）：168 次 LLM 调用（165 次处于高峰），输入 590,112（缓存命中 134,400）/ 输出 149,002 → **chat ≈ 2.10 元**；embedding 26,925 tokens。
  - coach `max_silence` 补测（含 2 个作废会话）：113 次 LLM 调用（全部空闲时段），输入 626,142（缓存命中 346,752）/ 输出 130,712 → **chat ≈ 0.81 元**；embedding 44,658 tokens。
  - **全阶段累计：281 次调用，输入 1,216,254（命中 481,152）/ 输出 279,714 → chat ≈ 2.91 元；embedding 71,583 tokens ≈ 0.04–0.07 元；合计 ≈ 3 元。**
- **token 口径与预算**：全审计累计 **1,567,551 tokens**（基线 766,039 + 补测 801,512）。原定预算上限 100 万、停止线 80 万；补测前预估 6–10 万偏乐观，实际单完整会话 21.7 万 / 34.9 万（长输出 + 后台沉淀链 + 上下文膨胀），**经批准越过原上限**，上限内按 20–35 万/完整会话为第 2 阶段估算。
- 单次 qa 成本口径不变：≈ 3322 输入 + 782 输出 tokens（中位）；coach 工具轮 run 最高 5.07 万 tokens。

## 9. 附：数据与产物位置（私有）

- 原始数据与审计导出：`scripts/eval_runs/deploy_baseline_20261201_*`（raw.jsonl / summary.csv / audit-export.jsonl / report.md）。
- coach `max_silence` 补测：`scripts/eval_runs/coach_supplement_20261201-223218/`（raw.jsonl / waterfall.csv / report.md / analysis.md 决策备忘录）；作废轮 `coach_supplement_20261201-203101_aborted/`（保留备查，不并入统计）。
- 服务器备份：测量前 / 测量后 / 冻结前各一份（命名卷 tar，`/backup/`）；**回滚演练（2026-12-02）已实际执行**：备份当前卷 → 恢复到临时卷 → 临时实例 `/healthz` 200、语料 24 篇/47,246 字节/114 块、26 个会话可读 → 清理临时资源，现网未受影响。
- 实施细节（含服务器操作与踩坑）：`docs/internal/plan/DEPLOY_IMPL_LOG.md`。
