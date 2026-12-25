"""WorkBuddy 技能 / 专家包校验测试。"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_packer():
    spec = importlib.util.spec_from_file_location("workbuddy_package_tool", ROOT / "tools" / "package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


packer = _load_packer()


def test_every_skill_package_is_valid():
    failures = {}
    for skill in packer.discover_skills():
        errors = packer.validate_skill(skill)
        if errors:
            failures[skill.name] = errors
    assert not failures, f"技能包校验失败: {json.dumps(failures, ensure_ascii=False, indent=2)}"


def test_every_expert_package_is_valid():
    failures = {}
    for expert in packer.discover_experts():
        errors = packer.validate_expert(expert)
        if errors:
            failures[expert.name] = errors
    assert not failures, f"专家包校验失败: {json.dumps(failures, ensure_ascii=False, indent=2)}"


def test_civil_ontology_package_contract():
    package = ROOT / "experts" / "civil-ontology"
    manifest = json.loads((package / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "civil-ontology"
    assert manifest["plugin"] == "civil-ontology"
    assert manifest["expertType"] == "agent"
    assert manifest["agentName"] == "civil-ontology"
    assert len(manifest["tags"]) == 3
    assert len(manifest["quickPrompts"]) == 3
    assert manifest["defaultInitPrompt"] == manifest["quickPrompts"][0]
    assert 40 <= len(manifest["displayDescription"]["zh"]) <= 50
    for rel in manifest["agents"] + manifest["skills"]:
        assert (package / rel).exists(), f"引用路径不存在: {rel}"
    for name in ("model.json", "code.json", "approved-methods.json", "method-approval.json", "company.json"):
        assert (package / "skills" / "civil-review" / "references" / "ontology" / name).is_file()


def test_agent_definition_has_required_frontmatter():
    agent = ROOT / "experts" / "civil-ontology" / "agents" / "civil-ontology.md"
    fm, body = packer.parse_frontmatter(agent.read_text(encoding="utf-8"))
    assert fm["name"] == "civil-ontology"
    assert fm["description"]
    assert fm["displayName"]["zh"] and fm["displayName"]["en"]
    assert fm["profession"]["zh"] and fm["profession"]["en"]
    assert "tools" not in fm
    assert "# 民事法律关系本体专家" in body


def test_civil_cli_commands():
    cli = ROOT / "experts" / "civil-ontology" / "skills" / "civil-review" / "scripts" / "civil-cli.mjs"
    cases = [
        (["ontology", "合同"], "合同或制度"),
        (["statute", "577"], "第五百七十七条"),
        (["methods", "--domain", "买卖与供应"], "所有权转移与验收、价款支付"),
        (["method", "所有权转移与验收、价款支付"], "适用前提"),
        (["company", "search", "审批"], "企业审查参考"),
    ]
    for args, expected in cases:
        out = subprocess.run(
            ["node", str(cli), *args],
            capture_output=True, text=True, timeout=30, check=False,
        )
        assert out.returncode == 0, f"{args} 执行失败: {out.stderr}"
        assert expected in out.stdout, f"{args} 输出缺少 {expected}: {out.stdout[:200]}"


def _run_cli(cli, *args, timeout=60):
    result = subprocess.run(
        ["node", str(cli), *args],
        capture_output=True, text=True, timeout=timeout, check=False,
    )
    assert result.returncode == 0, f"{args} 执行失败: {result.stderr}"
    return result.stdout


def _sample_packet():
    return {
        "id": "sample-01",
        "taskMode": "contract",
        "scene": "采购业务",
        "stance": "买方",
        "stage": "签约前",
        "sources": [
            {"id": "C1", "kind": "正文", "locator": "第4条", "text": "合同签订后支付30%货款，货到且发票到后30天支付70%货款。"},
            {"id": "C2", "kind": "正文", "locator": "第5条", "text": "货到后十日内办理验收。"},
            {"id": "C3", "kind": "正文", "locator": "第6条", "text": "以买方下达的内向交货单所载日期为准。"},
        ],
    }


def test_civil_cli_review_engine(tmp_path):
    cli = ROOT / "experts" / "civil-ontology" / "skills" / "civil-review" / "scripts" / "civil-cli.mjs"
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(_sample_packet(), ensure_ascii=False), encoding="utf-8")

    assert "packet JSON schema" in _run_cli(cli, "fields")

    analyzed = json.loads(_run_cli(cli, "analyze", str(packet_path)))
    assert analyzed["id"] == "sample-01"
    assert analyzed["installments"]
    assert analyzed["findings"]

    counsel_dir = tmp_path / "counsel"
    counsel = _run_cli(cli, "counsel", str(packet_path), "--out", str(counsel_dir))
    assert "采购业务审查意见" in counsel
    assert (counsel_dir / "sample-01-counsel.md").is_file()
    assert (counsel_dir / "sample-01-counsel.html").is_file()

    report_dir = tmp_path / "report"
    report = _run_cli(cli, "report", str(packet_path), "--out", str(report_dir))
    report_md = report_dir / "sample-01-report.md"
    assert report_md.is_file() and "Case 审查报告" in report_md.read_text(encoding="utf-8")
    assert (report_dir / "sample-01-report.html").is_file()
    assert "已写入" in report


def test_civil_cli_word_export_and_revision(tmp_path):
    cli = ROOT / "experts" / "civil-ontology" / "skills" / "civil-review" / "scripts" / "civil-cli.mjs"
    packet_path = tmp_path / "packet.json"
    packet_path.write_text(json.dumps(_sample_packet(), ensure_ascii=False), encoding="utf-8")

    review = {
        "title": "测试合同审查意见",
        "stance": "买方",
        "materialScope": "本次审阅合同正文第4至6条",
        "decision": "建议补充验收与付款条件衔接条款后签署",
        "profile": ["采购合同"],
        "risks": [
            {
                "risk": "付款触发与验收条件衔接不清",
                "refs": [{"sourceId": "C1", "name": "第4条 付款", "quote": "合同签订后支付30%货款，货到且发票到后30天支付70%货款。"}],
                "status": "须先处理",
                "action": "明确验收合格是否为尾款支付条件",
            }
        ],
        "approval": ["按公司现行合同审批制度完成审批"],
        "conclusion": "补充验收与付款衔接条款并完成审批后签署",
    }
    review_path = tmp_path / "review.json"
    review_path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    docx_path = tmp_path / "out.docx"
    out = _run_cli(cli, "word", str(packet_path), str(review_path), str(docx_path))
    assert "已生成 Word 审查意见" in out
    assert docx_path.is_file() and docx_path.read_bytes()[:2] == b"PK"

    vendor = ROOT / "experts" / "civil-ontology" / "skills" / "civil-review" / "scripts" / "lib" / "word" / "vendor" / "document-export.mjs"
    maker = tmp_path / "make-docx.mjs"
    maker.write_text(
        "import fs from 'node:fs';\n"
        f"import {{createDocx}} from {json.dumps(vendor.as_uri())};\n"
        "fs.writeFileSync(process.argv[2], createDocx({title: '测试合同', markdown: '合同签订后支付30%货款，货到且发票到后30天支付70%货款。\\n'}));\n",
        encoding="utf-8",
    )
    source_path = tmp_path / "source.docx"
    made = subprocess.run(
        ["node", str(maker), str(source_path)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert made.returncode == 0, made.stderr

    changes = [
        {
            "before": "合同签订后支付30%货款，货到且发票到后30天支付70%货款。",
            "ref": {"sourceId": "C1", "name": "第4条 付款", "quote": "合同签订后支付30%货款"},
            "after": "合同签订后支付30%货款，货到、验收合格且发票到后30天支付70%货款。",
            "reason": "补充验收合格条件",
        }
    ]
    changes_path = tmp_path / "changes.json"
    changes_path.write_text(json.dumps(changes, ensure_ascii=False), encoding="utf-8")
    revised_path = tmp_path / "revised.docx"
    out = _run_cli(cli, "revise", str(source_path), str(packet_path), str(changes_path), str(revised_path))
    assert "已生成带修订的合同" in out
    assert revised_path.is_file() and revised_path.read_bytes()[:2] == b"PK"


def test_package_tool_check_exit_code():
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "package.py"), "--check"],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout
