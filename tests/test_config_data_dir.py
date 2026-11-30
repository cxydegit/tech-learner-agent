"""DATA_DIR 数据根单测（零网络）：默认回落 BASE_DIR、env 覆盖、相对路径锚定、派生目录。

env 覆盖必须在子进程里验证：config 是导入期计算一次的类属性，reload 会污染
其他已持有 config 引用的模块。
"""

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

_PRINT_CODE = (
    "from src.config import config;"
    "print(config.DATA_DIR);"
    "print(config.KNOWLEDGE_DIR);"
    "print(config.MATERIALS_DIR);"
    "print(config.REPORTS_DIR);"
    "print(config.CHROMA_DIR);"
    "print(config.GRAPH_DB_DIR);"
    "print(config.LEARNER_DIR);"
    "print(config.ROADMAP_DIR);"
    "print(config.AUDIT_LOG_DIR)"
)


def _config_dirs_in_subprocess(data_dir: str | None) -> list[Path]:
    env = dict(os.environ)
    env.pop("DATA_DIR", None)
    env.pop("AUDIT_LOG_DIR", None)
    if data_dir is not None:
        env["DATA_DIR"] = data_dir
    out = subprocess.run(
        [sys.executable, "-c", _PRINT_CODE], cwd=REPO, env=env,
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return [Path(line.strip()) for line in out.stdout.strip().splitlines()]


def _expected_dirs(root: Path) -> list[Path]:
    return [root, root / "knowledge", root / "materials", root / "reports",
            root / ".chroma", root / ".graph", root / "learner", root / "roadmaps",
            root / "logs"]


def test_default_data_dir_is_base_dir():
    dirs = _config_dirs_in_subprocess(None)
    assert [p.resolve() for p in dirs] == [p.resolve() for p in _expected_dirs(REPO)]


def test_absolute_data_dir_override(tmp_path):
    target = tmp_path / "data"
    dirs = _config_dirs_in_subprocess(str(target))
    assert [p.resolve() for p in dirs] == [p.resolve() for p in _expected_dirs(target)]


def test_relative_data_dir_anchors_to_base_dir():
    dirs = _config_dirs_in_subprocess("relative-data-root")
    assert [p.resolve() for p in dirs] == [
        p.resolve() for p in _expected_dirs(REPO / "relative-data-root")]


def test_store_tools_follow_data_dir(tmp_path, monkeypatch):
    """save/read/list 工具读写 DATA_DIR，而不是仓库目录。"""
    from src.adapters import store as store_mod

    monkeypatch.setattr(store_mod.config, "DATA_DIR", tmp_path)
    out = store_mod.save_file_tool("materials/a.md", "hi")
    assert out["success"] is True
    assert (tmp_path / "materials" / "a.md").read_text(encoding="utf-8") == "hi"
    assert store_mod.read_file_tool("materials/a.md")["content"] == "hi"
    listing = store_mod.list_files_tool("materials")
    assert listing["total"] == 1
    assert listing["files"][0]["path"].replace("\\", "/") == "materials/a.md"


def test_docs_whitelist_under_data_dir(tmp_path, monkeypatch):
    """白名单目录随 DATA_DIR 派生；`..` / 绝对路径穿越仍被拒绝。"""
    from src.web import docs as docs_mod

    data = tmp_path / "data"
    allowed = tuple((key, data / key) for key in ("materials", "reports", "knowledge"))
    for _key, d in allowed:
        d.mkdir(parents=True)
    note = data / "knowledge" / "a.md"
    note.write_text("# n", encoding="utf-8")
    monkeypatch.setattr(docs_mod.config, "DATA_DIR", data)
    monkeypatch.setattr(docs_mod, "_ALLOWED_DIRS", allowed)

    assert docs_mod._resolve("knowledge/a.md") == note.resolve()
    assert docs_mod._resolve("knowledge/../../etc/passwd") is None
    assert docs_mod._resolve("/etc/passwd") is None
    assert docs_mod.read_doc("knowledge/a.md")["content"] == "# n"