"""workspace 结构自检：目录、索引与核心文件存在。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_DIRS = [
    "skills", "experts", "plugins", "mcps", "docs", "artifacts",
    "repos", "agents", "tests", "tools", "buddy-apps",
]

REQUIRED_DOCS = [
    "docs/README.md",
    "docs/product-spec/index.md",
    "docs/product-spec/workbuddy-concepts.md",
    "docs/development/index.md",
    "docs/development/package-formats.md",
    "docs/development/publishing-workflow.md",
    "docs/testing/index.md",
    "docs/testing/quality-gates.md",
    "docs/environment/index.md",
    "docs/architecture/index.md",
    "docs/features/index.md",
    "docs/ui-design/index.md",
]

REQUIRED_ROOT = ["README.md", "AGENTS.md", "CLAUDE.md", "install.sh", "pytest.ini", ".gitignore"]


def test_required_directories_exist():
    missing = [d for d in REQUIRED_DIRS if not (ROOT / d).is_dir()]
    assert not missing, f"缺少目录: {missing}"


def test_required_root_files_exist():
    missing = [f for f in REQUIRED_ROOT if not (ROOT / f).exists()]
    assert not missing, f"缺少文件: {missing}"


def test_required_docs_exist():
    missing = [d for d in REQUIRED_DOCS if not (ROOT / d).is_file()]
    assert not missing, f"缺少文档: {missing}"


def test_claude_md_points_to_agents_md():
    claude = ROOT / "CLAUDE.md"
    assert claude.is_symlink() or claude.read_text(encoding="utf-8") == (ROOT / "AGENTS.md").read_text(encoding="utf-8")


def test_docs_indexes_do_not_link_to_missing_files():
    import re
    problems = []
    for index in (ROOT / "docs").rglob("index.md"):
        text = index.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#]+\.md)\)", text):
            # 只在同目录下解析（文档索引约定用同目录相对路径）
            path = (index.parent / target).resolve()
            if not path.is_file():
                problems.append(f"{index.relative_to(ROOT)} -> {target}")
    assert not problems, f"索引指向不存在的文档: {problems}"


def test_no_hardcoded_secrets_in_tracked_sources():
    import re
    patterns = [
        re.compile(r"ghp_[A-Za-z0-9]{20,}"),
        re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
        re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
    ]
    hits = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", ".comate", "dist", "node_modules", "__pycache__"} for part in path.parts):
            continue
        if path.suffix.lower() in {".png", ".jpg", ".zip", ".json"} and path.stat().st_size > 200_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pattern in patterns:
            if pattern.search(text):
                hits.append(str(path.relative_to(ROOT)))
                break
    assert not hits, f"疑似密钥出现在: {hits}"
