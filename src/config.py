"""配置管理：加载环境变量和应用配置"""

import os
from pathlib import Path

from dotenv import load_dotenv

# 加载 .env 文件
load_dotenv(Path(__file__).parent.parent / ".env")


class Config:
    """应用配置"""

    # API Keys
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "")
    TAVILY_API_KEY: str = os.getenv("TAVILY_API_KEY", "")
    FIRECRAWL_API_KEY: str = os.getenv("FIRECRAWL_API_KEY", "")
    GITHUB_TOKEN: str = os.getenv("GITHUB_TOKEN", "")  # 可选；设了才查 GitHub star 数（质量预筛），没设自动跳过

    # LLM 配置
    LLM_MODEL: str = os.getenv("MODEL_NAME", "")
    LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "4096"))
    # 报告类生成（collect 资料报告 / read 解读报告）的独立 token 预算：对话级的 4096 对整篇
    # 报告不够。实测 29 篇资料 + 26 篇解读报告：token 中位数 ~1.8K、p90 ~3.5K、最大 ~5.0K
    # （估算值），超过 4096 的 4 篇全在长尾，而长尾正是被硬截断的那批。
    # ⚠️ 本值必须与 LLM_REPORT_TIMEOUT 联立：最坏耗时 ≈ 本值 ÷ 实测吞吐（184 tok/s 下
    # 8000 token ≈ 43s，对 120s 超时留 2.8× 余量）；换更慢的模型要同时调这两个数，否则就是
    # 「上限抬了、超时没抬」——旧事故的形态。
    REPORT_MAX_TOKENS: int = int(os.getenv("REPORT_MAX_TOKENS", "8000"))
    # 工具调用通道单次请求超时（秒）。SDK 默认 600s（10 分钟），交互式 coach 循环会被挂死。
    # 45s 的依据是实测（deepseek-flash / 腾讯 MaaS）：满 4096 token 输出实测
    # 22.8s（≈180 tok/s），即最坏合法时长 ≈ 23s，45s 留约 2× 余量。
    # ⚠️ 本文件所有超时数字都绑定当时的模型速度，换模型/网关必须重测
    LLM_REQUEST_TIMEOUT: float = float(os.getenv("LLM_REQUEST_TIMEOUT", "45"))
    # 报告生成通道（generate_text）单次请求超时（秒）：输入是数万字符抓取正文、输出是整篇
    # 学习资料，一次性长任务，失败代价高（整轮 collect 白做）。
    LLM_REPORT_TIMEOUT: float = float(os.getenv("LLM_REPORT_TIMEOUT", "120"))
    # 长调用心跳间隔（秒）：报告生成是整条管道耗时占 99% 的一步，而它期间原本没有任何中间信号
    # （用户看到「🧠 LLM 生成...」之后长时间静止）。挂心跳后每隔这么久发一条「仍在进行…（已 Ns）」。
    # 0 表示关闭。
    LLM_HEARTBEAT_SECONDS: float = float(os.getenv("LLM_HEARTBEAT_SECONDS", "30"))
    # 重试预算（工具调用通道）：瞬时错误（连接/超时/429/5xx）最多尝试 LLM_MAX_ATTEMPTS 次，
    # 且全部尝试合计不超过 LLM_RETRY_BUDGET_SECONDS（从首次请求起算，超预算立即降级）。
    # 退避 = LLM_RETRY_BASE_DELAY × 2^第几次 + 抖动。确定性错误（key/模型名/请求体不合法）
    # 不重试——重试一万次也不会有不同结果。整个调用最长 ≈ 预算 + 一次请求超时（降级那次）。
    LLM_MAX_ATTEMPTS: int = int(os.getenv("LLM_MAX_ATTEMPTS", "3"))
    LLM_RETRY_BUDGET_SECONDS: float = float(os.getenv("LLM_RETRY_BUDGET_SECONDS", "90"))
    LLM_RETRY_BASE_DELAY: float = float(os.getenv("LLM_RETRY_BASE_DELAY", "1.0"))

    # Agent 是否使用原生 function calling（true）或文本正则解析（false）。
    # 默认 false：阿里云百炼 qwen3.7-plus 等模型不返回原生 tool_calls（返回文本形式），
    # 用文本解析更稳定；遇到支持原生 function calling 的模型可设 AGENT_USE_FUNCTION_CALLING=true。
    AGENT_USE_FUNCTION_CALLING: bool = os.getenv("AGENT_USE_FUNCTION_CALLING", "false").lower() == "true"

    # 路径配置
    BASE_DIR: Path = Path(__file__).parent.parent
    # 运行时数据根：容器部署时设 DATA_DIR=/data（挂持久卷），默认回落 BASE_DIR，
    # 本地与现有测试行为不变。相对路径锚到 BASE_DIR，换工作目录跑 CLI 也不漂移。
    DATA_DIR: Path = Path(os.getenv("DATA_DIR") or str(BASE_DIR))
    if not DATA_DIR.is_absolute():
        DATA_DIR = BASE_DIR / DATA_DIR

    MATERIALS_DIR: Path = DATA_DIR / "materials"
    REPORTS_DIR: Path = DATA_DIR / "reports"
    KNOWLEDGE_DIR: Path = DATA_DIR / "knowledge"

    # RAG / Embedding 配置
    # Embedding 后端：OpenAI 兼容 embeddings（默认百炼 text-embedding-v3；端点可异源，见下）
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "text-embedding-v3")
    # 独立 Embedding 端点（chat / embedding 异源支持）：
    # 不设 → 回落 OPENAI_*（与旧行为一致，存量 .env 零改动）；
    # 设了 → embedding 走独立 key/端点，解锁「chat=DeepSeek、embedding=OpenAI/百炼」等组合。
    EMBEDDING_API_KEY: str = os.getenv("EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL") or os.getenv("OPENAI_BASE_URL", "")
    # embeddings 单请求批量上限（默认 10 是百炼限额；OpenAI 官方上限更高（2048），换服务按需调整）
    EMBEDDING_BATCH_SIZE: int = int(os.getenv("EMBEDDING_BATCH_SIZE", "10"))
    # Chroma 本地持久化目录（运行时生成，已加入 .gitignore）
    CHROMA_DIR: Path = DATA_DIR / ".chroma"
    RAG_TOP_K: int = int(os.getenv("RAG_TOP_K", "5"))
    # 去重候选送 LLM 判定的相似度下限：语义召回 top2 里低于此的不送判定（省 LLM 调用）。
    # 实测同义改写对源笔记相似度 ≥0.50，0.4 以下几乎不可能是同一篇。
    RAG_DEDUP_JUDGE_SIM_MIN: float = float(os.getenv("RAG_DEDUP_JUDGE_SIM_MIN", "0.4"))
    # read 历史召回阈值：命中已有解读则提示复用（URL 路径片段作查询词，语义噪声大，阈值取高）
    RAG_READ_THRESHOLD: float = float(os.getenv("RAG_READ_THRESHOLD", "0.62"))
    # 文档分块参数（字符数）
    RAG_CHUNK_SIZE: int = int(os.getenv("RAG_CHUNK_SIZE", "800"))
    RAG_CHUNK_OVERLAP: int = int(os.getenv("RAG_CHUNK_OVERLAP", "100"))
    # 分块硬上限（字符）：超出它的表格 / 代码块不再整块原子保留，按逻辑结构二次切分
    # （表格按行重复表头 / 代码按空行分组），防超大块超出 embedding 输入上限。仅拦截病态块。
    RAG_CHUNK_HARD_CAP: int = int(os.getenv("RAG_CHUNK_HARD_CAP", "8192"))
    # 索引对账（孤儿分块清理）：磁盘文件删除 / 改名后自动清理 Chroma 残留分块。
    # index_paths 末尾与 /ask 惰性入口都受此开关控制。
    RAG_RECONCILE: bool = os.getenv("RAG_RECONCILE", "true").lower() == "true"
    # /ask 惰性对账节流间隔（秒）：只在此间隔内的首次 /ask 做一次元数据对账（毫秒级），
    # 避免每次提问都扫全库；index_paths 末尾的对账不走节流（写入路径自愈）。
    RAG_RECONCILE_INTERVAL: int = int(os.getenv("RAG_RECONCILE_INTERVAL", "300"))
    # /ask 路径单次对账补缺失的文件数上限：提问时补缺失会触发 embedding 调用，
    # 限量避免拖延迟；写路径（index_paths / 写笔记）不限，缺口随下次写入全量补齐。
    RAG_RECONCILE_BACKFILL_MAX: int = int(os.getenv("RAG_RECONCILE_BACKFILL_MAX", "3"))
    # 孤儿删除安全闸：当磁盘可见 Markdown 文件数低于索引中已跟踪文件数的该比例时，
    # 判定为「磁盘扫描异常 / 目录被切换」而非「文件真被删除」——跳过删孤儿只补缺失，
    # 防止整库分块被误当孤儿清空（knowledge 全库消失事故的根因防线）。0 表示关闭闸门。
    RAG_RECONCILE_MIN_DISK_RATIO: float = float(os.getenv("RAG_RECONCILE_MIN_DISK_RATIO", "0.5"))

    # LangGraph checkpointer 持久化（SqliteSaver，跨会话/跨进程恢复）
    GRAPH_DB_DIR: Path = DATA_DIR / ".graph"
    GRAPH_DB_PATH: Path = GRAPH_DB_DIR / "checkpoints.sqlite"

    # 审计日志（结构化事件）：一行一个 JSON，见 adapters/audit.py。
    # 落本机、已 gitignore，用来把"定位一次事故"从翻 checkpoint 反推降成按会话查日志。
    # 单文件按**大小**轮转，文件名不带日期——带日期会和按大小轮转打架（轮转出来的
    # `audit-09-24.jsonl.1` 里可能装着 09-25 的行），而且日期只在进程启动时算一次，
    # Web 服务跨零点会继续写昨天那个文件。时间过滤按每行的 `ts` 字段做，能力一样。
    # 默认 DATA_DIR/logs；显式设 AUDIT_LOG_DIR 时：绝对路径照用，相对路径锚到 DATA_DIR
    # （否则换目录跑 CLI 会把日志写到 CWD 下）。
    AUDIT_LOG_DIR: Path = Path(os.getenv("AUDIT_LOG_DIR", str(DATA_DIR / "logs")))
    if not AUDIT_LOG_DIR.is_absolute():
        AUDIT_LOG_DIR = DATA_DIR / AUDIT_LOG_DIR
    # 文件名（不含目录）：产品默认 audit.jsonl；评测脚本用 <run_id>.jsonl 一次一份。
    AUDIT_LOG_NAME: str = os.getenv("AUDIT_LOG_NAME", "audit.jsonl")
    AUDIT_LOG_MAX_BYTES: int = int(os.getenv("AUDIT_LOG_MAX_BYTES", str(5 * 1024 * 1024)))
    AUDIT_LOG_BACKUPS: int = int(os.getenv("AUDIT_LOG_BACKUPS", "5"))

    # 定制化学习路线（模块 2）：coach agent 循环配置
    # 工具调用护栏：每用户回合最大连续工具调用数（超限强制 interrupt 找用户确认方向，防死循环）
    ROUTE_MAX_TOOL_CALLS_PER_TURN: int = int(os.getenv("ROUTE_MAX_TOOL_CALLS_PER_TURN", "8"))
    # 贵工具（collect / read）单轮上限：这两个工具单次要烧搜索/抓取额度 + 分钟级耗时。
    # 取 2 是依据真实事故形态——模型一轮里要了两个不同主题的 collect（是合法需求，不该禁），
    # 但再往上就只是把最坏回合时长线性拉长（每次约 +3.75 分钟）。超限不硬拒，改为停下来问用户。
    ROUTE_MAX_HEAVY_TOOLS_PER_TURN: int = int(os.getenv("ROUTE_MAX_HEAVY_TOOLS_PER_TURN", "2"))

    # 图级执行硬上限（LangGraph recursion_limit，防 agent 失控打转）
    ROUTE_RECURSION_LIMIT: int = int(os.getenv("ROUTE_RECURSION_LIMIT", "50"))

    # 上下文管理：coach 模型上下文每次只带最近 N 轮。
    # 「轮」= 一条 user 消息 + 其后到下一个 user 之前的全部消息（工具调用往返算在同一轮内）。
    # 切点只落在 user 消息上——否则会把 tool 回执与它的 assistant(tool_calls) 切散，
    # 产生模型直接拒收的非法消息序列。因此实际保留条数随工具调用密度浮动：
    # 实测每轮均值 3.3 条，保留 5 轮 ≈ 16~21 条。
    # 取值同时决定压缩频率：窗口留得越大，攒到 COACH_COMPRESS_AT 越快、压缩越频。
    # 实测（200 轮模拟）保留 5 轮 ≈ 57 次压缩，保留 10 轮 ≈ 174 次。
    COACH_HISTORY_KEEP: int = int(os.getenv("COACH_HISTORY_KEEP", "5"))
    # 消息总数超过此值触发压缩；每次裁剪至少丢掉 (此值 − 保留窗口) 条
    COACH_COMPRESS_AT: int = int(os.getenv("COACH_COMPRESS_AT", "40"))
    # 记忆系统：三舱记忆整理——LLM 只看新消息产增量，确定性代码管积累（防重写衰减）。
    # 事实/未决舱永不被 LLM 重写，只有机械上限；脉络舱允许衰减（外部真相兜底）+字符上限。
    COACH_FACTS_MAX: int = int(os.getenv("COACH_FACTS_MAX", "20"))  # 事实舱上限（超限丢最旧）
    COACH_OPEN_MAX: int = int(os.getenv("COACH_OPEN_MAX", "8"))  # 未决舱上限（超限丢最旧）
    COACH_SUMMARY_MAX_CHARS: int = int(os.getenv("COACH_SUMMARY_MAX_CHARS", "600"))  # 脉络舱机械上限

    # 工具调用通道失败时的回退开关：true → 去掉 tools 定义用纯文本再问一次（降级可用性）
    ROUTE_FALLBACK_TO_TEXT: bool = os.getenv("ROUTE_FALLBACK_TO_TEXT", "true").lower() == "true"
    # 记忆系统：coach 对话确定性写触发——自上次沉淀以来累计用户回合数 / 字符数
    # 任一达到即把这段对话自动喂给 note 管道沉淀。
    ROUTE_MEMORY_SWEEP_TURNS: int = int(os.getenv("ROUTE_MEMORY_SWEEP_TURNS", "6"))
    ROUTE_MEMORY_SWEEP_CHARS: int = int(os.getenv("ROUTE_MEMORY_SWEEP_CHARS", "2500"))
    # 并行沉淀：true → 后台 daemon 线程跑纯管道（只读+LLM），结果经进程内内存侧信道，
    # 下一用户回合排水落库，沉淀耗时不再阻塞对话；false → 退回同步路径（逃生舱）。
    ROUTE_MEMORY_SWEEP_ASYNC: bool = os.getenv("ROUTE_MEMORY_SWEEP_ASYNC", "true").lower() == "true"
    # 后台沉淀线程超时（秒）：note 提取可能耗时几十秒，阈值取远高于正常耗时；
    # 超过仍未出结果（线程死/进程重启）→ 把 inflight 快照并回 buffer，交给未来正常 fire 重扫
    ROUTE_MEMORY_SWEEP_TIMEOUT: float = float(os.getenv("ROUTE_MEMORY_SWEEP_TIMEOUT", "300"))
    # 记忆系统：coach 提问确定性读路由——提问先查库，命中相似度达标才注入上下文。
    # 检索复用 qa 的混合检索（QA_RECALL_CHUNKS 召回 / QA_SNIPPET_CHARS 截断），此处只控制闸门。
    # 注入阈值（可标定余弦，见 route.py::_hit_relevance）：hybrid 的归一化 similarity（top 恒 1.0）
    # 不能当绝对门槛，run_kb_retrieve 用 dense 原始余弦过闸。标定依据（一次性的离线标定实验）：
    # 正样本（coach 应注入）余弦 0.58~0.87，负样本（笔记里没有）top-1 余弦 0.45~0.62；0.65 时注入召回 90%、
    # 误注入 0/6（0.5 时误注入 3/6——22 篇语料里 0.5 过松）。
    ROUTE_KB_INJECT_SIM: float = float(os.getenv("ROUTE_KB_INJECT_SIM", "0.65"))
    ROUTE_KB_SNIPPETS: int = int(os.getenv("ROUTE_KB_SNIPPETS", "3"))  # 注入笔记篇数上限（每篇一条最佳片段）
    # 里程碑验收闸门：勾选里程碑时核对「完成证据是否真实出现在对话里」（双层：引用 substring
    # 确定性校验 + LLM 验收语义覆盖）。提示词自觉被证伪（Agent 未完成待办即宣布完成），必须代码强制。
    ROUTE_MILESTONE_VERIFY: bool = os.getenv("ROUTE_MILESTONE_VERIFY", "true").lower() == "true"
    # 验收时送审的对话记录尾部字符上限（conversation 无界，截最近部分控成本）
    ROUTE_VERIFY_TRANSCRIPT_CHARS: int = int(os.getenv("ROUTE_VERIFY_TRANSCRIPT_CHARS", "6000"))

    # 用户画像 + 学习路线持久化目录（Markdown 是源，JSON 只存机器态）
    LEARNER_DIR: Path = DATA_DIR / "learner"
    ROADMAP_DIR: Path = DATA_DIR / "roadmaps"

    # 跨会话长期记忆（事件日志 + 物化视图）。LTM_ENABLED=false 时读写全部跳过，
    # 行为回退到只有三舱/画像的现状。上限只限制**热视图**，超出的进归档冷存储。
    LTM_ENABLED: bool = os.getenv("LTM_ENABLED", "true").lower() == "true"
    LTM_MAX_PREFERENCES: int = int(os.getenv("LTM_MAX_PREFERENCES", "30"))
    LTM_MAX_FACTS: int = int(os.getenv("LTM_MAX_FACTS", "50"))
    LTM_MAX_MASTERED_PER_TECH: int = int(os.getenv("LTM_MAX_MASTERED_PER_TECH", "40"))
    LTM_MAX_OPEN_ITEMS: int = int(os.getenv("LTM_MAX_OPEN_ITEMS", "50"))
    LTM_MAX_GOALS: int = int(os.getenv("LTM_MAX_GOALS", "20"))
    # 未决项默认过期天数（0=不过期；过期只在读取层过滤，不写回视图）
    LTM_OPEN_ITEM_TTL_DAYS: int = int(os.getenv("LTM_OPEN_ITEM_TTL_DAYS", "60"))
    # 调试开关：true 时把每次注入提示词的长期记忆原文追加到 logs/ltm_inject.jsonl
    # （本地、已 gitignore）。默认关闭；这不是审计日志（审计仍只记 id/长度），
    # 打开后文件里会有用户记忆原文。
    LTM_DEBUG_DUMP: bool = os.getenv("LTM_DEBUG_DUMP", "false").lower() == "true"

    # 长期记忆简报（唯一读取路径）预算：按条目淘汰，不切文本。
    LTM_BRIEF_CURRENT_POINTS: int = int(os.getenv("LTM_BRIEF_CURRENT_POINTS", "8"))
    LTM_BRIEF_SURVEY_OTHER_POINTS: int = int(os.getenv("LTM_BRIEF_SURVEY_OTHER_POINTS", "3"))
    LTM_BRIEF_MAX_GLOBAL_ITEMS: int = int(os.getenv("LTM_BRIEF_MAX_GLOBAL_ITEMS", "8"))
    # survey 只在进入技术时跑，且是唯一默认放其他技术具体点的阶段；
    # 实测当前 6 技术全量 top3 约 1.6–1.8k 字，留余量到 2400。
    LTM_BRIEF_SURVEY_MAX_CHARS: int = int(os.getenv("LTM_BRIEF_SURVEY_MAX_CHARS", "2400"))
    LTM_BRIEF_PLANNING_MAX_CHARS: int = int(os.getenv("LTM_BRIEF_PLANNING_MAX_CHARS", "600"))
    LTM_BRIEF_COACHING_MAX_CHARS: int = int(os.getenv("LTM_BRIEF_COACHING_MAX_CHARS", "300"))

    # 按需记忆访问。默认开启：这是冷路径，
    # 只在用户问到历史/撤销/跨技术经历时才由模型触发，不占常驻提示词预算；功能本身
    # 不需要用户配置才能用。保留环境变量只为整体回滚（置 false 即隐藏工具与提示词规则）。
    LTM_RECALL_ENABLED: bool = os.getenv("LTM_RECALL_ENABLED", "true").lower() == "true"
    LTM_RECALL_TOP_K: int = int(os.getenv("LTM_RECALL_TOP_K", "5"))
    LTM_RECALL_MAX_CHARS: int = int(os.getenv("LTM_RECALL_MAX_CHARS", "800"))
    LTM_RECALL_TIMELINE_LIMIT: int = int(os.getenv("LTM_RECALL_TIMELINE_LIMIT", "20"))
    LTM_RECALL_TIMELINE_MAX_CHARS: int = int(os.getenv("LTM_RECALL_TIMELINE_MAX_CHARS", "1200"))

    # Note 模块（差量提取）：召回已有笔记作上下文的预算参数
    # 召回上限是**笔记篇数**，不是检索分块条数：一篇笔记常切成多块，按块计数会让"top-3"
    # 实际只覆盖 1–2 篇（实测 51 个名额里 18–20 个被同一篇的多个分块重复占用）。
    # 实测单批最多 9 篇相关笔记（修好 embedding 索引后的读数；此前那个"最多 4 篇"是在
    # 索引半个库取不回来的状态下测的，偏小），取 10 覆盖全部实测批次。
    # 上下文成本：10 篇 × NOTE_CONTEXT_LIMIT 字 = 5000 字，相对 NOTE_CONTENT_CHARS 仍小。
    NOTE_RECALL_TOP_K: int = int(os.getenv("NOTE_RECALL_TOP_K", "10"))
    # 召回笔记的相似度下限（余弦）：低于它宁可"不给对比对象"。给错的代价是模型倾向判
    # "已被覆盖"→ 输出空数组，静默丢内容且不经过任何确认；少给的代价只是多提取一次，
    # 下游还有逐条匹配与用户确认兜底。实测两段分布是分开的：库里确实没有相关笔记时
    # 余弦 0.04–0.09，而实际召回到的笔记 0.48–0.885——0.4 落在这段空隙里。
    NOTE_RECALL_SIM_MIN: float = float(os.getenv("NOTE_RECALL_SIM_MIN", "0.4"))
    NOTE_CONTEXT_LIMIT: int = int(os.getenv("NOTE_CONTEXT_LIMIT", "500"))  # 每条已有笔记在提取提示词里的截断字数
    # 召回查询窗口（字符）：**单段**查询文本的截断长度。一段 = 一个对话回合，每段各查一次；
    # 整批只取开头（旧行为）会让后出现的主题在查询里没有任何表示——实测真实批次中位 3522 字，
    # 中位有 2 个用户回合完全落在 1500 字窗口外，对应笔记必然召不回。
    NOTE_QUERY_CHARS: int = int(os.getenv("NOTE_QUERY_CHARS", "1500"))
    # 单批最多发几次召回查询（每次一段文本、一次 embedding 调用）。超过时摊平取样，
    # 不截掉一头——被整段丢掉的那部分在查询里就彻底没有表示，正是分段要修的问题。
    # 8 × 单段 1500 字 = 12000 字，与差量提取正文的上限同量级：查询能覆盖的范围
    # 不必超过提取看得见的范围，所以次数上限这一个旋钮就够了。
    NOTE_RECALL_MAX_QUERIES: int = int(os.getenv("NOTE_RECALL_MAX_QUERIES", "8"))
    # 段长下限（字符）：更短的段是寒暄（"继续""懂了"），单独查一次只会带回噪声。
    NOTE_RECALL_MIN_SEGMENT_CHARS: int = int(os.getenv("NOTE_RECALL_MIN_SEGMENT_CHARS", "30"))
    # 用户消息并入查询的字数上限：短回是主题信号（"Context 和 useMemo 有什么区别"），
    # 超过它的是素材——用户贴回来的运行结果 / 报错 / 配置。实测最长的一条用户消息 15421 字
    # （一份 --dump-config 输出），它不是待提取的知识，却会让查询预算全花在它身上。
    NOTE_RECALL_USER_MSG_CHARS: int = int(os.getenv("NOTE_RECALL_USER_MSG_CHARS", "200"))
    # 差量提取正文的字符上限（超出即截断）。实测 17 个真实批次只有 1 个触发过，属观测项。
    NOTE_CONTENT_CHARS: int = int(os.getenv("NOTE_CONTENT_CHARS", "12000"))

    # QA 模块（联想检索）：检索与提示词预算参数
    # 召回深度**按分块**（vector 的限制），取件口径**按笔记**：一篇笔记常切成多块，
    # 「取 N 条分块」实测 8 条只覆盖 3~8 篇（同一篇的多个分块重复占名额），所以 /ask 与
    # coach 注入都改成「取满候选池 → 按笔记去重 → 截断到 N 篇」（截断见 QA_MAX_GROUPS /
    # ROUTE_KB_SNIPPETS）。默认 24 = 旧口径 max(top_k*3, 8) 的候选池深度：旧代码本来就把
    # 这 24 条算了出来却只用前 8 条，这里只是不再丢弃剩下的——同一池子、同一次融合，
    # 任何一条命中的排名都不变，改动只影响「取件」。
    QA_RECALL_CHUNKS: int = int(os.getenv("QA_RECALL_CHUNKS", "24"))  # 检索召回分块数（按笔记去重前）
    # 交付篇数上限。默认 6（2026-10-10 A/B 实测）：材料体积与上下文召回对篇数**不敏感**——
    # 2×2 因子分解（173 条参考要点）显示，篇数 5→6 只多召回 2 条要点（+292 字，146 字/条），
    # 而去掉每篇块数上限多召回 11 条（39 字/条）；两者交互项为 0。留 6 篇是因为它修的是
    # 「整篇笔记被挡在门外」那一类（实测 b06 从「笔记里没有记录」变成 2/2），无其他参数可替代。
    # 失效条件：语料规模或单篇分块数显著变化时重新标定（反事实：8 篇起召回不再增长）。
    QA_MAX_GROUPS: int = int(os.getenv("QA_MAX_GROUPS", "6"))  # /ask 最多按来源笔记分段数（＝笔记篇数）
    # 每篇片段数上限：0 = 不限（把该篇在召回池里的块全交付）。默认不限的依据（2026-10-10 实测）：
    # 材料体积已被「篇数上限 × 召回池深度」夹住，再按篇限块数是重复设限；而块长由 Markdown
    # 结构决定（全库块长中位 145 字，800 只是上限），"3 块"实际只给约 435 字——实测把
    # 「核心流程」「选型建议」这类整节内容切在门外。代价曲线（53 题问答集）：材料字数均值
    # 1943 → 2377（+22%），交付头篇的块数中位 5 / P90 8 / 最大 10，不会一篇吃掉材料。
    # 失效条件：QA_RECALL_CHUNKS 大幅调高、或单篇笔记分块数激增时需重新标定。
    QA_SNIPPETS_PER_NOTE: int = int(os.getenv("QA_SNIPPETS_PER_NOTE", "0"))  # 每组最多片段数（0=不限）
    QA_SNIPPET_CHARS: int = int(os.getenv("QA_SNIPPET_CHARS", "500"))  # 每条片段截断字数
    QA_HISTORY_ROUNDS: int = int(os.getenv("QA_HISTORY_ROUNDS", "3"))  # 多轮上下文取最近 N 轮

    # 混合检索（BM25 + RRF）：/ask 召回改走 hybrid_search_knowledge，可关回纯 dense
    QA_USE_HYBRID: bool = os.getenv("QA_USE_HYBRID", "true").lower() == "true"
    QA_RRF_K: int = int(os.getenv("QA_RRF_K", "60"))  # RRF 融合常数（名次倒数分母）
    # BM25 / 词法重排的中文分词口径：bigram（相邻两字、英文整词）为生产默认；
    # char = 旧单字口径，保留用于回滚与对照。依据（2026-10 实测，72 条场景集，
    # 同索引同版本）：/ask 交付召回 90.5%→96.8%，cross_note 81.0%→100%，
    # 4 条改善 / 0 条回退。失效条件：语料转为英文/代码为主时需重新标定。
    QA_BM25_TOKENIZER: str = os.getenv("QA_BM25_TOKENIZER", "bigram")
    # 词法一致性软重排：RRF 融合后按「查询词在块中的覆盖率（mini-idf 加权）」加分。
    # 仅当 BM25 正命中 ≤ QA_RERANK_MIN_HITS 篇笔记（罕见词型查询，dense 对专有名词
    # 零词法重合噪声的失败场景）时启用；概念查询 BM25 命中散落，不重排避免误伤语义排序
    # （实测分界：命中≤3 篇只改进/持平，≥4 篇会回退）。只加分不减分；w=0 等价纯 RRF。
    QA_RERANK_LEXICAL: bool = os.getenv("QA_RERANK_LEXICAL", "true").lower() == "true"
    QA_RERANK_LEXICAL_W: float = float(os.getenv("QA_RERANK_LEXICAL_W", "0.5"))
    QA_RERANK_MIN_HITS: int = int(os.getenv("QA_RERANK_MIN_HITS", "3"))

    # GitHub 星数查询（质量预筛的加分信号）：并发查询 + 条数上限。
    # 上限是硬要求——预筛的输入是全部去重后的搜索结果（最多 3~4 条 query × 10 条），
    # 逐条串行查最坏几百秒，而星数只是个加分项，不值得拖慢 collect。
    GITHUB_STAR_MAX_LOOKUPS: int = int(os.getenv("GITHUB_STAR_MAX_LOOKUPS", "10"))
    GITHUB_STAR_WORKERS: int = int(os.getenv("GITHUB_STAR_WORKERS", "5"))

    # 质量筛选（screen_results 预筛阈值与名单，全进 config 不进代码）
    QUALITY_DOMAIN_BONUS_OFFICIAL: int = int(os.getenv("QUALITY_DOMAIN_BONUS_OFFICIAL", "20"))
    QUALITY_DOMAIN_BONUS_PLATFORM: int = int(os.getenv("QUALITY_DOMAIN_BONUS_PLATFORM", "10"))
    QUALITY_URL_BONUS_OFFICIAL_DOCS: int = int(os.getenv("QUALITY_URL_BONUS_OFFICIAL_DOCS", "10"))
    QUALITY_URL_PENALTY_BLOG: int = int(os.getenv("QUALITY_URL_PENALTY_BLOG", "-5"))
    QUALITY_URL_PENALTY_SOURCE: int = int(os.getenv("QUALITY_URL_PENALTY_SOURCE", "-5"))
    QUALITY_MIN_SCORE: int = int(os.getenv("QUALITY_MIN_SCORE", "0"))
    # GitHub 星数四档加分：[(最小星数, 加分)] 降序判定（≥10000 +30 / ≥1000 +20 / ≥100 +10 / ≥0 +5）
    QUALITY_STAR_TIERS: tuple = ((10000, 30), (1000, 20), (100, 10), (0, 5))
    # 域名白名单：官方/权威 +20；高质平台/社区 +10；github.com 不走域名加分、走星数加分
    QUALITY_OFFICIAL_DOMAINS: tuple = (
        "python.org", "nodejs.org", "react.dev", "spring.io", "fastapi.tiangolo.com",
        "kubernetes.io", "docker.com", "developer.mozilla.org", "golang.org",
        "rust-lang.org", "microsoft.com", "oracle.com", "docs.djangoproject.com",
    )
    QUALITY_PLATFORM_DOMAINS: tuple = (
        "github.com", "stackoverflow.com", "stackexchange.com", "juejin.cn", "zhihu.com",
    )
    QUALITY_CONTENT_FARMS: tuple = ()  # 内容农场名单，默认空（不误伤），按实际搜索结果补充

    # 搜索配置
    MAX_SEARCH_RESULTS: int = int(os.getenv("MAX_SEARCH_RESULTS", "10"))
    MAX_FETCH_PAGES: int = int(os.getenv("MAX_FETCH_PAGES", "5"))

    # 抓取内容长度限制（字符数）
    MAX_FETCH_CHARS: int = int(os.getenv("MAX_FETCH_CHARS", "16000"))
    # 抓取并发与超时（实测：5 次顺序抓取是 collect 耗时主因，改并发 + 超时）
    FETCH_MAX_WORKERS: int = int(os.getenv("FETCH_MAX_WORKERS", "5"))  # 并发抓取线程数上限
    FETCH_TIMEOUT_SECONDS: float = float(os.getenv("FETCH_TIMEOUT_SECONDS", "45"))  # 单次抓取超时上限（秒）

    # Web 服务：默认只绑 127.0.0.1（个人工具不进局域网、不暴露公网）
    WEB_HOST: str = os.getenv("WEB_HOST", "127.0.0.1")
    WEB_PORT: int = int(os.getenv("WEB_PORT", "8000"))

    @classmethod
    def validate(cls) -> list[str]:
        """验证必要配置，返回缺失项列表"""
        missing = []
        if not cls.OPENAI_API_KEY:
            missing.append("OPENAI_API_KEY")
        if not cls.TAVILY_API_KEY:
            missing.append("TAVILY_API_KEY")
        if not cls.FIRECRAWL_API_KEY:
            missing.append("FIRECRAWL_API_KEY")
        return missing

    def ltm_brief_limits(self, mode: str) -> dict:
        """briefing 的 mode 预算；与 CLI/graph 共用，避免两处漂移。"""
        max_chars = {
            "survey": self.LTM_BRIEF_SURVEY_MAX_CHARS,
            "planning": self.LTM_BRIEF_PLANNING_MAX_CHARS,
            "coaching": self.LTM_BRIEF_COACHING_MAX_CHARS,
        }.get(mode, self.LTM_BRIEF_PLANNING_MAX_CHARS)
        return {
            "current_points": self.LTM_BRIEF_CURRENT_POINTS,
            "other_points": self.LTM_BRIEF_SURVEY_OTHER_POINTS,
            "max_global_items": self.LTM_BRIEF_MAX_GLOBAL_ITEMS,
            "max_chars": max_chars,
        }

    def ltm_recall_limits(self) -> dict:
        """按需记忆访问的默认预算；CLI 与工具共用。"""
        return {
            "top_k": self.LTM_RECALL_TOP_K,
            "max_chars": self.LTM_RECALL_MAX_CHARS,
            "timeline_limit": self.LTM_RECALL_TIMELINE_LIMIT,
            "timeline_max_chars": self.LTM_RECALL_TIMELINE_MAX_CHARS,
        }

    @classmethod
    def ensure_dirs(cls) -> None:
        """确保输出目录存在"""
        for d in [cls.MATERIALS_DIR, cls.REPORTS_DIR, cls.KNOWLEDGE_DIR,
                  cls.LEARNER_DIR, cls.ROADMAP_DIR, cls.AUDIT_LOG_DIR]:
            d.mkdir(parents=True, exist_ok=True)


config = Config()