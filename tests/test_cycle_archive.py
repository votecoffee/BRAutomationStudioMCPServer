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
