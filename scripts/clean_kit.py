#!/usr/bin/env python3
"""Unified pure-stdlib CLI for single/multi-table scientific cleaning: init, build, and disk verify."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from table_probe import load_json_sig


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_delivery(input_dir: Path, out_dir: Path, case_path: Path | None = None) -> dict:
    """Independent disk-level post-build verification supporting both single-table and multi-table deliveries."""
    inp, out = Path(input_dir).resolve(), Path(out_dir).resolve()
    errors, warnings, checks = [], [], []

    if not out.is_dir():
        return {"status": "fail", "exit_code": 1, "errors": [f"Output directory missing: {out}"], "warnings": [], "checks": []}

    qr_path, res_path, md_path = out / "quality-report.json", out / "result.json", out / "data-quality-report.md"
    report = None
    if qr_path.is_file():
        try:
            report = load_json_sig(qr_path)
            checks.append("quality-report.json valid UTF-8 JSON")
        except Exception as exc:
            errors.append(f"Invalid quality-report.json: {exc}")

    # 1. Verify raw inputs remained read-only (SHA-256 match)
    if isinstance(report, dict) and isinstance(report.get("inputs"), dict):
        for rel, expected_sha in report["inputs"].items():
            fp = (inp / rel).resolve()
            if not fp.is_file():
                errors.append(f"Input missing on disk: {rel}")
            elif _sha256(fp) != expected_sha:
                errors.append(f"Input mutated after build: {rel}")
        if not errors:
            checks.append(f"Verified {len(report['inputs'])} read-only input SHA-256 hash(es)")

    # 2. Disk-parse cleaned table(s) (single or cleaned/*_cleaned.csv)
    cleaned_files = []
    if (out / "cleaned.csv").is_file():
        cleaned_files.append(out / "cleaned.csv")
    if (out / "cleaned").is_dir():
        cleaned_files.extend(sorted((out / "cleaned").glob("*_cleaned.csv")))
    total_cleaned_rows = 0
    for cf in cleaned_files:
        with cf.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        total_cleaned_rows += len(rows)
        for idx, row in enumerate(rows, 1):
            for col, val in row.items():
                if val is None:
                    errors.append(f"{cf.name} row {idx}: ragged column {col}")
                elif str(val).strip().lower() in ("nan", "inf", "-inf", "infinity", "-infinity"):
                    errors.append(f"{cf.name} row {idx} col {col}: non-finite token {val!r}")
    if cleaned_files:
        checks.append(f"Disk-parsed {len(cleaned_files)} cleaned table(s) ({total_cleaned_rows} rows)")
        if isinstance(report, dict) and report.get("output_rows") != total_cleaned_rows:
            errors.append(f"Output row mismatch: report.output_rows={report.get('output_rows')} != disk({total_cleaned_rows})")

    # 3. Record-map row conservation
    rmap_path = out / "record-map.csv"
    if rmap_path.is_file():
        with rmap_path.open("r", encoding="utf-8", newline="") as fh:
            rmap_rows = list(csv.DictReader(fh))
        deduped = sum(1 for r in rmap_rows if r.get("action") == "deduplicate")
        retained = len(rmap_rows) - deduped
        if isinstance(report, dict):
            if report.get("input_rows") != len(rmap_rows):
                errors.append(f"Row conservation failed: report.input_rows={report.get('input_rows')} != record-map({len(rmap_rows)})")
            if report.get("removed_rows") != deduped or report.get("retained_rows") != retained:
                errors.append(f"Dedupe conservation failed: report({report.get('retained_rows')}/{report.get('removed_rows')}) != disk({retained}/{deduped})")
        checks.append(f"record-map.csv row conservation verified ({len(rmap_rows)} -> {retained} retained, {deduped} deduped)")

    # 4. Change-log silent imputation check
    clog_path = out / "change-log.csv"
    if clog_path.is_file():
        with clog_path.open("r", encoding="utf-8", newline="") as fh:
            clog_rows = list(csv.DictReader(fh))
        for idx, e in enumerate(clog_rows, 1):
            if str(e.get("valid", "")).strip().lower() == "false" and str(e.get("cleaned_value", "")).strip() != "":
                errors.append(f"Silent imputation detected at change-log row {idx}: valid=False but cleaned_value={e.get('cleaned_value')!r}")
        if isinstance(report, dict) and report.get("observed_cells") != len(clog_rows):
            errors.append(f"Observed cell count mismatch: report={report.get('observed_cells')} != change-log({len(clog_rows)})")
        checks.append(f"change-log.csv audited ({len(clog_rows)} cell events, zero silent imputation)")

    # 5. Markdown quality report consistency check
    if md_path.is_file() and isinstance(report, dict):
        md_txt = md_path.read_text(encoding="utf-8")
        if f"| Input Rows | {report['input_rows']} |" not in md_txt:
            errors.append("data-quality-report.md input_rows disagrees with quality-report.json")
        else:
            checks.append("data-quality-report.md verified consistent with quality-report.json")

    # 6. Case vs result contract check
    cp = Path(case_path) if case_path else (inp / "case.json" if (inp / "case.json").is_file() else None)
    if cp and cp.is_file() and res_path.is_file():
        try:
            cobj, robj = load_json_sig(cp), load_json_sig(res_path)
            if cobj.get("case_id") and robj.get("case_id") != cobj.get("case_id"):
                errors.append(f"case_id mismatch: result={robj.get('case_id')!r} != case={cobj.get('case_id')!r}")
            if "status" in robj and robj["status"] not in ("success", "partial", "needs_review", "failed"):
                errors.append(f"Invalid status in result.json: {robj['status']!r}")
            checks.append("result.json vs case.json contract check passed")
        except Exception as exc:
            errors.append(f"Failed verifying result.json against case.json: {exc}")

    if isinstance(report, dict) and report.get("warnings"):
        warnings.append(f"quality-report contains {len(report['warnings'])} soft warning(s) retained for review")

    return {"status": "fail" if errors else "pass", "exit_code": 1 if errors else 0, "errors": errors, "warnings": warnings, "checks": checks}


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean scientific aggregate tables (single or multi-table), trace records, and verify deliveries.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Profile inputs, write corpus-digest.md, profile-summary.md, starter spec, and optional early partial checkpoint")
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--workdir", required=True)
    p_init.add_argument("--case", help="Optional path to case.json")
    p_init.add_argument("--output", help="Optional output directory to write early partial checkpoint")

    p_build = sub.add_parser("build", help="Apply declarative spec and atomically deliver single/multi-table artifacts + Markdown quality report")
    p_build.add_argument("--spec", required=True)
    p_build.add_argument("--out", required=True)
    p_build.add_argument("--input", help="Override input directory")

    p_ver = sub.add_parser("verify", help="Independent disk verification of delivery artifacts and read-only inputs")
    p_ver.add_argument("--input", required=True)
    p_ver.add_argument("--out", required=True)
    p_ver.add_argument("--case", help="Optional path to case.json")

    args = parser.parse_args()
    try:
        if args.command == "init":
            from profile_inputs import initialize
            res = initialize(Path(args.input), Path(args.workdir), args.case, args.output)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.command == "build":
            from delivery import build
            res = build(args.spec, args.out, args.input)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        res = verify_delivery(Path(args.input), Path(args.out), Path(args.case) if args.case else None)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return res["exit_code"]
    except (ValueError, KeyError, OSError, TypeError, ArithmeticError, LookupError, csv.Error, sqlite3.Error) as exc:
        parser.error(f"{args.command}: {exc}")


if __name__ == "__main__":
    sys.exit(main())
