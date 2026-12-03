from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from br_automation_studio.cycle_archive import cycle_archive_create, cycle_archive_review
from br_automation_studio.native_build import write_json


class CycleArchiveTest(unittest.TestCase):
    def test_archive_rejects_paths_outside_its_root_before_replay(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            outside = root / "Outside.apj"
            outside.write_bytes(b"saved outside the archive")
            archive = root / "archive"
            archive.mkdir()
            cycle = archive / "cycle-request.json"
            execute = Mock()
            for reference in (str(outside), "../Outside.apj"):
                with self.subTest(reference=reference):
                    write_json(cycle, {"operation": "cycle_trace_review", "arguments": {
                        "project": reference, "jobDirectory": "job", "trace": "trace.json",
                        "hmiStatusReport": "status.json", "launchPadProject": "source.lpj",
                        "launchPadReadback": "readback.json",
                    }})
                    report = cycle_archive_review(cycle, execute)
                    self.assertEqual(report["cycleArchiveReview"]["state"], "issues")
                    self.assertIn("Use a path inside the archive", report["diagnostics"][0]["message"])
            execute.assert_not_called()

    def test_archive_accepts_only_a_cycle_review_request(self):
        with TemporaryDirectory() as temporary:
            request = Path(temporary) / "cycle-request.json"
            write_json(request, {"operation": "build_execute", "arguments": {}})
            execute = Mock()
            report = cycle_archive_review(request, execute)
            self.assertIn("Select a saved cycle_trace_review", report["diagnostics"][0]["message"])
            execute.assert_not_called()

    def test_creation_leaves_existing_destination_untouched(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / "archive"
            existing.mkdir()
            original = existing / "archive-request.json"
            original.write_bytes(b"existing receipt")
            execute = Mock()
            report = cycle_archive_create(root / "cycle-request.json", existing, execute)
            self.assertFalse(report["cycleArchiveCreate"]["created"])
            self.assertIn("unused archive directory", report["diagnostics"][0]["message"])
            self.assertEqual(original.read_bytes(), b"existing receipt")
            execute.assert_not_called()

    def test_expected_inventory_rejects_a_byte_change_before_either_replay(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for directory in ("project", "job", "evidence"):
                (root / directory).mkdir()
            for name in ("project/Cell.apj", "evidence/trace.json", "source.lpj", "readback.json",
                         "job/package.zip", "evidence/scan-capture.csv"):
                (root / name).write_bytes(b"fixture\n")
            checked_file = {"bytes": 8, "sha256": sha256(b"fixture\n").hexdigest()}
            write_json(root / "job/plan.json", {"manifest": {}})
            write_json(root / "job/job.json", {"package": dict(checked_file, path="package.zip")})
            write_json(root / "evidence/session.json", {})
            write_json(root / "evidence/status.json", {"result": {"arsimSmoke": {
                "hmi": {"scanCapture": checked_file, "browser": {}},
            }}})
            cycle = root / "cycle-request.json"
            write_json(cycle, {"operation": "cycle_trace_review", "arguments": {
                "project": "project/Cell.apj", "jobDirectory": "job", "trace": "evidence/trace.json",
                "hmiStatusReport": "evidence/status.json", "launchPadProject": "source.lpj",
                "launchPadReadback": "readback.json",
            }})
            matched = {"state": "matched"}
            replay = Mock(return_value={"status": "complete", "result": {
                "diagnostics": [], "cycleTraceReview": matched, "cycleHmiReview": matched,
                "heldStatusScanReview": matched,
            }})
            baseline = cycle_archive_review(cycle, replay)["cycleArchiveReview"]["inventorySha256"]
            self.assertEqual(replay.call_count, 2)
            good = cycle_archive_review(cycle, replay, expected_inventory_sha256=baseline)
            self.assertEqual(good["cycleArchiveReview"]["inventoryExpectation"]["state"], "matched")
            replay.reset_mock()

            cycle.write_bytes(cycle.read_bytes() + b"\n")
            report = cycle_archive_review(cycle, replay, expected_inventory_sha256=baseline)
            self.assertEqual(report["diagnostics"][0]["code"], "cycle_archive_inventory_mismatch")
            self.assertEqual(report["cycleArchiveReview"]["inventoryExpectation"]["state"], "mismatched")
            self.assertEqual(report["cycleArchiveReview"]["replays"], {})
            replay.assert_not_called()
