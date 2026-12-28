#!/usr/bin/env python3
"""Download public sample documents and validate conversion end-to-end.

Run from the project root:

    /usr/bin/python3 scripts/validate_public_cases.py

The downloaded files are third-party public test fixtures.  They are stored
under ``validation/downloads/`` and are not committed to the repository; only
the URL, SHA-256 and result report are kept as evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from opendocflow.models import ConvertOptions, Status, VerifyLevel  # noqa: E402
from opendocflow.pipeline import convert_file  # noqa: E402
from opendocflow.verify.content import extract_text  # noqa: E402

RAW = "https://raw.githubusercontent.com"
POI = RAW + "/apache/poi/trunk/test-data"

CASES: List[Dict[str, Any]] = [
    # --- normal office documents ---
    {"name": "poi_60316.docx", "category": "word", "url": POI + "/document/60316.docx", "expect": "success"},
    {"name": "py_docx_test.docx", "category": "word", "url": RAW + "/python-openxml/python-docx/master/tests/test_files/test.docx", "expect": "success"},
    {"name": "py_docx_having_images.docx", "category": "word", "url": RAW + "/python-openxml/python-docx/master/tests/test_files/having-images.docx", "expect": "success"},
    {"name": "poi_55966.docx", "category": "word", "url": POI + "/document/55966.docx", "expect": "success"},
    {"name": "poi_52288.docx", "category": "word", "url": POI + "/document/52288.docx", "expect": "success"},
    {"name": "poi_123233_charts.xlsx", "category": "excel", "url": POI + "/spreadsheet/123233_charts.xlsx", "expect": "success"},
    {"name": "poi_1_NoIden.xlsx", "category": "excel", "url": POI + "/spreadsheet/1_NoIden.xlsx", "expect": "success"},
    {"name": "poi_50755_formula.xlsx", "category": "excel", "url": POI + "/spreadsheet/50755_workday_formula_example.xlsx", "expect": "success"},
    {"name": "poi_47504.xlsx", "category": "excel", "url": POI + "/spreadsheet/47504.xlsx", "expect": "success"},
    {"name": "poi_Simple.xls", "category": "excel_legacy", "url": POI + "/spreadsheet/Simple.xls", "expect": "success"},
    {"name": "poi_chinese-provinces.xls", "category": "excel_legacy", "url": POI + "/spreadsheet/chinese-provinces.xls", "expect": "success"},
    {"name": "poi_SampleShow.pptx", "category": "slides", "url": POI + "/slideshow/SampleShow.pptx", "expect": "success"},
    {"name": "py_pptx_test.pptx", "category": "slides", "url": RAW + "/scanny/python-pptx/master/tests/test_files/test.pptx", "expect": "success"},
    {"name": "poi_basic_test_ppt_file.ppt", "category": "slides_legacy", "url": POI + "/slideshow/basic_test_ppt_file.ppt", "expect": "success"},
    {"name": "poi_54880_chinese.ppt", "category": "slides_legacy", "url": POI + "/slideshow/54880_chinese.ppt", "expect": "success"},
    {"name": "lo_DUMMY2.odt", "category": "odf_text", "url": RAW + "/LibreOffice/core/master/sw/qa/extras/odfexport/data/DUMMY2.odt", "expect": "success"},
    {"name": "lo_WordTest_edit.odt", "category": "odf_text", "url": RAW + "/LibreOffice/core/master/sw/qa/extras/odfexport/data/WordTest_edit.odt", "expect": "success"},
    {"name": "poi_SampleSS.ods", "category": "odf_sheet", "url": POI + "/spreadsheet/SampleSS.ods", "expect": "success"},
    {"name": "lo_3AnchorTypes.ods", "category": "odf_sheet", "url": RAW + "/LibreOffice/core/master/sc/qa/unit/data/ods/3AnchorTypes.ods", "expect": "success"},
    {"name": "lo_AllTransitions.odp", "category": "odf_slides", "url": RAW + "/LibreOffice/core/master/sd/qa/unit/data/AllTransitions.odp", "expect": "success"},
    {"name": "lo_4010_min.rtf", "category": "rtf", "url": RAW + "/LibreOffice/core/master/sw/qa/extras/rtfexport/data/4010_min.rtf", "expect": "success"},
    {"name": "lo_PageAndParagraphFilled.html", "category": "html", "url": RAW + "/LibreOffice/core/master/sw/qa/extras/htmlimport/data/PageAndParagraphFilled.html", "expect": "success"},
    {"name": "lo_inlined_image.html", "category": "html", "url": RAW + "/LibreOffice/core/master/sw/qa/extras/htmlimport/data/inlined_image.html", "expect": "success"},
    {"name": "poi_README.md", "category": "markdown", "url": RAW + "/apache/poi/trunk/README.md", "expect": "success"},
    {"name": "seaborn_iris.csv", "category": "csv", "url": RAW + "/mwaskom/seaborn-data/master/iris.csv", "expect": "success"},
    # --- images (incl. EXIF orientation and TIFF) ---
    {"name": "exif_Landscape_6.jpg", "category": "image", "url": RAW + "/recurser/exif-orientation-examples/master/Landscape_6.jpg", "expect": "success"},
    {"name": "exif_Portrait_6.jpg", "category": "image", "url": RAW + "/recurser/exif-orientation-examples/master/Portrait_6.jpg", "expect": "success"},
    {"name": "py_docx_300-dpi.TIF", "category": "image", "url": RAW + "/python-openxml/python-docx/master/tests/test_files/300-dpi.TIF", "expect": "success"},
    {"name": "py_docx_72-dpi.tiff", "category": "image", "url": RAW + "/python-openxml/python-docx/master/tests/test_files/72-dpi.tiff", "expect": "success"},
    # --- encrypted inputs: must be detected, never silently converted ---
    {"name": "enc_PasswordProtected.doc", "category": "encrypted", "url": POI + "/document/PasswordProtected.doc", "expect": "encrypted"},
    {"name": "enc_protected_passtika.xlsx", "category": "encrypted", "url": POI + "/spreadsheet/protected_passtika.xlsx", "expect": "encrypted"},
    {"name": "enc_password.xls", "category": "encrypted", "url": POI + "/spreadsheet/password.xls", "expect": "encrypted"},
    {"name": "enc_Password_Protected-hello.ppt", "category": "encrypted", "url": POI + "/slideshow/Password_Protected-hello.ppt", "expect": "encrypted"},
    # --- corrupt sample: must be repaired or fail with a typed error, never crash ---
    {"name": "corrupt_xlsx-corrupted.xlsx", "category": "corrupt", "url": POI + "/spreadsheet/xlsx-corrupted.xlsx", "expect": "recoverable"},
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, target: Path, timeout: float = 60.0) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 0:
        return sha256_file(target)
    tmp = target.with_name(target.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "opendocflow-validation/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        with tmp.open("wb") as handle:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
    tmp.replace(target)
    return sha256_file(target)


def evaluate(case: Dict[str, Any], result: Any, output_path: Path) -> bool:
    expect = case.get("expect", "success")
    if expect == "success":
        return (
            result.status in {Status.SUCCESS, Status.DEGRADED}
            and output_path.exists()
            and result.verification.structure == "pass"
        )
    if expect == "encrypted":
        return (
            result.status == Status.FAILED
            and result.error is not None
            and result.error.code == "ENCRYPTED_DOCUMENT"
        )
    if expect == "recoverable":
        return (
            (result.status in {Status.SUCCESS, Status.DEGRADED} and output_path.exists())
            or (
                result.status == Status.FAILED
                and result.error is not None
                and result.error.code
                in {
                    "REPAIR_FAILED",
                    "CORRUPT_DOCUMENT",
                    "BACKEND_FAILED",
                    "OUTPUT_INVALID",
                    "PARSE_ERROR",
                }
            )
        )
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default=None, help="comma-separated case names or category")
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args(argv)

    downloads = ROOT / "validation" / "downloads"
    outputs = ROOT / "validation" / "output"
    downloads.mkdir(parents=True, exist_ok=True)
    outputs.mkdir(parents=True, exist_ok=True)

    selected = CASES
    if args.only:
        tokens = {t.strip() for t in args.only.split(",") if t.strip()}
        selected = [
            c
            for c in CASES
            if c["name"] in tokens or c["category"] in tokens
        ]

    records: List[Dict[str, Any]] = []
    started_all = time.monotonic()
    for case in selected:
        start = time.monotonic()
        record: Dict[str, Any] = {
            "name": case["name"],
            "category": case["category"],
            "url": case["url"],
            "expect": case["expect"],
        }
        src = downloads / case["name"]
        try:
            sha = download(case["url"], src)
            record["sha256"] = sha
            record["input_bytes"] = src.stat().st_size
        except Exception as exc:  # noqa: BLE001
            record["download_error"] = f"{type(exc).__name__}: {exc}"
            record["passed"] = False
            records.append(record)
            print(f"[DOWNLOAD-FAIL] {case['name']}: {record['download_error']}")
            continue

        output_path = outputs / (Path(case["name"]).stem + ".pdf")
        options = ConvertOptions(
            timeout=args.timeout, verify=VerifyLevel.STANDARD, overwrite=True
        )
        result = convert_file(src, output_path, options=options)
        record.update(
            {
                "status": result.status.value,
                "error_code": result.error.code if result.error else None,
                "error_message": result.error.message if result.error else None,
                "backend": result.backend,
                "pages": result.metrics.pages,
                "duration_ms": result.metrics.duration_ms,
                "output_path": result.target.path if result.target else None,
                "output_bytes": result.target.bytes if result.target else None,
                "output_sha256": result.target.sha256 if result.target else None,
                "repairs": [r.to_dict() for r in result.repairs],
                "warnings": [w.to_dict() for w in result.warnings],
                "verification": result.verification.to_dict(),
            }
        )
        record["passed"] = evaluate(case, result, output_path)
        if output_path.exists():
            try:
                text = extract_text(output_path)
                record["extracted_chars"] = len(text)
                record["extracted_sample"] = text[:160].replace("\x0c", "")
            except Exception as exc:  # noqa: BLE001
                record["extracted_chars"] = 0
                record["extract_error"] = str(exc)
        record["elapsed_ms"] = int((time.monotonic() - start) * 1000)
        records.append(record)
        print(
            f"[{'PASS' if record['passed'] else 'FAIL'}] {case['name']} "
            f"status={record['status']} pages={record.get('pages')} "
            f"err={record.get('error_code')} repairs={len(record.get('repairs') or [])} "
            f"warnings={len(record.get('warnings') or [])} "
            f"{record['elapsed_ms']}ms"
        )

    summary = {
        "tool_version": __import__("opendocflow").__version__,
        "total": len(records),
        "passed": sum(1 for r in records if r.get("passed")),
        "failed": sum(1 for r in records if not r.get("passed")),
        "duration_ms": int((time.monotonic() - started_all) * 1000),
        "cases": records,
    }
    report_json = ROOT / "validation" / "public_report.json"
    report_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Public validation report",
        "",
        f"- tool version: {summary['tool_version']}",
        f"- total: {summary['total']}, passed: {summary['passed']}, failed: {summary['failed']}",
        f"- duration: {summary['duration_ms']} ms",
        "",
        "| Case | Category | Expect | Status | Pages | Repairs | Warnings | Pass |",
        "|---|---|---|---|---:|---:|---:|---|",
    ]
    for r in records:
        lines.append(
            "| {name} | {category} | {expect} | {status} | {pages} | {repairs} | {warnings} | {passed} |".format(
                name=r["name"],
                category=r["category"],
                expect=r["expect"],
                status=r.get("status", r.get("download_error", "download_failed")),
                pages=r.get("pages", "-"),
                repairs=len(r.get("repairs") or []),
                warnings=len(r.get("warnings") or []),
                passed="PASS" if r.get("passed") else "FAIL",
            )
        )
    lines.extend(["", "## Source URLs", ""])
    for r in records:
        lines.append(
            f"- `{r['name']}` ({r['category']}): {r['url']}  \n"
            f"  sha256=`{r.get('sha256', 'n/a')}`, bytes={r.get('input_bytes', 0)}"
        )
    lines.extend(
        [
            "",
            "> Samples are third-party public test data downloaded only for validation;",
            "> binaries are not redistributed in this repository.",
        ]
    )
    report_md = ROOT / "validation" / "public_report.md"
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nTOTAL {summary['passed']}/{summary['total']} passed -> {report_json}")
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
