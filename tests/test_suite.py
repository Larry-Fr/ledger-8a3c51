"""Standalone test suite for v8-J Skill: 16 tests covering multi-table, SI unit algebra, consistent_superset, smart init, Markdown report, and failure paths."""
from __future__ import annotations
import csv, json, sqlite3, sys, tempfile, unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from cleaning import measure, normalize_key_value, safe_left_join
from delivery import build
from profile_inputs import initialize
from clean_kit import verify_delivery
from units_engine import resolve_conversion


class TestV8ArchitectureLeap(unittest.TestCase):
    def test_01_si_dimensional_algebra_and_case_sensitivity(self):
        self.assertEqual(resolve_conversion("mg/cm²", "g/m²"), ("10", "0"))
        self.assertEqual(resolve_conversion("µg/mL", "mg/L"), ("1", "0"))
        self.assertEqual(resolve_conversion("mW", "W"), ("0.001", "0"))
        self.assertEqual(resolve_conversion("MW", "W"), ("1000000", "0"))
        self.assertEqual(resolve_conversion("℃", "K"), ("1", "273.15"))
        self.assertIsNone(resolve_conversion("mg/L", "W"))

    def test_02_auto_si_inline_scientific_and_zero_guard(self):
        r1 = measure("1.20×10⁻³ mW", target_unit="uW", auto_units=True, digits=2)
        self.assertTrue(r1["valid"])
        self.assertEqual(r1["value"], "1.20")
        r0 = measure("0", marks={"0": "nd"}, zero="zero")
        self.assertEqual((r0["valid"], r0["flag"]), (True, "zero"))
        r0_doc = measure("0", marks={"0": "nd"}, documented_zero_code=True)
        self.assertEqual((r0_doc["valid"], r0_doc["flag"]), (False, "nd"))

    def test_03_auto_affine_uncertainty_and_interval(self):
        u1 = measure("25.0 ± 0.5 ℃", target_unit="K", auto_units=True, digits=2)
        self.assertEqual(u1["value"], "298.15 ± 0.50")
        iv = measure("10 – 20 mg/cm²", target_unit="g/m²", auto_units=True, digits=0)
        self.assertEqual(iv["value"], "100 – 200")

    def test_04_inline_unit_conflict_and_bound_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "u.csv").write_text("id,val,u\n1,1.20×10⁻³ mW,\n2,< 0.50 mW,\n3,5.0 mW,MW\n", encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "u.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                "key": ["id"], "keep": ["id"],
                "fields": {"val": {"source": "val", "rule_id": "U1", "unit_column": "u", "target_unit": "uW",
                                   "auto_units": True, "digits": 2, "preserve_censored_bound": True}},
            }), encoding="utf-8")
            build(sp, out, inp)
            with (out / "cleaned.csv").open(encoding="utf-8") as fh:
                rows = {r["id"]: r for r in csv.DictReader(fh)}
            self.assertEqual(rows["1"]["val"], "1.20")
            self.assertEqual((rows["2"]["val"], rows["2"]["val_flag"], rows["2"]["val_bound"]), ("", "below_lod", "<500.00"))
            self.assertEqual(rows["3"]["val_flag"], "review")

    def test_05_approximate_key_and_consistent_superset_merge_vs_conflict(self):
        self.assertEqual(normalize_key_value(" s 001 ", ["strip", "casefold", "strip_separators"]), "s001")
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "m.csv").write_text("id,a,b\nS-001,10,\ns 001,,20\nS-002,1,5\nS_002,2,5\n", encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "m.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                "key": ["id"], "keep": ["id"],
                "normalize_key": {"id": ["strip", "casefold", "strip_separators"]},
                "dedupe": {"rule": "D_SUP", "policy": "consistent_superset"},
                "fields": {"a": {"source": "a", "rule_id": "A1"}, "b": {"source": "b", "rule_id": "B1"}},
            }), encoding="utf-8")
            summary = build(sp, out, inp)
            self.assertEqual((summary["removed_rows"], summary["review_rows"]), (1, 2))
            with (out / "cleaned.csv").open(encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            s1 = next(r for r in rows if r["id"].lower().replace("-", "") == "s001")
            self.assertEqual((s1["a"], s1["b"]), ("10", "20"))

    def test_06_multitable_orchestration_markdown_report_and_file_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "flux.csv").write_text("sid,flux,u\nF1,2.5,mg/cm²\n", encoding="utf-8")
            (inp / "conc.csv").write_text("cid,conc\nC1,500 ug/L\n", encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "MT-01"}), encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".",
                "tables": [
                    {"name": "flux", "sources": [{"path": "flux.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                     "key": ["sid"], "keep": ["sid"],
                     "fields": {"flux": {"source": "flux", "rule_id": "F1", "unit_column": "u", "target_unit": "g/m²", "auto_units": True, "digits": 2}}},
                    {"name": "conc", "sources": [{"path": "conc.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                     "key": ["cid"], "keep": ["cid"],
                     "fields": {"conc": {"source": "conc", "rule_id": "C1", "target_unit": "mg/L", "auto_units": True, "digits": 2}}},
                ],
                "output_contract": {
                    "change_log": "change-log.csv", "record_map": "record-map.csv",
                    "quality_report": "quality-report.json", "quality_report_md": "data-quality-report.md",
                    "reproduce": "reproduce_clean.py",
                    "file_map": {"cleaning-audit-log.json": "change_log"},
                    "result": {"path": "result.json", "metadata": {"case_id": "MT-01", "status": "success"},
                               "links": {"cleaned_tables": "cleaned_table", "report_md": "quality_report_md"},
                               "contract_fields": {"custom_flag": True}},
                },
            }), encoding="utf-8")
            summary = build(sp, out, inp)
            self.assertTrue(summary["multi_table"])
            self.assertTrue((out / "cleaned" / "flux_cleaned.csv").is_file())
            self.assertTrue((out / "cleaned" / "conc_cleaned.csv").is_file())
            self.assertTrue((out / "data-quality-report.md").is_file())
            self.assertTrue((out / "cleaning-audit-log.json").is_file())
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["custom_flag"], True)
            self.assertEqual(verify_delivery(inp, out)["exit_code"], 0)

    def test_07_smart_init_corpus_digest_multitable_starter_and_early_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, work, out = t / "in", t / "w", t / "out"
            inp.mkdir()
            (inp / "workorder.md").write_text("# Workorder\nConvert mg/L to ug/L.\n", encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "INIT-88"}), encoding="utf-8")
            (inp / "t1.csv").write_text("id,val\n001,1.25\n002,ND\n", encoding="utf-8")
            (inp / "t2.csv").write_text("sample,dt,temp\nA,2024-03-01,25.0\n", encoding="utf-8")
            info = initialize(inp, work, output_dir=out)
            self.assertTrue(info["multi_table_suggested"])
            self.assertTrue((work / "corpus-digest.md").is_file())
            self.assertIn("Convert mg/L", (work / "corpus-digest.md").read_text(encoding="utf-8"))
            self.assertTrue((work / "profile-summary.md").is_file())
            ckpt = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual((ckpt["case_id"], ckpt["status"]), ("INIT-88", "partial"))
            # Build must cleanly replace the early partial checkpoint without error
            build(work / "clean-spec.json", out, inp)
            final_res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(final_res["status"], "success")

    def test_08_date_normalization_and_ambiguity(self):
        self.assertEqual(measure("15-Mar-2024", field_type="date")["value"], "2024-03-15")
        d_amb = measure("03/04/2024", field_type="date")
        self.assertEqual((d_amb["flag"], d_amb["reason"]), ("review", "AMBIGUOUS_DATE"))

    def test_09_cross_source_decimal_and_order_independent_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, o1, o2 = t / "in", t / "o1", t / "o2"
            inp.mkdir()
            (inp / "a.csv").write_text("id,v\n001,1.25\n001,\n", encoding="utf-8")
            (inp / "b.csv").write_text('id,v\n002,"2,50"\n', encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "a.csv", "encoding": "utf-8", "sep": ",", "skip": 0, "decimal": "."},
                                          {"path": "b.csv", "encoding": "utf-8", "sep": ",", "skip": 0, "decimal": ","}],
                "key": ["id"], "keep": ["id"], "dedupe": {"rule": "D1", "tie_breaker": "most_complete"},
                "fields": {"v": {"source": "v", "rule_id": "V1", "digits": 2}},
            }), encoding="utf-8")
            build(sp, o1, inp)
            (inp / "a.csv").write_text("id,v\n001,\n001,1.25\n", encoding="utf-8")
            build(sp, o2, inp)
            self.assertEqual((o1 / "cleaned.csv").read_text(encoding="utf-8"), (o2 / "cleaned.csv").read_text(encoding="utf-8"))

    def test_10_dynamic_sqlite_and_utf16_multitable(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "u16.tsv").write_bytes("id\tv\nA1\t1.5\n".encode("utf-16"))
            db = sqlite3.connect(inp / "m.sqlite")
            db.execute("CREATE TABLE t1 (id TEXT, v TEXT)")
            db.execute("INSERT INTO t1 VALUES ('B1', '2.5')")
            db.commit()
            db.close()
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "u16.tsv", "encoding": "utf-16", "sep": "\t", "skip": 0},
                                          {"path": "m.sqlite", "table": "t1"}],
                "key": ["id"], "keep": ["id"], "fields": {"v": {"source": "v", "rule_id": "V1", "digits": 2}},
            }), encoding="utf-8")
            build(sp, out, inp)
            self.assertEqual(verify_delivery(inp, out)["exit_code"], 0)

    def test_11_safe_left_join_blocks_many_to_many(self):
        self.assertEqual(safe_left_join([{"id": "A"}], [{"id": "A", "x": 1}], lambda r: r["id"])[0]["x"], 1)
        with self.assertRaises(ValueError):
            safe_left_join([{"id": "A"}], [{"id": "A", "x": 1}, {"id": "A", "x": 2}], lambda r: r["id"])

    def test_12_disk_verify_catches_tampering_and_imputation(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "a.csv").write_text("id,v\n1,ND\n", encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "a.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                "key": ["id"], "keep": ["id"], "fields": {"v": {"source": "v", "rule_id": "V1", "marks": {"ND": "nd"}}},
            }), encoding="utf-8")
            build(sp, out, inp)
            self.assertEqual(verify_delivery(inp, out)["exit_code"], 0)
            cl = out / "change-log.csv"
            cl.write_text(cl.read_text(encoding="utf-8").replace(",ND,,", ",ND,0.0,"), encoding="utf-8")
            self.assertEqual(verify_delivery(inp, out)["exit_code"], 1)


class TestV8NegativeFailurePaths(unittest.TestCase):
    def test_13_path_traversal_and_nonempty_output_leave_no_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "a.csv").write_text("id,v\n1,2.0\n", encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "a.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                "key": ["id"], "keep": ["id"], "fields": {"v": {"source": "v", "rule_id": "V1"}},
                "output_contract": {"cleaned_table": "../escape.csv"},
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                build(sp, out, inp)
            self.assertFalse(out.exists())
            out.mkdir()
            (out / "keep.txt").write_text("ok", encoding="utf-8")
            sp2 = t / "spec2.json"
            sp2.write_text(json.dumps({
                "input": ".", "sources": [{"path": "a.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                "key": ["id"], "keep": ["id"], "fields": {"v": {"source": "v", "rule_id": "V1"}},
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                build(sp2, out, inp)
            self.assertEqual([p.name for p in out.iterdir()], ["keep.txt"])

    def test_14_unresolved_dedupe_retained_as_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "a.csv").write_text("id,rev,v\n001,final,1.0\n001,final,2.0\n", encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "a.csv", "encoding": "utf-8", "sep": ",", "skip": 0}],
                "key": ["id"], "keep": ["id"], "dedupe": {"by": "rev", "priority": ["final", "draft"], "rule": "D1"},
                "fields": {"v": {"source": "v", "rule_id": "V1"}},
            }), encoding="utf-8")
            summary = build(sp, out, inp)
            self.assertEqual((summary["removed_rows"], summary["review_rows"]), (0, 2))

    def test_15_join_excess_rejects_unauthorized_ragged(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "bad.csv").write_text("id,v\n1,3,25\n2,4,50\n", encoding="utf-8")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "bad.csv", "encoding": "utf-8", "sep": ",", "skip": 0, "decimal": ",", "join_excess": {"1": "v"}}],
                "key": ["id"], "keep": ["id"], "fields": {"v": {"source": "v", "rule_id": "V1"}},
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                build(sp, out, inp)
            self.assertFalse(out.exists())

    def test_16_corrupted_encoding_rejected_without_partial_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inp, out = t / "in", t / "out"
            inp.mkdir()
            (inp / "mojibake.csv").write_bytes("id,v\n1,1.0\n".encode("utf-8") + b"\xef\xbf\xbd")
            sp = t / "spec.json"
            sp.write_text(json.dumps({
                "input": ".", "sources": [{"path": "mojibake.csv", "sep": ",", "skip": 0}],
                "key": ["id"], "keep": ["id"], "fields": {"v": {"source": "v", "rule_id": "V1"}},
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                build(sp, out, inp)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
