#!/usr/bin/env python3
"""WorkBuddy 技能 / 专家包校验与打包工具。

用法:
  python3 tools/package.py --check [路径...]   校验（默认校验全部）
  python3 tools/package.py --all               校验并打包全部到 dist/
  python3 tools/package.py <路径>              校验并打包指定包
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

CATEGORY_IDS = {
    "01-ProductDesign", "02-Engineering", "03-GameSpatial", "04-DataAI",
    "05-MarketingGrowth", "06-ContentCreative", "07-SalesCommerce",
    "08-FinanceInvestment", "09-OperationsHR", "10-ProjectQuality",
    "11-SecurityCompliance", "12-IndustryConsultant", "13-TencentZone",
    "14-WorldWise", "15-Education",
}

SKILL_REQUIRED = [
    "name", "display_name", "display_name_en", "description",
    "description_zh", "description_en", "version", "author",
]

AGENT_REQUIRED = ["name", "description", "displayName", "profession"]

EXCLUDE_NAMES = {".DS_Store", "__pycache__", "node_modules", ".git", ".pytest_cache"}
SECRET_PATTERNS = [
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
]


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """解析 SKILL.md / agent md 的简单 YAML frontmatter（无第三方依赖）。"""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, text
    data: dict = {}
    current = None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        if line.startswith("- "):
            if current is not None and isinstance(data.get(current), list):
                data[current].append(_unquote(line[2:]))
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if indent == 0:
            if value == "":
                data[key] = None
                current = key
            else:
                data[key] = _unquote(value)
                current = None
        else:
            if current is not None:
                if not isinstance(data.get(current), dict):
                    data[current] = {}
                if value == "":
                    data[current][key] = None
                else:
                    data[current][key] = _unquote(value)
    body = "\n".join(lines[end + 1:])
    return data, body


def _is_localized(value) -> bool:
    return isinstance(value, dict) and bool(value.get("en")) and bool(value.get("zh"))


def _zh_len(value: str) -> int:
    return len(value.strip())


def validate_skill(skill_dir: Path) -> list[str]:
    errors: list[str] = []
    skill_dir = Path(skill_dir)
    md = skill_dir / "SKILL.md"
    if not md.is_file():
        return [f"{skill_dir.name}: 缺少 SKILL.md"]
    fm, _ = parse_frontmatter(md.read_text(encoding="utf-8"))
    for key in SKILL_REQUIRED:
        if not fm.get(key):
            errors.append(f"{skill_dir.name}: SKILL.md 缺少必填字段 {key}")
    if fm.get("name") and fm["name"] != skill_dir.name:
        errors.append(f"{skill_dir.name}: SKILL.md name={fm['name']} 与目录名不一致")
    if not re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", str(fm.get("name", ""))):
        errors.append(f"{skill_dir.name}: name 需为小写字母与连字符")
    if fm.get("version") and not re.match(r"^\d+\.\d+\.\d+", str(fm["version"])):
        errors.append(f"{skill_dir.name}: version 需为语义化版本")
    return errors


def _resolve(package_dir: Path, value: str) -> Path:
    return (package_dir / value).resolve()


def _validate_agent(agent_path: Path) -> list[str]:
    errors: list[str] = []
    if not agent_path.is_file():
        return [f"agent 文件不存在: {agent_path.name}"]
    fm, _ = parse_frontmatter(agent_path.read_text(encoding="utf-8"))
    for key in AGENT_REQUIRED:
        if not fm.get(key):
            errors.append(f"{agent_path.name}: 缺少 frontmatter 字段 {key}")
    if fm.get("name") and fm["name"] != agent_path.stem:
        errors.append(f"{agent_path.name}: name={fm.get('name')} 与文件名不一致")
    for key in ("displayName", "profession"):
        if fm.get(key) and not _is_localized(fm[key]):
            errors.append(f"{agent_path.name}: {key} 需包含 en/zh")
    if "tools" in fm:
        errors.append(f"{agent_path.name}: 不允许声明 tools")
    return errors


def _validate_avatar(path: Path, label: str) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"{label}: avatar 不存在: {path.name}"]
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        errors.append(f"{label}: avatar 需为 PNG/JPG")
    if path.stat().st_size > 500 * 1024:
        errors.append(f"{label}: avatar 超过 500KB")
    sips = shutil.which("sips")
    if sips and path.suffix.lower() == ".png":
        try:
            out = subprocess.run(
                [sips, "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
                capture_output=True, text=True, timeout=10, check=False,
            ).stdout
            w = re.search(r"pixelWidth:\s*(\d+)", out)
            h = re.search(r"pixelHeight:\s*(\d+)", out)
            if w and h and (int(w.group(1)) != 512 or int(h.group(1)) != 512):
                errors.append(f"{label}: avatar 尺寸为 {w.group(1)}x{h.group(1)}，应为 512x512")
        except Exception:
            pass
    return errors


def validate_expert(package_dir: Path) -> list[str]:
    errors: list[str] = []
    package_dir = Path(package_dir)
    name = package_dir.name
    manifest_path = package_dir / ".codebuddy-plugin" / "plugin.json"
    if not manifest_path.is_file():
        return [f"{name}: 缺少 .codebuddy-plugin/plugin.json"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{name}: plugin.json 不是合法 JSON: {exc}"]

    for key in [
        "name", "version", "description", "author", "agents", "expertType",
        "agentName", "displayName", "profession", "displayDescription",
        "avatar", "categoryId", "defaultInitPrompt", "plugin", "tags", "quickPrompts",
    ]:
        if not manifest.get(key):
            errors.append(f"{name}: plugin.json 缺少必填字段 {key}")

    if manifest.get("name") != name:
        errors.append(f"{name}: plugin.json name={manifest.get('name')} 与目录名不一致")
    if manifest.get("plugin") and manifest["plugin"] != manifest.get("name"):
        errors.append(f"{name}: plugin 字段必须与 name 一致")
    if manifest.get("version") and not re.match(r"^\d+\.\d+\.\d+", str(manifest["version"])):
        errors.append(f"{name}: version 需为语义化版本")
    if manifest.get("expertType") not in {"agent", "team"}:
        errors.append(f"{name}: expertType 必须为 agent 或 team")

    for key in ("displayName", "profession", "displayDescription", "defaultInitPrompt"):
        if manifest.get(key) and not _is_localized(manifest[key]):
            errors.append(f"{name}: {key} 需包含 en/zh")

    desc_zh = (manifest.get("displayDescription") or {}).get("zh", "")
    if desc_zh and not 40 <= _zh_len(desc_zh) <= 50:
        errors.append(f"{name}: displayDescription.zh 长度为 {_zh_len(desc_zh)}，需 40-50 字")

    tags = manifest.get("tags") or []
    if len(tags) != 3:
        errors.append(f"{name}: tags 需固定 3 个，当前 {len(tags)}")
    for tag in tags:
        if not _is_localized(tag):
            errors.append(f"{name}: tags 每项需含 en/zh")

    prompts = manifest.get("quickPrompts") or []
    if len(prompts) != 3:
        errors.append(f"{name}: quickPrompts 需固定 3 个，当前 {len(prompts)}")
    for prompt in prompts:
        if not _is_localized(prompt):
            errors.append(f"{name}: quickPrompts 每项需含 en/zh")
    if prompts and manifest.get("defaultInitPrompt") != prompts[0]:
        errors.append(f"{name}: defaultInitPrompt 必须与 quickPrompts[0] 一致")

    if manifest.get("categoryId") not in CATEGORY_IDS:
        errors.append(f"{name}: 未知 categoryId {manifest.get('categoryId')}")

    agent_name = manifest.get("agentName")
    agents = manifest.get("agents") or []
    agent_paths = []
    for rel in agents:
        p = _resolve(package_dir, str(rel))
        agent_paths.append(p)
        errors.extend(_validate_agent(p))
    if agent_name:
        expected = package_dir / "agents" / f"{agent_name}.md"
        if not expected.is_file():
            errors.append(f"{name}: 缺少主 Agent 文件 agents/{agent_name}.md")
        elif expected.resolve() not in [p.resolve() for p in agent_paths if p.exists()]:
            errors.append(f"{name}: agentName 未包含在 agents 列表")

    for rel in manifest.get("skills") or []:
        skill_dir = _resolve(package_dir, str(rel))
        if not (skill_dir / "SKILL.md").is_file():
            errors.append(f"{name}: skills 目录缺少 SKILL.md: {rel}")
        else:
            errors.extend(validate_skill(skill_dir))

    avatar = manifest.get("avatar")
    if avatar:
        errors.extend(_validate_avatar(_resolve(package_dir, str(avatar)), name))

    if manifest.get("expertType") == "team":
        errors.extend(_validate_team(package_dir, manifest))

    errors.extend(scan_secrets(package_dir, name))
    return errors


def _validate_team(package_dir: Path, manifest: dict) -> list[str]:
    errors: list[str] = []
    name = package_dir.name
    team_info = manifest.get("teamInfo") or {}
    lead = team_info.get("leadAgent")
    members_agents = team_info.get("memberAgents") or []
    declared = set()
    for rel in manifest.get("agents") or []:
        declared.add(Path(str(rel)).stem)
    if not lead:
        errors.append(f"{name}: teamInfo.leadAgent 缺失")
    elif lead not in declared:
        errors.append(f"{name}: leadAgent {lead} 不在 agents 中")
    elif lead == "team-lead":
        errors.append(f"{name}: 主理人名称不可使用通用 team-lead")
    for member in members_agents:
        if member not in declared:
            errors.append(f"{name}: memberAgent {member} 不在 agents 中")
    settings = package_dir / "settings.json"
    if not settings.is_file():
        errors.append(f"{name}: 专家团缺少 settings.json")
    else:
        try:
            data = json.loads(settings.read_text(encoding="utf-8"))
            if not any(lead and lead in json.dumps(v, ensure_ascii=False) for v in data.values()):
                errors.append(f"{name}: settings.json 未声明主理人 {lead}")
        except json.JSONDecodeError as exc:
            errors.append(f"{name}: settings.json 非法: {exc}")
    member_ids = {m.get("id") for m in manifest.get("members") or []}
    if not member_ids:
        errors.append(f"{name}: 专家团缺少 members")
    for entry in manifest.get("members") or []:
        for key in ("id", "name", "profession", "avatar", "role"):
            if not entry.get(key):
                errors.append(f"{name}: members 项缺少 {key}")
        if entry.get("avatar"):
            errors.extend(_validate_avatar(_resolve(package_dir, str(entry["avatar"])), f"{name}/{entry.get('id')}"))
    if declared and declared - member_ids:
        errors.append(f"{name}: members 未覆盖 agents: {sorted(declared - member_ids)}")
    return errors


def scan_secrets(package_dir: Path, name: str) -> list[str]:
    errors: list[str] = []
    for path in package_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() in {".png", ".jpg", ".jpeg", ".zip", ".docx"}:
            continue
        if path.stat().st_size > 2 * 1024 * 1024:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"{name}: 疑似包含密钥/Token: {path.relative_to(package_dir)}")
                break
    return errors


def discover_skills() -> list[Path]:
    base = ROOT / "skills"
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))


def discover_experts() -> list[Path]:
    base = ROOT / "experts"
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))


def kind_of(path: Path) -> str:
    path = path.resolve()
    if (path / ".codebuddy-plugin" / "plugin.json").is_file():
        return "expert"
    if (path / "SKILL.md").is_file():
        return "skill"
    try:
        rel = path.relative_to(ROOT)
    except ValueError:
        return "unknown"
    if rel.parts and rel.parts[0] == "experts":
        return "expert"
    if rel.parts and rel.parts[0] == "skills":
        return "skill"
    return "unknown"


def validate_package(path: Path) -> list[str]:
    kind = kind_of(path)
    if kind == "expert":
        return validate_expert(path)
    if kind == "skill":
        return validate_skill(path)
    return [f"{path}: 无法识别包类型（需含 .codebuddy-plugin/plugin.json 或 SKILL.md）"]


def package_package(path: Path) -> Path:
    path = path.resolve()
    kind = kind_of(path)
    errors = validate_package(path)
    if errors:
        raise ValueError("\n".join(errors))
    if kind == "expert":
        name = path.name
    elif kind == "skill":
        name = path.name
    else:
        raise ValueError(f"无法识别包类型: {path}")
    DIST.mkdir(exist_ok=True)
    out = DIST / f"{name}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(path.rglob("*")):
            if not file.is_file():
                continue
            if any(part in EXCLUDE_NAMES for part in file.parts):
                continue
            if file.name.endswith((".pyc", ".zip")):
                continue
            arc = Path(name) / file.relative_to(path)
            zf.write(file, arc.as_posix())
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WorkBuddy 包校验与打包")
    parser.add_argument("paths", nargs="*", help="技能或专家包目录")
    parser.add_argument("--check", action="store_true", help="只校验，不打包")
    parser.add_argument("--all", action="store_true", help="处理全部 skills/ 与 experts/")
    args = parser.parse_args(argv)

    targets: list[Path]
    if args.paths:
        targets = [Path(p).resolve() for p in args.paths]
    else:
        if args.check or args.all or (not args.paths and not args.check and not args.all):
            targets = discover_skills() + discover_experts()
        else:
            targets = []

    if not targets:
        print("没有找到技能或专家包。")
        return 0

    failed = 0
    for target in targets:
        errors = validate_package(target)
        if errors:
            failed += 1
            print(f"FAIL {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")
            for err in errors:
                print(f"  - {err}")
            continue
        print(f"PASS {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")
        if not args.check:
            out = package_package(target)
            print(f"  -> {out.relative_to(ROOT)} ({out.stat().st_size} bytes)")

    if failed:
        print(f"\n{failed} 个包校验失败。")
        return 1
    print(f"\n全部 {len(targets)} 个包校验通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
