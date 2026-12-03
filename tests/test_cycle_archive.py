from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from br_automation_studio.cycle_archive import cycle_archive_create, cycle_archive_review
from br_automation_studio.json_io import read_json
from br_automation_studio.native_build import identity, write_json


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
            cycle, replay = replay_fixture(root)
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

    def test_baseline_identifies_added_and_changed_replay_inputs(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            cycle, replay = replay_fixture(root)
            baseline = write_baseline(cycle, replay)
            cycle.write_bytes(cycle.read_bytes() + b"\n")
            (root / "project/added.st").write_bytes(b"fixture")
            (root / "unrelated.txt").write_bytes(b"outside the replay inventory")

            report = cycle_archive_review(cycle, replay, expected_inventory_file=baseline.name)

            result = report["cycleArchiveReview"]
            self.assertEqual(result["inventoryDifference"], {
                "added": ["project/added.st"], "missing": [], "changed": [cycle.name],
            })
            self.assertEqual(result["replays"], {})
            self.assertEqual(report["diagnostics"][0]["code"], "cycle_archive_inventory_mismatch")
            replay.assert_not_called()

    def test_archived_recipe_is_matched_to_the_file_read_by_cycle_replay(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            cycle, replay = replay_fixture(root)
            path = root / "evidence/recipe-readback.json"
            write_json(path, {"recipeName": "FixedLoop"})
            digest = sha256(path.read_bytes()).hexdigest()
            request = read_json(cycle, 4096)
            request["arguments"].update(recipeReadback=path.relative_to(root).as_posix(),
                                        verifyRecipeDuringInspection=True, verifyRecipeFromResult=True,
                                        verifyRecipeAtRelease=True, verifyRecipeAtNextHold=True,
                                        verifyRecipeThroughTransfer=True, verifyRecipeThroughHold=True)
            write_json(cycle, request)
            recipe = {"state": "matched", "source": "synthetic", "recipeName": "FixedLoop",
                      "inspectionStation": "Load", "productLabel": "Test",
                      "receipt": {"path": str(path), "sha256": digest}}
            replay.return_value["result"]["stationReview"] = {"recipeReadback": recipe}
            inspection_recipe = {"state": "matched", "firstScan": 10, "lastScan": 11, "checkedScans": 2,
                                 "requestId": 12, "shuttleId": 3, "recipeReadbackSha256": digest}
            accepted_recipe = {"state": "matched", "firstScan": 11, "lastScan": 12, "checkedScans": 2,
                               "requestId": 12, "shuttleId": 3, "recipeReadbackSha256": digest}
            witness = {"state": "matched", "releaseScan": 12, "recipeReadbackSha256": digest}
            hold = {"state": "matched", "nextHoldScan": 18, "requestId": 13, "recipeReadbackSha256": digest}
            transfer = {"state": "matched", "firstScan": 12, "lastScan": 18, "checkedScans": 7,
                        "recipeReadbackSha256": digest}
            held_recipe = {"state": "matched", "firstScan": 18, "lastScan": 20, "checkedScans": 3,
                           "recipeReadbackSha256": digest}
            replay.return_value["result"]["cycleTraceReview"] = {
                "state": "matched", "inspectionRecipeReview": inspection_recipe, "resultRecipeReview": accepted_recipe,
                "releaseRecipeReview": witness, "nextHoldRecipeReview": hold,
                "outbound": {"firstScan": 9, "firstInspectionBusyScan": 10, "acceptedResultScan": 11,
                             "releaseScans": [12], "requestId": 12, "shuttleId": 3},
                "holdRecipeReview": held_recipe, "transferRecipeReview": transfer,
                "scanTiming": {"intervals": {"releaseToNextHold": {"startScan": 12, "endScan": 18, "elapsedScans": 6}}},
            }
            replay.return_value["result"]["heldStatusScanReview"] = {
                "state": "matched", "window": {"firstScan": 18, "lastScan": 20, "rows": 3},
            }
            baseline = write_baseline(cycle, replay)
            report = cycle_archive_review(cycle, replay, expected_inventory_file=baseline.name)["cycleArchiveReview"]
            self.assertEqual(report["state"], "matched")
            self.assertEqual(report["recipeReadback"]["receipt"]["sha256"], digest)
            self.assertEqual(report["inspectionRecipeReview"], inspection_recipe)
            self.assertEqual(report["resultRecipeReview"], accepted_recipe)
            self.assertEqual(report["releaseRecipeReview"], witness)
            self.assertEqual(report["nextHoldRecipeReview"], hold)
            self.assertEqual(report["holdRecipeReview"], held_recipe)
            self.assertEqual(report["transferRecipeReview"], transfer)
            self.assertEqual(replay.call_args_list[0].args[0]["arguments"]["recipeReadback"], "evidence/recipe-readback.json")
            self.assertNotIn("recipeReadback", replay.call_args_list[1].args[0]["arguments"])

            inspection_recipe["firstScan"] = 9
            failed = cycle_archive_review(cycle, replay)
            self.assertEqual(failed["cycleArchiveReview"]["state"], "issues")
            self.assertIn("witnessed inspection start through the accepted result", failed["diagnostics"][-1]["message"])
            inspection_recipe["firstScan"] = 10

            accepted_recipe["requestId"] = 13
            failed = cycle_archive_review(cycle, replay)
            self.assertEqual(failed["cycleArchiveReview"]["state"], "issues")
            self.assertIn("accepted result through Release for the inspected request", failed["diagnostics"][-1]["message"])
            accepted_recipe["requestId"] = 12

            transfer["checkedScans"] = 6
            failed = cycle_archive_review(cycle, replay)
            self.assertEqual(failed["cycleArchiveReview"]["state"], "issues")
            self.assertIn("must cover Release through the first held-status scan", failed["diagnostics"][-1]["message"])
            transfer["checkedScans"] = 7

            recipe["receipt"]["sha256"] = "0" * 64
            failed = cycle_archive_review(cycle, replay)
            self.assertEqual(failed["cycleArchiveReview"]["state"], "issues")
            self.assertIn("replayed recipe readback differs", failed["diagnostics"][-1]["message"])
            replay.reset_mock()

            path.write_bytes(path.read_bytes() + b"\n")
            failed = cycle_archive_review(cycle, replay, expected_inventory_file=baseline.name)
            self.assertEqual(failed["cycleArchiveReview"]["inventoryDifference"]["changed"],
                             ["evidence/recipe-readback.json"])
            replay.assert_not_called()

    def test_baseline_reports_exact_missing_and_damaged_files_after_incomplete_collection(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            cycle, replay = replay_fixture(root)
            baseline = write_baseline(cycle, replay)
            (root / "project/Cell.apj").unlink()
            (root / "evidence/scan-capture.csv").write_bytes(b"changed")

            report = cycle_archive_review(cycle, replay, expected_inventory_file=baseline.name)

            result = report["cycleArchiveReview"]
            self.assertEqual(result["inventoryDifference"], {
                "missing": ["project/Cell.apj"], "changed": ["evidence/scan-capture.csv"], "unreadable": [],
            })
            self.assertEqual(result["replays"], {})
            self.assertEqual(result["inventoryExpectation"]["state"], "mismatched")
            self.assertIsNone(result["inventoryExpectation"]["observedSha256"])
            self.assertEqual([item["code"] for item in report["diagnostics"]],
                             ["cycle_archive_inventory_mismatch", "cycle_archive_input"])
            replay.assert_not_called()

    def test_baseline_must_match_its_pinned_digest_and_use_internal_paths(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            cycle, replay = replay_fixture(root)
            baseline = write_baseline(cycle, replay)
            report = cycle_archive_review(cycle, replay, expected_inventory_file=baseline.name,
                                          expected_inventory_sha256="0" * 64)
            self.assertIn("differs from expectedInventorySha256", report["diagnostics"][0]["message"])
            row = {"path": "../outside.json", "sha256": "0" * 64, "bytes": 0}
            write_json(baseline, {"schemaVersion": 1, "inventorySha256": identity([row]), "files": [row]})
            report = cycle_archive_review(cycle, replay, expected_inventory_file=baseline.name)
            self.assertIn("Invalid archive inventory entry", report["diagnostics"][0]["message"])
            replay.assert_not_called()


def replay_fixture(root):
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
    return cycle, replay


def write_baseline(cycle, replay):
    baseline = cycle.parent / "archive-inventory.json"
    result = cycle_archive_review(cycle, replay)["cycleArchiveReview"]
    write_json(baseline, {"schemaVersion": 1, "inventorySha256": result["inventorySha256"], "files": result["files"]})
    replay.reset_mock()
    return baseline
