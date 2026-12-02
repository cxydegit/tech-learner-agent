"""Step 3 观测补全（零网络）：web_run_start/end、run_id 贯穿与优先级、llm_call.model。

run_id 的传播机制：worker 把 run_id 写进图 config 的 metadata——节点跑在
ThreadPoolExecutor 线程里、不继承 contextvars，metadata 是唯一进得去的通道。
真实图的端到端传播由 test_audit_events.test_interrupt_event_from_real_worker 覆盖，
这里用假图钉死 worker 侧的字段与配对关系。

运行：PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe -m pytest tests/test_run_observability.py -v
"""

import json
import queue
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import langgraph.config as lg_config

import src.adapters.audit as audit_mod
import src.graph as graph_mod
import src.web.runner as runner_mod
from src.adapters.audit import audit, audit_context
from src.adapters.llm import _log_call
from src.config import config

TID = "learn-20260101-000002"


def _events(events, name):
    return [e for e in events if e["event"] == name]


# ============================================================
# 假图夹具：不碰 SQLite / 不联网，只验 worker 的事件账
# ============================================================

class _FakeStream:
    def __init__(self, *, interrupted=False, interrupts=None, output=None):
        self.interrupted = interrupted
        self.interrupts = interrupts or []
        self.output = output


class _FakeGraph:
    """假图：记录收到的 cfg；stream 可以是 _FakeStream，也可以是要抛出的异常。"""

    def __init__(self, stream, cfg_sink):
        self._stream, self._cfg_sink = stream, cfg_sink

    def stream_events(self, payload, cfg, version):
        self._cfg_sink.append(cfg)
        if isinstance(self._stream, Exception):
            raise self._stream
        return self._stream


@contextmanager
def _fake_web_progress(thread_id, progress):
    progress("🧪 假进度")
    yield


def _install_fake_worker(monkeypatch, tmp_path, stream):
    from langgraph.checkpoint.sqlite import SqliteSaver

    monkeypatch.setattr(config, "GRAPH_DB_DIR", tmp_path / ".graph")
    monkeypatch.setattr(config, "GRAPH_DB_PATH", tmp_path / ".graph" / "checkpoints.sqlite")

    @contextmanager
    def fake_from_conn_string(cls, conn_string):
        yield type("Saver", (), {"setup": lambda self: None})()

    cfg_sink: list[dict] = []
    monkeypatch.setattr(SqliteSaver, "from_conn_string", classmethod(fake_from_conn_string))
    monkeypatch.setattr(graph_mod, "build_graph", lambda saver: _FakeGraph(stream, cfg_sink))
    monkeypatch.setattr(graph_mod, "web_progress", _fake_web_progress)
    return cfg_sink


def _run_and_wait(payload, timeout=5.0):
    try:
        assert runner_mod.start_run(TID, payload) is None
        job = runner_mod.get_job(TID)
        deadline = time.monotonic() + timeout
        while job.active and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not job.active, "worker 超时未结束"
        queued = []
        while True:
            try:
                queued.append(job.queue.get_nowait())
            except queue.Empty:
                return queued
    finally:
        runner_mod._jobs.pop(TID, None)


# ============================================================
# web_run_start / web_run_end：一次 run 的端到端账
# ============================================================

def test_web_run_end_brackets_final_run(monkeypatch, tmp_path, audit_events):
    cfg_sink = _install_fake_worker(monkeypatch, tmp_path, _FakeStream(output={"answer": "ok"}))
    queued = _run_and_wait({"command": "qa", "args": ["Redis 缓存穿透"]})

    start = _events(audit_events, "web_run_start")[-1]
    end = _events(audit_events, "web_run_end")[-1]
    assert start["command"] == "qa" and start["thread_id"] == TID
    assert start["payload_chars"] > 0
    assert "缓存穿透" not in json.dumps(start, ensure_ascii=False)  # 只记长度，不记问题正文
    assert end["run_id"] == start["run_id"]
    assert start["run_id"].startswith(f"web-{TID}-")
    assert end["status"] == "final"
    assert end["elapsed_s"] >= 0
    assert end["first_progress_s"] is not None and end["first_progress_s"] >= 0
    assert end["events"] == 2  # 一条 progress + 一条 final；done 不计
    assert [e["type"] for e in queued] == ["progress", "final", "done"]
    # run_id 随 config.metadata 进图：节点线程里的 llm_call 靠它归属
    assert cfg_sink[-1]["metadata"]["run_id"] == start["run_id"]
    assert cfg_sink[-1]["configurable"]["thread_id"] == TID


def test_web_run_end_records_error_status(monkeypatch, tmp_path, audit_events):
    _install_fake_worker(monkeypatch, tmp_path, RuntimeError("图崩了"))
    queued = _run_and_wait({"command": "qa", "args": ["x"]})

    end = _events(audit_events, "web_run_end")[-1]
    assert end["status"] == "error"
    err = _events(audit_events, "error")[-1]
    assert err["stage"] == "web.graph_run" and err["run_id"] == end["run_id"]
    assert [e["type"] for e in queued] == ["progress", "error", "done"]


def test_web_run_end_records_interrupt_status(monkeypatch, tmp_path, audit_events):
    fake_interrupt = type("I", (), {"value": {"type": "merge_candidates"}})()
    stream = _FakeStream(interrupted=True, interrupts=[fake_interrupt])
    _install_fake_worker(monkeypatch, tmp_path, stream)
    queued = _run_and_wait({"command": "note"})

    end = _events(audit_events, "web_run_end")[-1]
    assert end["status"] == "interrupt" and end["command"] == "note"
    assert [e["type"] for e in queued] == ["progress", "interrupt", "done"]


# ============================================================
# run_id 解析：显式参数 > audit_context > 图 metadata > 环境变量
# ============================================================

def test_graph_context_reads_run_id_from_metadata(monkeypatch):
    # 直接对模块对象打补丁，不用字符串路径：test_i1 会把 "langgraph" 从 sys.modules
    # 弹掉，之后 pytest 的字符串解析会拿到没有 config 子模块属性的新包对象。
    monkeypatch.setattr(lg_config, "get_config",
                        lambda: {"configurable": {"thread_id": "t1"},
                                 "metadata": {"langgraph_step": 3, "run_id": "r-1"}})
    assert audit_mod._graph_context() == ("t1", 3, "r-1")


def test_run_id_priority_explicit_over_context_over_metadata_over_env(monkeypatch, audit_events):
    monkeypatch.setattr(audit_mod, "_graph_context", lambda: ("t1", 1, "meta-run"))
    monkeypatch.setenv("AUDIT_RUN_ID", "env-run")

    audit("probe_event")                                  # metadata 压过环境变量
    with audit_context("t1", run_id="ctx-run"):
        audit("probe_event")                              # audit_context 压过 metadata
    audit("probe_event", run_id="explicit-run")           # 显式参数最高

    assert [e["run_id"] for e in _events(audit_events, "probe_event")] == \
        ["meta-run", "ctx-run", "explicit-run"]


def test_run_id_falls_back_to_env_without_graph_or_context(monkeypatch, audit_events):
    monkeypatch.setattr(audit_mod, "_graph_context", lambda: (None, None, None))
    monkeypatch.setenv("AUDIT_RUN_ID", "env-run")
    audit("probe_event")
    assert audit_events[-1]["run_id"] == "env-run"


def test_llm_call_event_carries_model(monkeypatch, audit_events):
    monkeypatch.setattr(config, "LLM_MODEL", "probe-model")
    _log_call("probe.site", 1, 0.5, status="ok", finish_reason="stop")

    event = _events(audit_events, "llm_call")[-1]
    assert event["model"] == "probe-model"
