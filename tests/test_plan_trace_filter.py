#!/usr/bin/env python3
"""Tests for plan_trace_filter.py (stdlib only, run: python3 -m unittest discover -s tests -v)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import plan_trace_filter as ptf

MODULE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "plan_trace_filter.py")

TRACE = [
    {"step_id": "s1", "ts": "2026-12-10T03:30:00Z", "modality": "text",
     "kind": "propose", "ref": None, "note": "Propose: deploy"},
    {"step_id": "s1", "ts": "2026-12-10T03:31:00Z", "modality": "text",
     "kind": "evidence", "ref": "log.txt", "note": "Log attached"},
    {"step_id": "s1", "ts": "2026-12-10T03:32:00Z", "modality": "image",
     "kind": "evidence", "ref": "chart.svg", "note": "Chart after deploy"},
    {"step_id": "s2", "ts": "2026-12-10T04:05:00Z", "modality": "text",
     "kind": "propose", "ref": None, "note": "Propose: send email"},
    {"step_id": "s2", "ts": "2026-12-10T04:06:00Z", "modality": "audio",
     "kind": "approve", "ref": "voice.mp3", "note": "Approved by voice"},
    {"step_id": "s2", "ts": "2026-12-10T04:07:00Z", "modality": "text",
     "kind": "send", "ref": None, "note": "Email sent"},
    {"step_id": "s3", "ts": "2026-12-11T03:30:00Z", "modality": "text",
     "kind": "propose", "ref": None, "note": "Propose: publish"},
    {"step_id": "s3", "ts": "2026-12-11T03:31:00Z", "modality": "text",
     "kind": "approve", "ref": None, "note": "Approved, no changes"},
]


def run_cli(*args):
    return subprocess.run([sys.executable, MODULE] + list(args),
                          capture_output=True, text=True)


def write_trace(tmp, events):
    path = os.path.join(tmp, "trace.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event) + "\n")
    return path


def args(**kwargs):
    ns = ptf.build_parser().parse_args(["trace.jsonl"])
    for key, value in kwargs.items():
        setattr(ns, key, value)
    return ns


class TestFilters(unittest.TestCase):
    def test_no_filter_keeps_everything(self):
        kept, report = ptf.filter_events(TRACE, args())
        self.assertEqual(len(kept), 8)
        self.assertEqual(report, {"total": 8, "kept": 8, "dropped": 0})

    def test_step_filter(self):
        kept, _ = ptf.filter_events(TRACE, args(step=["s2"]))
        self.assertEqual([e["kind"] for e in kept],
                         ["propose", "approve", "send"])

    def test_kind_or(self):
        kept, _ = ptf.filter_events(TRACE, args(kind=["approve", "send"]))
        self.assertEqual(len(kept), 3)
        self.assertTrue(all(e["kind"] in ("approve", "send") for e in kept))

    def test_modality_filter(self):
        kept, _ = ptf.filter_events(TRACE, args(modality=["audio", "image"]))
        self.assertEqual([e["step_id"] for e in kept], ["s1", "s2"])

    def test_day_filter(self):
        kept, _ = ptf.filter_events(TRACE, args(day=["2026-12-11"]))
        self.assertEqual([e["step_id"] for e in kept], ["s3", "s3"])

    def test_since_until_inclusive(self):
        kept, _ = ptf.filter_events(
            TRACE, args(since="2026-12-10T04:06:00Z",
                        until="2026-12-10T04:07:00Z"))
        self.assertEqual([e["kind"] for e in kept], ["approve", "send"])

    def test_since_without_offset_is_utc(self):
        kept, _ = ptf.filter_events(TRACE, args(since="2026-12-11T03:30:00"))
        self.assertEqual(len(kept), 2)

    def test_has_ref_and_no_ref(self):
        kept, _ = ptf.filter_events(TRACE, args(has_ref=True))
        self.assertEqual(len(kept), 3)
        self.assertTrue(all(e["ref"] for e in kept))
        kept, _ = ptf.filter_events(TRACE, args(no_ref=True))
        self.assertEqual(len(kept), 5)
        self.assertTrue(all(not e["ref"] for e in kept))

    def test_filters_combine_with_and(self):
        kept, _ = ptf.filter_events(TRACE, args(step=["s1"], kind=["evidence"]))
        self.assertEqual(len(kept), 2)
        self.assertTrue(all(e["step_id"] == "s1" for e in kept))

    def test_invert(self):
        kept, report = ptf.filter_events(TRACE, args(kind=["propose"], invert=True))
        self.assertEqual(report["kept"], 5)
        self.assertTrue(all(e["kind"] != "propose" for e in kept))

    def test_empty_result_is_valid(self):
        kept, report = ptf.filter_events(TRACE, args(step=["s9"]))
        self.assertEqual(kept, [])
        self.assertEqual(report["kept"], 0)

    def test_input_order_kept(self):
        kept, _ = ptf.filter_events(TRACE, args(kind=["propose"]))
        self.assertEqual([e["step_id"] for e in kept], ["s1", "s2", "s3"])


class TestInvalid(unittest.TestCase):
    def test_bad_day(self):
        with self.assertRaises(ptf.InvalidInput):
            ptf.parse_day("2026-13-40")

    def test_bad_since(self):
        with self.assertRaises(ptf.InvalidInput):
            ptf.filter_events(TRACE, args(since="not-a-time"))

    def test_both_ref_flags(self):
        with self.assertRaises(ptf.InvalidInput):
            ptf.filter_events(TRACE, args(has_ref=True, no_ref=True))

    def test_bad_ts_in_event(self):
        bad = [dict(TRACE[0], ts="yesterday")]
        with self.assertRaises(ptf.InvalidInput):
            ptf.filter_events(bad, args(day=["2026-12-10"]))

    def test_empty_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "empty.jsonl")
            open(path, "w").close()
            with self.assertRaises(ptf.InvalidInput):
                ptf.read_trace(path)

    def test_missing_step_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_trace(tmp, [{"ts": "2026-12-10T03:30:00Z"}])
            with self.assertRaises(ptf.InvalidInput):
                ptf.read_trace(path)


class TestCli(unittest.TestCase):
    def test_stdout_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_trace(tmp, TRACE)
            result = run_cli(path, "--kind", "approve")
            self.assertEqual(result.returncode, 0)
            kept = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual(len(kept), 2)
            self.assertIn("kept 2 of 8 events", result.stderr)

    def test_count_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_trace(tmp, TRACE)
            result = run_cli(path, "--step", "s3", "--count")
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), "2")

    def test_out_file_and_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_trace(tmp, TRACE)
            out = os.path.join(tmp, "filtered.jsonl")
            result = run_cli(path, "--day", "2026-12-11", "--out", out, "--json")
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            report = json.loads(result.stderr)
            self.assertEqual(report, {"total": 8, "kept": 2, "dropped": 6})
            with open(out, encoding="utf-8") as f:
                self.assertEqual(len(f.read().splitlines()), 2)

    def test_invalid_flag_value_exits_3(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_trace(tmp, TRACE)
            result = run_cli(path, "--day", "11-12-2026")
            self.assertEqual(result.returncode, 3)
            self.assertIn("INVALID", result.stderr)

    def test_missing_file_exits_3(self):
        result = run_cli("/no/such/trace.jsonl")
        self.assertEqual(result.returncode, 3)
        self.assertIn("INVALID", result.stderr)


if __name__ == "__main__":
    unittest.main()
