from copy import deepcopy
import csv
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from br_automation_studio.cycle_capture import (
    FIELDS, HOLD_HMI, HOLD_RECIPE_COLUMNS, RECIPE_COLUMNS, RETURN_RECIPE_COLUMNS, materialize_cycle,
)
from br_automation_studio.cycle_trace import (
    bind_cycle_build, check_adjacent_scan, check_cycle, check_hold_recipe, check_inspection_recipe,
    check_next_hold_recipe, check_position_time_handoff,
    check_release_recipe, check_release_total, check_result_recipe, check_return_positions, check_transfer_recipe,
    recipe_continuity_summary,
)
from br_automation_studio.station_trace import ARRIVAL, FLAGS, MONITOR_CHECKPOINTS, POSITION_TIME, SCAN_TIME, TraceIssue


class CycleTraceTest(unittest.TestCase):
    def setUp(self):
        self.outbound = ["Inspect", "Bridge", "Outfeed"]
        self.inbound = ["Outfeed", "North", "South", "Inspect"]
        self.identity = {"sourceStation": "Inspect", "destinationStation": "Outfeed", "managerId": "Traffic",
                         "launchPadSha256": "a" * 64, "rucSha256": "b" * 64}
        request = {"requestId": 12, "shuttleId": 3}
        before = [
            self.inspection_scan(10, inspectionBusy=True),
            self.inspection_scan(11, inspectionResult=dict(request, acknowledged=True, approved=True)),
            self.inspection_scan(12, release=True),
            self.inspection_scan(13, release=True, detections=[self.arrival(21, "Outfeed")]),
            self.inspection_scan(14, release=True, releaseDone=True, selectedShuttleId=None),
            self.inspection_scan(15, selectedShuttleId=None),
        ]
        returned = [
            self.return_scan(15, 3),
            self.return_scan(16, None),
            self.return_scan(17, None, detections=[self.arrival(71, "Inspect")]),
        ]
        self.trace = {"schemaVersion": 1,
                      "inspectionLeg": {"schemaVersion": 1, "captureKind": "synthetic", **self.identity, **request,
                                        "monitorSequenceBeforeRelease": 20, "scans": before},
                      "returnLeg": {"sourceStation": "Outfeed", "destinationStation": "Inspect",
                                    "monitorSequenceAtStart": 70, "scans": returned},
                      "nextHold": {"scan": 18, "station": "Inspect", "requestId": 13, "shuttleId": 3,
                                   "held": True, "release": False, "resultAccepted": False}}

    def inspection_scan(self, scan, **changes):
        flags = dict.fromkeys(FLAGS, False)
        flags.update(routePermitted=True, stationClear=True, monitorHealthy=True)
        return {**flags, "scan": scan, "requestId": 12, "selectedShuttleId": 3, **changes}

    def return_scan(self, scan, shuttle, **changes):
        return {"scan": scan, "occupyingShuttleId": shuttle, "sourceHealthy": True, "monitorHealthy": True, **changes}

    def arrival(self, sequence, station):
        return {"sequence": sequence, "station": station, "shuttleId": 3, "event": ARRIVAL}

    def run_cycle(self, trace):
        result = {}
        check_cycle(trace, self.identity, self.outbound, self.inbound, result)
        return result

    def test_both_observation_orders_can_establish_return(self):
        first = self.run_cycle(self.trace)
        self.assertEqual(first["phase"], "complete")
        self.assertEqual(first["outbound"]["releaseScans"], [12])
        self.assertEqual(first["returnLeg"]["path"], self.inbound)
        self.assertEqual(first["returnLeg"]["sourceClearScan"], 16)
        self.assertEqual(first["returnLeg"]["arrival"]["scan"], 17)
        self.assertFalse(first["returnLeg"]["arrivalObservedBeforeSourceClear"])
        self.assertEqual(first["nextHold"]["requestId"], 13)

        self.trace["returnLeg"]["scans"][1:3] = [
            self.return_scan(16, 3, detections=[self.arrival(71, "Inspect")]),
            self.return_scan(17, None),
        ]
        second = self.run_cycle(self.trace)
        self.assertTrue(second["returnLeg"]["arrivalObservedBeforeSourceClear"])

    def test_cycle_scan_intervals_use_observed_boundaries_and_an_inclusive_limit(self):
        self.trace["returnLeg"]["scans"][:0] = [self.return_scan(13, 3), self.return_scan(14, 3)]
        cycle = {}
        check_cycle(self.trace, self.identity, self.outbound, self.inbound, cycle, max_release_to_next_hold_scans=6)
        timing = cycle["scanTiming"]
        self.assertEqual(timing["releaseToNextHoldLimit"], {"state": "matched", "maximumScans": 6})
        self.assertEqual(timing["intervals"], {
            name: {"startScan": start, "endScan": end, "elapsedScans": end - start}
            for name, start, end in (
                ("resultToRelease", 11, 12), ("releaseToDone", 12, 14), ("releaseToOutboundArrival", 12, 13),
                ("outboundArrivalToReturnOccupancy", 13, 13), ("returnOccupancyToClear", 13, 16),
                ("returnOccupancyToArrival", 13, 17), ("returnArrivalToNextHold", 17, 18), ("releaseToNextHold", 12, 18),
            )
        })
        rejected = {}
        with self.assertRaises(TraceIssue) as caught:
            check_cycle(self.trace, self.identity, self.outbound, self.inbound, rejected, max_release_to_next_hold_scans=5)
        self.assertEqual(caught.exception.code, "cycle_trace_scan_limit")
        self.assertEqual(rejected["phase"], "scan_timing")
        self.assertEqual(rejected["nextHold"], cycle["nextHold"])
        self.assertEqual(rejected["scanTiming"]["intervals"], timing["intervals"])

    def test_cycle_intervals_require_one_increasing_clock_across_overlapping_legs(self):
        outward = self.trace["inspectionLeg"]["scans"]
        returned = self.trace["returnLeg"]["scans"]
        for row in (*outward, *returned, self.trace["nextHold"]):
            row[SCAN_TIME] = row["scan"] ** 2 * 100
        result = {}
        check_cycle(self.trace, self.identity, self.outbound, self.inbound, result, verify_scan_clock=True)
        timing = result["scanTiming"]
        self.assertEqual(timing["clock"], {"state": "matched", "firstScan": 10, "lastScan": 18, "checkedScans": 9})
        self.assertEqual(timing["intervals"]["releaseToNextHold"], {
            "startScan": 12, "endScan": 18, "elapsedScans": 6,
            "startTimeMicroseconds": 14400, "endTimeMicroseconds": 32400, "elapsedMicroseconds": 18000,
        })
        for max_scans, max_time, diagnostic in (
            (6, 18000, None),
            (6, 17999, "cycle_trace_elapsed_limit"),
            (5, 18000, "cycle_trace_scan_limit"),
            (5, 17999, "cycle_trace_scan_limit"),
        ):
            with self.subTest(max_scans=max_scans, max_time=max_time):
                checked = {}
                options = {"verify_scan_clock": True, "max_release_to_next_hold_scans": max_scans,
                           "max_release_to_next_hold_us": max_time}
                if diagnostic:
                    with self.assertRaises(TraceIssue) as caught:
                        check_cycle(self.trace, self.identity, self.outbound, self.inbound, checked, **options)
                    self.assertEqual(caught.exception.code, diagnostic)
                    self.assertEqual(checked["phase"], "scan_timing")
                else:
                    check_cycle(self.trace, self.identity, self.outbound, self.inbound, checked, **options)
                bounds = checked["scanTiming"]
                self.assertEqual(bounds["intervals"], timing["intervals"])
                self.assertEqual(bounds["releaseToNextHoldLimit"]["state"], "matched" if max_scans == 6 else "issues")
                self.assertEqual(bounds["releaseToNextHoldTimeLimit"], {
                    "maximumMicroseconds": max_time, "state": "matched" if max_time == 18000 else "issues",
                })
        for row, time, code, severity in (
            (returned[0], 22501, "cycle_trace_scan_time_overlap", "error"),
            (returned[1], 22500, "cycle_trace_scan_time_order", "error"),
            (returned[2], "bad", "cycle_trace_scan_time_invalid", "error"),
            (outward[0], None, "cycle_trace_scan_time_missing", "warning"),
        ):
            with self.subTest(code=code):
                original = row.pop(SCAN_TIME)
                if time is not None:
                    row[SCAN_TIME] = time
                try:
                    rejected = {}
                    with self.assertRaises(TraceIssue) as caught:
                        check_cycle(self.trace, self.identity, self.outbound, self.inbound, rejected,
                                    verify_scan_clock=True, max_release_to_next_hold_us=18000)
                    self.assertEqual((caught.exception.code, caught.exception.severity), (code, severity))
                    self.assertEqual(rejected["phase"], "scan_clock")
                    interval = rejected["scanTiming"]["intervals"]["releaseToNextHold"]
                    self.assertEqual(interval, {"startScan": 12, "endScan": 18, "elapsedScans": 6})
                    self.assertNotIn("releaseToNextHoldTimeLimit", rejected["scanTiming"])
                finally:
                    row[SCAN_TIME] = original

    def test_derive_omitted_build_hashes_only_from_matching_pinned_inputs(self):
        proof = {"sourceSha256": self.identity["launchPadSha256"], "readbackSha256": "c" * 64}
        files = {"project": {"sha256": proof["sourceSha256"]}, "readback": {"sha256": proof["readbackSha256"]}}
        pinned = {"manager": "Traffic", "state": "matched", "files": files}
        report = {"routeReview": {"launchPad": proof},
                  "rucReview": {"launchPadRoute": pinned, "jobId": "job", "planSha256": "d" * 64}}
        for missing in (("launchPadSha256",), ("rucSha256",), ("launchPadSha256", "rucSha256")):
            with self.subTest(missing=missing):
                trace = deepcopy(self.trace)
                for key in missing:
                    trace["inspectionLeg"].pop(key)
                result = {}
                bound = bind_cycle_build(trace, report, self.identity, missing, result)
                self.assertEqual(bound, self.trace)
                self.assertTrue(all(key not in trace["inspectionLeg"] for key in missing))
                self.assertEqual(result["buildBinding"]["derivedFields"], [f"inspectionLeg.{key}" for key in missing])
                self.assertEqual(result["buildBinding"]["planSha256"], "d" * 64)
                self.assertEqual(self.run_cycle(bound)["phase"], "complete")
        trace["inspectionLeg"]["rucSha256"] = None
        bound = bind_cycle_build(trace, report, self.identity, ("launchPadSha256",), {})
        with self.assertRaises(TraceIssue) as caught:
            self.run_cycle(bound)
        self.assertEqual(caught.exception.code, "station_trace_identity")
        for change in ({"state": "inputs_verified"}, {"manager": "Other"}, {
            "files": files | {"readback": {"sha256": "e" * 64}},
        }):
            with self.subTest(change=change):
                report["rucReview"]["launchPadRoute"] = pinned | change
                with self.assertRaises(TraceIssue) as caught:
                    bind_cycle_build(trace, report, self.identity, ("launchPadSha256",), {})
                self.assertEqual(caught.exception.code, "cycle_trace_build_binding")

    def test_adjacent_scan_requires_a_regular_file_at_the_retained_name(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "scan-capture.csv"
            (root / "cycle.csv").write_bytes(b"scan\n1\n")
            with self.assertRaises(TraceIssue) as missing:
                check_adjacent_scan(path)
            self.assertEqual(missing.exception.code, "cycle_hmi_scan_capture_missing")
            path.mkdir()
            with self.assertRaises(TraceIssue) as mismatch:
                check_adjacent_scan(path)
            self.assertEqual(mismatch.exception.code, "cycle_hmi_scan_capture_mismatch")
            path.rmdir()
            path.write_bytes(b"scan\n1\n")
            check_adjacent_scan(path)

    def test_position_time_handoff_needs_equality_on_shared_scan_and_progress_on_later_scan(self):
        outbound = {"sampledSpeedReview": {"lastSampleScan": 13, "lastSampleTimeMicroseconds": 3000}}
        for scan, time, matches in (
            (13, 3000, True), (13, 3001, False), (13, 2999, False),
            (15, 4000, True), (15, 3000, False), (15, 1000, False),
        ):
            with self.subTest(scan=scan, time=time):
                returned = {"sampledSpeedReview": {"firstSampleScan": scan, "firstSampleTimeMicroseconds": time}}
                cycle = {"outbound": outbound, "returnLeg": returned}
                if matches:
                    check_position_time_handoff(cycle)
                else:
                    with self.assertRaises(TraceIssue) as caught:
                        check_position_time_handoff(cycle)
                    self.assertEqual(caught.exception.code, "cycle_trace_position_time_handoff")
                handoff = cycle["positionTimeHandoff"]
                self.assertEqual(handoff["state"], "matched" if matches else "issues")
                self.assertEqual(handoff["elapsedMicroseconds"], time - 3000)

    def test_return_needs_correct_station_shuttle_and_continuity(self):
        for row, changes, code, severity in (
            (0, {"scan": 12}, "cycle_trace_return_order", "error"),
            (0, {"scan": 18}, "cycle_trace_gap", "warning"),
            (0, {"occupyingShuttleId": None}, "cycle_trace_initial_occupancy", "warning"),
            (1, {"occupyingShuttleId": 9}, "cycle_trace_return_shuttle", "error"),
            (1, {"sourceHealthy": False}, "cycle_trace_monitor_unverified", "warning"),
            (2, {"detections": [self.arrival(70, "Inspect")]}, "cycle_trace_return_incomplete", "warning"),
            (2, {"detections": [dict(self.arrival(71, "Inspect"), shuttleId=7)]},
             "cycle_trace_return_incomplete", "warning"),
            (2, {"detections": [self.arrival(71, "Elsewhere")]}, "cycle_trace_return_incomplete", "warning"),
        ):
            with self.subTest(row=row, changes=changes):
                trace = deepcopy(self.trace)
                trace["returnLeg"]["scans"][row].update(changes)
                with self.assertRaises(TraceIssue) as caught:
                    self.run_cycle(trace)
                self.assertEqual((caught.exception.code, caught.exception.severity), (code, severity))

    def test_release_total_increments_at_the_selected_outbound_event(self):
        for event, event_scan in (("release", 12), ("arrival", 13), ("releaseDone", 14)):
            with self.subTest(event=event):
                trace = deepcopy(self.trace)
                for row in (*trace["inspectionLeg"]["scans"], *trace["returnLeg"]["scans"], trace["nextHold"]):
                    row["releaseTotal"] = 3 + int(row["scan"] >= event_scan)
                cycle = self.run_cycle(trace)
                check_release_total(trace, cycle, event)
                self.assertEqual(cycle["releaseTotalReview"], {
                    "state": "matched", "event": event, "eventScan": event_scan,
                    "firstScan": 10, "lastScan": 18, "before": 3, "atHold": 4,
                })
                overlap = trace["returnLeg"]["scans"][0]
                overlap["releaseTotal"] = 5
                with self.assertRaises(TraceIssue) as mismatch:
                    check_release_total(trace, cycle, event)
                self.assertEqual(mismatch.exception.code, "cycle_trace_release_total_mismatch")
                self.assertEqual(cycle["releaseTotalReview"]["mismatch"], {"scan": 15, "expected": 4, "observed": 5})
                del overlap["releaseTotal"]
                with self.assertRaises(TraceIssue) as missing:
                    check_release_total(trace, cycle, event)
                self.assertEqual((missing.exception.code, missing.exception.severity),
                                 ("cycle_trace_release_total_missing", "warning"))

    def test_next_hold_is_a_new_pending_request_covered_by_the_capture(self):
        for changes, code, severity in (
            ({"scan": 16}, "cycle_trace_hold_order", "error"),
            ({"scan": 19}, "cycle_trace_gap", "warning"),
            ({"requestId": 12}, "cycle_trace_hold_identity", "error"),
            ({"shuttleId": 7}, "cycle_trace_hold_identity", "error"),
            ({"release": True}, "cycle_trace_hold_state", "error"),
            ({"resultAccepted": True}, "cycle_trace_hold_state", "error"),
        ):
            with self.subTest(changes=changes):
                trace = deepcopy(self.trace)
                trace["nextHold"].update(changes)
                with self.assertRaises(TraceIssue) as caught:
                    self.run_cycle(trace)
                self.assertEqual((caught.exception.code, caught.exception.severity), (code, severity))
        del self.trace["nextHold"]
        with self.assertRaises(TraceIssue) as caught:
            self.run_cycle(self.trace)
        self.assertEqual(caught.exception.code, "cycle_trace_hold_missing")

    def test_return_positions_include_the_next_hold_and_require_a_fresh_sample(self):
        compiled = {"Outfeed": {"xyMetres": ["0.3", "0.40"], "path": "Objects.br"},
                    "Inspect": {"xyMetres": ["0.1", "0.20"], "path": "Objects.br"}}
        pinned = {"manager": "Traffic", "files": {"project": {"sha256": "a" * 64}, "readback": {"sha256": "c" * 64}},
                  "positions": {"state": "matched", "compiled": compiled},
                  "assemblyIo": {"state": "matched", "planned": {"requiredReadAxes": ["X", "Y"]}}}
        report = {"routeReview": {"launchPad": {"sourceSha256": "a" * 64, "readbackSha256": "c" * 64}},
                  "rucReview": {"launchPadRoute": pinned}}
        rows = self.trace["returnLeg"]["scans"]
        for row, station in ((rows[0], "Outfeed"), (rows[-1], "Inspect"), (self.trace["nextHold"], "Inspect")):
            x, y = compiled[station]["xyMetres"]
            row.update(positionSampleScan=row["scan"], positionShuttleId=3, positionValid=True, positionXM=x, positionYM=y)
        cycle = self.run_cycle(self.trace)
        check_return_positions(report, self.trace, 0, cycle)
        positions = cycle["returnPositionReview"]
        self.assertEqual(positions["state"], "matched")
        self.assertEqual({name: row["scan"] for name, row in positions["samples"].items()},
                         {"sourceOccupancy": 15, "returnArrival": 17, "nextHold": 18})

        hold = self.trace["nextHold"]
        for row, age in ((rows[0], 1), (rows[-1], 2), (hold, 5)):
            record_time = row["scan"] * 100
            row.update({SCAN_TIME: record_time, POSITION_TIME: record_time - age})
        check_return_positions(report, self.trace, 0, cycle, max_position_sample_age_us=5)
        self.assertEqual(positions["positionAge"]["checkedSamples"], 3)
        self.assertEqual(positions["positionAge"]["oldestSample"]["scan"], 18)
        self.assertEqual(positions["samples"]["nextHold"]["positionAge"]["ageMicroseconds"], 5)
        with self.assertRaises(TraceIssue) as old:
            check_return_positions(report, self.trace, 0, cycle, max_position_sample_age_us=4)
        self.assertEqual(old.exception.code, "station_trace_position_age_exceeded")
        self.assertEqual(positions["samples"]["nextHold"]["state"], "incomplete")
        del hold[POSITION_TIME]
        with self.assertRaises(TraceIssue) as missing:
            check_return_positions(report, self.trace, 0, cycle, max_position_sample_age_us=5)
        self.assertEqual(missing.exception.code, "station_trace_position_time_missing")
        self.assertEqual(positions["samples"]["nextHold"]["state"], "incomplete")

        hold["positionSampleScan"] = 17
        with self.assertRaises(TraceIssue) as caught:
            check_return_positions(report, self.trace, 0, cycle)
        self.assertEqual((caught.exception.code, caught.exception.severity), ("station_trace_position_stale", "warning"))
        self.assertEqual(cycle["nextHold"]["requestId"], 13)

    def test_return_fault_takes_priority_over_state_and_arrival(self):
        self.trace["returnLeg"]["scans"][2].update(error=True, statusId=-30007, monitorHealthy=False)
        result = {}
        with self.assertRaises(TraceIssue) as caught:
            check_cycle(self.trace, self.identity, self.outbound, self.inbound, result)
        self.assertEqual(caught.exception.code, "cycle_trace_return_fault")
        self.assertEqual(result["returnLeg"]["firstFault"], {"scan": 17, "statusId": -30007})
        self.assertIsNone(result["returnLeg"]["arrival"])


    def scan_csv(self):
        trace = deepcopy(self.trace)
        columns = sorted(FIELDS | set(HOLD_HMI))
        scans = {scan: dict.fromkeys(columns, "") | {"scan": scan} for scan in range(10, 19)}
        for leg, name in (("inspectionLeg", "inspection"), ("returnLeg", "return")):
            for row in trace[leg].pop("scans"):
                cells = scans[row["scan"]]
                detection, = row.get("detections") or [{"sequence": 0}]
                cells.update({f"{name}.detection.{key}": value for key, value in detection.items()})
                cells.update({f"{name}.{key}": 0 if value is None else value for key, value in row.items()
                              if key not in ("scan", "detections", "inspectionResult")})
                if name == "inspection":
                    reply = row.get("inspectionResult")
                    cells["inspection.resultPresent"] = bool(reply)
                    cells.update({f"inspection.result.{key}": value for key, value in (reply or {}).items()})
                else:
                    cells["return.error"] = row.get("error", False)
        hold = trace.pop("nextHold")
        scans[18].update({f"hold.{key}": value for key, value in hold.items() if key != "scan"},
                         **{"hold.phase": 10, "hold.releaseTotal": 1, "hold.heartbeat": 23})
        trace["scanCapture"] = {"inspectionScans": [10, 15], "returnScans": [15, 17], "nextHoldScan": 18}
        return trace, columns, list(scans.values())

    def materialize(self, trace, contents, update_digest=True, *, event_source=None, verify_release_total=False):
        with TemporaryDirectory(dir=os.environ.get("BR_STUDIO_TEST_SCRATCH")) as directory:
            path = Path(directory) / "capture.csv"
            path.write_bytes(contents)
            if update_digest:
                trace["scanCapture"]["sha256"] = sha256(contents).hexdigest()
            capture = {}
            result = materialize_cycle(trace, path, capture, read_project_events=event_source,
                                       verify_release_total=verify_release_total)
            self.assertEqual(capture["sha256"], sha256(contents).hexdigest())
            return result, capture

    def test_recipe_observations_match_the_exact_release_and_next_hold_scans(self):
        capture, columns, rows = self.scan_csv()
        recipe = {"recipeName": "Inspection, vertical", "productLabel": "0007", "receipt": {"sha256": "e" * 64}}
        expected = {"sampleScan": 12, "shuttleId": 3, "active": True, "name": recipe["recipeName"],
                    "productLabel": recipe["productLabel"]}
        headers = {role: f"Recipe {field}" for role, field in zip(RECIPE_COLUMNS, expected)}
        hold_headers = dict(zip(HOLD_RECIPE_COLUMNS, headers.values()))
        mapping = headers | hold_headers
        capture["scanCapture"]["columns"] = mapping
        buffer = StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=[*columns, *headers.values()])
        writer.writeheader()
        for row in rows:
            observed = expected | {"sampleScan": row["scan"]}
            sample = dict(zip(headers.values(), observed.values())) if row["scan"] in (12, 18) else {}
            writer.writerow(row | sample)
        raw = buffer.getvalue().encode("utf-8")
        capture["scanCapture"]["sha256"] = sha256(raw).hexdigest()
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "recipe.csv"
            path.write_bytes(raw)
            summary = {}
            trace = materialize_cycle(capture, path, summary, verify_recipe_at_release=True,
                                      verify_recipe_at_next_hold=True)

        cycle = self.run_cycle(trace)
        check_release_recipe(trace["inspectionLeg"], recipe, cycle)
        self.assertEqual(cycle["releaseRecipeReview"]["observed"], expected)
        self.assertEqual(cycle["releaseRecipeReview"]["state"], "matched")
        self.assertEqual(summary["recipeObservationColumns"], mapping)
        check_next_hold_recipe(trace["nextHold"], recipe, cycle)
        hold = cycle["nextHoldRecipeReview"]
        self.assertEqual((hold["state"], hold["nextHoldScan"], hold["requestId"]), ("matched", 18, 13))
        self.assertEqual(hold["observed"], expected | {"sampleScan": 18})
        trace["nextHold"]["recipeObservation"]["sampleScan"] = 12
        with self.assertRaises(TraceIssue) as stale:
            check_next_hold_recipe(trace["nextHold"], recipe, cycle)
        self.assertEqual(stale.exception.code, "cycle_recipe_next_hold_sample_mismatch")
        self.assertEqual(cycle["nextHoldRecipeReview"]["mismatchedFields"], ["sampleScan"])

        scans = trace["inspectionLeg"]["scans"]
        for key, value in (("sampleScan", 11), ("shuttleId", 4), ("active", False), ("productLabel", "7")):
            with self.subTest(field=key):
                scans[2]["recipeObservation"] = expected | {key: value}
                with self.assertRaises(TraceIssue) as failure:
                    check_release_recipe(trace["inspectionLeg"], recipe, cycle)
                self.assertEqual(failure.exception.code, "cycle_recipe_release_sample_mismatch")
                self.assertEqual(cycle["releaseRecipeReview"]["mismatchedFields"], [key])
        scans[1]["recipeObservation"] = scans[2].pop("recipeObservation")
        with self.assertRaises(TraceIssue) as failure:
            check_release_recipe(trace["inspectionLeg"], recipe, cycle)
        self.assertEqual(failure.exception.code, "cycle_recipe_release_sample_missing")
        self.assertEqual(cycle["releaseRecipeReview"]["state"], "incomplete")

    def test_inspection_recipe_requires_a_captured_busy_rise_and_the_matching_result(self):
        capture, columns, rows = self.scan_csv()
        rows[0]["inspection.inspectionBusy"] = False
        rows[1]["inspection.inspectionBusy"] = True
        rows[1]["inspection.result.shuttleId"] = 8
        rows[2].update({
            "inspection.resultPresent": True, "inspection.result.requestId": 12, "inspection.result.shuttleId": 3,
            "inspection.result.acknowledged": True, "inspection.result.approved": True,
        })
        recipe = {"recipeName": "Inspection", "productLabel": "0007", "receipt": {"sha256": "e" * 64}}
        buffer = StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=[*columns, *RECIPE_COLUMNS])
        writer.writeheader()
        for row in rows:
            observation = {}
            if 11 <= row["scan"] <= 12:
                observation = dict(zip(RECIPE_COLUMNS, (row["scan"], 3, True, "Inspection", "0007")))
            writer.writerow(row | observation)
        raw = buffer.getvalue().encode("utf-8")
        capture["scanCapture"]["sha256"] = sha256(raw).hexdigest()
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "inspection.csv"
            path.write_bytes(raw)
            trace = materialize_cycle(capture, path, {}, verify_recipe_during_inspection=True)

        leg = trace["inspectionLeg"]
        view = self.run_cycle(trace)
        check_inspection_recipe(leg, recipe, view)
        review = view["inspectionRecipeReview"]
        self.assertEqual((review["state"], review["firstScan"], review["lastScan"], review["checkedScans"]),
                         ("matched", 11, 12, 2))
        self.assertEqual((review["captureStartScan"], review["requestId"], review["shuttleId"]), (10, 12, 3))

        leg["scans"][1]["recipeObservation"]["sampleScan"] = 10
        with self.assertRaises(TraceIssue) as stale:
            check_inspection_recipe(leg, recipe, view)
        self.assertEqual(stale.exception.code, "cycle_recipe_inspection_sample_mismatch")
        self.assertEqual(view["inspectionRecipeReview"]["failedScan"], 11)

        leg["scans"][0]["inspectionBusy"] = True
        view = self.run_cycle(trace)
        with self.assertRaises(TraceIssue) as initial:
            check_inspection_recipe(leg, recipe, view)
        self.assertEqual(initial.exception.code, "cycle_recipe_inspection_started_before_capture")
        review = view["inspectionRecipeReview"]
        self.assertEqual((review["state"], review["firstObservedBusyScan"], review["firstScan"]),
                         ("incomplete", 10, None))

        leg["scans"][0]["inspectionBusy"] = False
        leg["scans"][1]["inspectionBusy"] = False
        view = self.run_cycle(trace)
        with self.assertRaises(TraceIssue) as no_edge:
            check_inspection_recipe(leg, recipe, view)
        self.assertEqual(no_edge.exception.code, "cycle_recipe_inspection_start_missing")

    def test_result_recipe_starts_at_the_matching_acknowledged_result_and_covers_each_scan_to_release(self):
        capture, columns, rows = self.scan_csv()
        rows[0].update({
            "inspection.resultPresent": True, "inspection.result.requestId": 11, "inspection.result.shuttleId": 3,
            "inspection.result.acknowledged": True, "inspection.result.approved": True,
        })
        rows[2]["inspection.release"] = False
        recipe = {"recipeName": "Inspection", "productLabel": "0007", "receipt": {"sha256": "e" * 64}}
        buffer = StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=[*columns, *RECIPE_COLUMNS])
        writer.writeheader()
        for row in rows:
            observation = {}
            if 11 <= row["scan"] <= 13:
                observation = dict(zip(RECIPE_COLUMNS, (row["scan"], 3, True, "Inspection", "0007")))
            writer.writerow(row | observation)
        contents = buffer.getvalue().encode("utf-8")
        capture["scanCapture"]["sha256"] = sha256(contents).hexdigest()
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "result.csv"
            path.write_bytes(contents)
            trace = materialize_cycle(capture, path, {}, verify_recipe_from_result=True)

        view = self.run_cycle(trace)
        check_result_recipe(trace["inspectionLeg"], recipe, view)
        review = view["resultRecipeReview"]
        self.assertEqual((review["state"], review["firstScan"], review["lastScan"], review["checkedScans"]),
                         ("matched", 11, 13, 3))
        self.assertEqual((review["requestId"], review["shuttleId"]), (12, 3))

        intermediate = trace["inspectionLeg"]["scans"][2]
        intermediate["recipeObservation"]["active"] = False
        with self.assertRaises(TraceIssue) as inactive:
            check_result_recipe(trace["inspectionLeg"], recipe, view)
        self.assertEqual(inactive.exception.code, "cycle_recipe_result_sample_mismatch")
        self.assertEqual(view["resultRecipeReview"]["failedObservation"]["mismatchedFields"], ["active"])
        self.assertEqual((view["resultRecipeReview"]["checkedScans"], view["resultRecipeReview"]["failedScan"]), (1, 12))

        del trace["inspectionLeg"]["scans"][1]["recipeObservation"]
        with self.assertRaises(TraceIssue) as missing:
            check_result_recipe(trace["inspectionLeg"], recipe, view)
        self.assertEqual(missing.exception.code, "cycle_recipe_result_sample_missing")
        self.assertEqual(view["resultRecipeReview"]["failedScan"], 11)

    def test_recipe_continuity_counts_joined_scans_and_requires_hmi_coverage(self):
        identity = {"shuttleId": 3, "name": "Inspection", "productLabel": "0007", "recipeReadbackSha256": "a" * 64}
        cycle = {
            "outbound": {"firstScan": 9, "firstInspectionBusyScan": 10, "acceptedResultScan": 11,
                         "releaseScans": [12], "requestId": 12, "shuttleId": 3},
            "nextHold": {"scan": 18, "requestId": 13, "shuttleId": 3},
            "scanCapture": {"sha256": "b" * 64},
        }
        for key, first, last, request in (
            ("inspectionRecipeReview", 10, 11, 12), ("resultRecipeReview", 11, 12, 12),
            ("transferRecipeReview", 12, 18, 13), ("holdRecipeReview", 18, 20, 13),
        ):
            cycle[key] = {"state": "matched", **identity, "firstScan": first, "lastScan": last,
                          "checkedScans": last - first + 1, "requestId": request}
        hmi = {
            "state": "matched", "sessionId": "example", "sessionReceipt": {"sha256": "c" * 64},
            "scanCapture": {"state": "matched", "sha256": "b" * 64},
            "holdCoverage": {"state": "matched", "lastHoldScan": 20, "lastHoldHeartbeat": 100, "directAfterLast": 100},
        }
        summary = recipe_continuity_summary(cycle, hmi)
        self.assertEqual((summary["firstScan"], summary["lastScan"], summary["checkedScans"]), (10, 20, 11))
        self.assertEqual((summary["inspectionRequestId"], summary["nextHoldRequestId"]), (12, 13))
        self.assertEqual(summary["sessionReceiptSha256"], "c" * 64)

        for key, change in (("firstScan", 13), ("checkedScans", 8), ("productLabel", "7"), ("requestId", 12)):
            with self.subTest(field=key):
                altered = deepcopy(cycle)
                altered["transferRecipeReview"][key] = change
                with self.assertRaisesRegex(ValueError, "recipe windows must match"):
                    recipe_continuity_summary(altered, hmi)
        hmi["holdCoverage"]["directAfterLast"] = 101
        with self.assertRaisesRegex(ValueError, "last direct heartbeat"):
            recipe_continuity_summary(cycle, hmi)

    def test_recipe_transfer_checks_both_legs_and_counts_shared_scans_once(self):
        capture, columns, rows = self.scan_csv()
        recipe = {"recipeName": "Inspection", "productLabel": "0007", "receipt": {"sha256": "e" * 64}}
        expected = {"sampleScan": 12, "shuttleId": 3, "active": True, "name": recipe["recipeName"],
                    "productLabel": recipe["productLabel"]}
        headers = {role: f"Recipe {field}" for role, field in zip(RECIPE_COLUMNS, expected)}
        mapping = headers | dict(zip(RETURN_RECIPE_COLUMNS, headers.values())) | dict(zip(HOLD_RECIPE_COLUMNS, headers.values()))
        capture["scanCapture"]["columns"] = mapping
        buffer = StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=[*columns, *headers.values()])
        writer.writeheader()
        for row in rows:
            sample = dict(zip(headers.values(), (expected | {"sampleScan": row["scan"]}).values()))
            writer.writerow(row | sample)
        contents = buffer.getvalue().encode("utf-8")
        capture["scanCapture"]["sha256"] = sha256(contents).hexdigest()
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "transfer.csv"
            path.write_bytes(contents)
            summary = {}
            trace = materialize_cycle(capture, path, summary, verify_recipe_through_transfer=True)
        self.assertEqual(summary["recipeObservationColumns"], mapping)
        view = self.run_cycle(trace)
        check_transfer_recipe(trace, recipe, view)
        review = view["transferRecipeReview"]
        self.assertEqual((review["state"], review["firstScan"], review["lastScan"], review["checkedScans"]),
                         ("matched", 12, 18, 7))
        self.assertEqual((review["requestId"], review["shuttleId"]), (13, 3))

        overlap = trace["returnLeg"]["scans"][0]
        self.assertEqual(overlap["scan"], trace["inspectionLeg"]["scans"][-1]["scan"])
        overlap["recipeObservation"]["productLabel"] = "7"
        with self.assertRaises(TraceIssue) as mismatch:
            check_transfer_recipe(trace, recipe, view)
        self.assertEqual(mismatch.exception.code, "cycle_recipe_transfer_sample_mismatch")
        review = view["transferRecipeReview"]
        self.assertEqual((review["checkedScans"], review["lastScan"], review["failedScan"]), (3, 14, 15))
        self.assertEqual(review["failedObservation"]["mismatchedFields"], ["productLabel"])

        overlap["recipeObservation"]["productLabel"] = "0007"
        del trace["returnLeg"]["scans"][1]["recipeObservation"]
        with self.assertRaises(TraceIssue) as missing:
            check_transfer_recipe(trace, recipe, view)
        self.assertEqual(missing.exception.code, "cycle_recipe_transfer_sample_missing")
        review = view["transferRecipeReview"]
        self.assertEqual((review["state"], review["checkedScans"], review["failedScan"]), ("incomplete", 4, 16))

    def test_recipe_continuity_checks_each_scan_of_the_extended_hold(self):
        trace = deepcopy(self.trace)
        recipe = {"recipeName": "Inspection", "productLabel": "0007", "receipt": {"sha256": "e" * 64}}
        observation = {"sampleScan": 18, "shuttleId": 3, "active": True,
                       "name": recipe["recipeName"], "productLabel": recipe["productLabel"]}
        first = trace["nextHold"]
        first.update(phase=10, releaseTotal=1, heartbeat=23, recipeObservation=observation)
        held_rows = [first | {"scan": scan, "heartbeat": scan + 5,
                              "recipeObservation": observation | {"sampleScan": scan}} for scan in (19, 20)]
        trace["holdContinuation"] = {"throughScan": 20, "scans": held_rows}
        view = self.run_cycle(trace)
        check_hold_recipe(trace, recipe, view)
        review = view["holdRecipeReview"]
        self.assertEqual((review["state"], review["checkedScans"], review["lastScan"]), ("matched", 3, 20))
        self.assertEqual(review["requestId"], 13)

        held_rows[0]["recipeObservation"]["productLabel"] = "Wrong"
        with self.assertRaises(TraceIssue) as mismatch:
            check_hold_recipe(trace, recipe, view)
        self.assertEqual(mismatch.exception.code, "cycle_recipe_held_sample_mismatch")
        review = view["holdRecipeReview"]
        self.assertEqual((review["checkedScans"], review["lastScan"], review["failedScan"]), (1, 18, 19))
        self.assertEqual(review["failedObservation"]["mismatchedFields"], ["productLabel"])

        held_rows[0]["recipeObservation"]["productLabel"] = "0007"
        del held_rows[1]["recipeObservation"]
        with self.assertRaises(TraceIssue) as missing:
            check_hold_recipe(trace, recipe, view)
        self.assertEqual(missing.exception.code, "cycle_recipe_held_sample_missing")
        self.assertEqual(view["holdRecipeReview"]["state"], "incomplete")
        self.assertEqual(view["holdRecipeReview"]["failedScan"], 20)

    def test_column_mapped_csv_matches_json_cycle_and_keeps_the_hold_samples(self):
        trace, columns, rows = self.scan_csv()
        csv_text = StringIO(newline="")
        headers = ["Task Scan" if column == "scan" else column for column in columns]
        writer = csv.writer(csv_text, delimiter=";", lineterminator="\r\n")
        writer.writerow(headers)
        writer.writerows([row[key] for key in columns] for row in rows)
        trace["scanCapture"].update(delimiter=";", columns={"scan": "Task Scan"})
        csv_bytes = csv_text.getvalue().encode("utf-8-sig")
        normalized, capture = self.materialize(trace, csv_bytes)
        self.assertEqual(capture["records"], 9)
        self.assertEqual(self.run_cycle(normalized), self.run_cycle(self.trace))
        self.assertEqual(normalized["nextHold"]["heartbeat"], 23)
        with self.assertRaises(TraceIssue) as error:
            self.materialize(trace, csv_bytes + b"\r\n", update_digest=False)
        self.assertEqual(error.exception.code, "cycle_capture_hash_mismatch")

    def test_release_total_uses_one_mapped_column_across_the_saved_cycle(self):
        trace, columns, rows = self.scan_csv()
        columns = [column for column in columns if column not in HOLD_HMI]
        columns.append("PLC releases")
        trace["scanCapture"]["columns"] = {"hold.releaseTotal": "PLC releases"}
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(row | {"PLC releases": 3 + int(row["scan"] >= 12)} for row in rows)
        normalized, _ = self.materialize(trace, output.getvalue().encode("utf-8"), verify_release_total=True)
        self.assertEqual(normalized["nextHold"]["releaseTotal"], 4)
        self.assertNotIn("heartbeat", normalized["nextHold"])
        cycle = self.run_cycle(normalized)
        check_release_total(normalized, cycle, "release")
        self.assertEqual(cycle["releaseTotalReview"]["atHold"], 4)

    def test_saved_hold_window_checks_intervening_scans_and_transient_release(self):
        trace, columns, rows = self.scan_csv()
        trace["scanCapture"]["holdThroughScan"] = 20
        rows.extend([rows[-1] | {"scan": 19}, rows[-1] | {"scan": 20, "hold.heartbeat": 25}])
        for control, expected in (("held", None), ("released", "cycle_trace_hold_changed"), ("gap", "cycle_trace_hold_gap"),
                                  ("heartbeat", "cycle_trace_hold_heartbeat")):
            with self.subTest(control=control):
                selected = deepcopy(rows)
                if control == "released":
                    selected[-2]["hold.release"] = True
                elif control == "gap":
                    del selected[-2]
                elif control == "heartbeat":
                    selected[-2]["hold.heartbeat"] = 22
                text = StringIO(newline="")
                writer = csv.DictWriter(text, fieldnames=columns)
                writer.writeheader()
                writer.writerows(selected)
                normalized, capture = self.materialize(trace, text.getvalue().encode("utf-8"))
                self.assertEqual(capture["holdThroughScan"], 20)
                if expected:
                    with self.assertRaises(TraceIssue) as error:
                        self.run_cycle(normalized)
                    self.assertEqual(error.exception.code, expected)
                else:
                    receipt = self.run_cycle(normalized)["holdContinuation"]
                    self.assertEqual((receipt["checkedScans"], receipt["lastScan"], receipt["lastHeartbeat"]), (3, 20, 25))

    def test_capture_scan_order_boundaries_and_intervening_gaps(self):
        for replaced, removed, expected, severity in (
            (11, 12, "cycle_capture_scan_order", "error"),
            (None, 18, "cycle_capture_boundary_missing", "warning"),
            (None, 14, "station_trace_scan_gap", "warning"),
        ):
            with self.subTest(removed=removed, replaced=replaced):
                trace, columns, rows = self.scan_csv()
                if replaced is not None:
                    rows[removed - 10]["scan"] = replaced
                else:
                    del rows[removed - 10]
                output = StringIO(newline="")
                writer = csv.DictWriter(output, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
                with self.assertRaises(TraceIssue) as error:
                    normalized, _ = self.materialize(trace, output.getvalue().encode())
                    self.run_cycle(normalized)
                self.assertEqual((error.exception.code, error.exception.severity), (expected, severity))

    def test_hold_through_last_recorded_scan_needs_a_consecutive_tail(self):
        trace, columns, rows = self.scan_csv()
        trace["scanCapture"]["holdThroughScan"] = "last"
        tail = [rows[-1] | {"scan": 19}, rows[-1] | {"scan": 20, "hold.heartbeat": 25}]
        for selected, expected in (
            (rows, "cycle_capture_hold_end_missing"),
            (rows + tail, None),
            (rows + tail[1:], "cycle_trace_hold_gap"),
            (rows + tail + [tail[-1] | {"scan": 21, "hold.release": True}], "cycle_trace_hold_changed"),
        ):
            with self.subTest(expected=expected):
                output = StringIO(newline="")
                writer = csv.DictWriter(output, fieldnames=columns)
                writer.writeheader()
                writer.writerows(selected)
                raw = output.getvalue().encode("utf-8")
                if expected:
                    with self.assertRaises(TraceIssue) as error:
                        normalized, _ = self.materialize(trace, raw)
                        self.run_cycle(normalized)
                    self.assertEqual(error.exception.code, expected)
                else:
                    normalized, capture = self.materialize(trace, raw)
                    self.assertEqual(capture["holdThroughScan"], 20)
                    self.assertEqual(capture["holdThroughScanSource"], "last_recorded_scan")
                    self.assertEqual(self.run_cycle(normalized)["holdContinuation"]["lastHeartbeat"], 25)

    def test_optional_release_motion_columns_keep_the_original_decimal_text(self):
        trace, columns, rows = self.scan_csv()
        velocity = "inspection.exitVelocityMps"
        acceleration = "inspection.exitAccelerationMps2"
        alias = "Recorded Exit Velocity"
        columns.extend((alias, acceleration))
        trace["scanCapture"]["columns"] = {velocity: alias}
        rows[2].update({alias: "6.000E-1", acceleration: "6.00"})
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
        data = output.getvalue().encode("utf-8-sig")
        normalized, capture = self.materialize(trace, data)
        self.assertEqual(capture["releaseMotionColumns"], {velocity: alias, acceleration: acceleration})
        scans = normalized["inspectionLeg"]["scans"]
        self.assertEqual((scans[2]["exitVelocityMps"], scans[2]["exitAccelerationMps2"]), ("6.000E-1", "6.00"))
        self.assertEqual(scans[0]["exitVelocityMps"], "")
        self.assertEqual(self.run_cycle(normalized)["phase"], "complete")

        trace["scanCapture"]["columns"][acceleration] = alias
        with self.assertRaisesRegex(ValueError, "distinct CSV column"):
            self.materialize(trace, data)

    def test_mapped_position_sample_keeps_its_own_scan_and_shuttle_identity(self):
        trace, columns, rows = self.scan_csv()
        sample = {"positionSampleScan": "11.000", "positionShuttleId": "3.0", "positionValid": "1.0",
                  "positionXM": "6.60000e-1", "positionYM": "0.0600"}
        names = {f"inspection.{name}": f"Observed {name}" for name in sample}
        columns.extend(names.values())
        rows[2].update({column: sample[role.partition(".")[2]] for role, column in names.items()})
        trace["scanCapture"]["columns"] = names
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
        normalized, capture = self.materialize(trace, output.getvalue().encode("utf-8"))
        self.assertEqual(capture["positionColumns"], names)
        release = normalized["inspectionLeg"]["scans"][2]
        self.assertEqual(release["scan"], 12)
        self.assertEqual({name: release[name] for name in sample}, sample | {
            "positionSampleScan": 11, "positionShuttleId": 3, "positionValid": True,
        })

    def test_one_position_stream_can_feed_return_and_hold_without_merging_fields(self):
        trace, columns, rows = self.scan_csv()
        names = {"positionSampleScan": "Position Scan", "positionShuttleId": "Position Shuttle",
                 "positionValid": "Position Valid", "positionXM": "Position X", "positionYM": "Position Y",
                 "positionTimeMicroseconds": "Position time us"}
        mapped = {f"{phase}.{field}": column for phase in ("return", "hold") for field, column in names.items()}
        trace["scanCapture"]["columns"] = mapped
        columns.extend(names.values())
        rows[-2].update({"Position Scan": "17.000", "Position Shuttle": "3", "Position Valid": "1",
                         "Position X": "0.10", "Position Y": "0.20", "Position time us": "1750000.000"})
        rows[-1].update({"Position Scan": "18.000", "Position Shuttle": "3", "Position Valid": "1",
                         "Position X": "0.1000", "Position Y": "0.20", "Position time us": "2000000.000"})
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
        data = output.getvalue().encode("utf-8")
        normalized, capture = self.materialize(trace, data)
        self.assertEqual(capture["positionColumns"], mapped)
        self.assertEqual(normalized["returnLeg"]["scans"][-1]["positionSampleScan"], 17)
        self.assertEqual(normalized["nextHold"]["positionSampleScan"], 18)
        self.assertEqual(normalized["nextHold"]["positionXM"], "0.1000")
        self.assertEqual(normalized["returnLeg"]["scans"][-1]["positionTimeMicroseconds"], 1750000)
        self.assertEqual(normalized["nextHold"]["positionTimeMicroseconds"], 2000000)
        self.assertNotIn("positionXM", normalized["inspectionLeg"]["scans"][0])

        mapped["hold.positionYM"] = "Position X"
        with self.assertRaisesRegex(ValueError, "only for the same position field"):
            self.materialize(trace, data)

    def test_as_chart_needs_aligned_signals_and_preserves_the_sample_count(self):
        trace, columns, rows = self.scan_csv()
        motion = {"inspection.exitVelocityMps": "0.6000", "inspection.exitAccelerationMps2": "6.000"}
        columns.extend(motion)
        for row in rows:
            row.update(dict.fromkeys(motion, ""))
        rows[2].update(motion)
        for key in ("sequence", "station", "shuttleId", "event"):
            columns.append(f"inspection.detection2.{key}")
        for row in rows:
            row.update({f"inspection.detection2.{key}": "" for key in ("station", "shuttleId", "event")},
                       **{"inspection.detection2.sequence": 0})
        prior = self.arrival(20, "Outfeed")
        self.trace["inspectionLeg"]["scans"][3]["detections"].insert(0, prior)
        for key, value in prior.items():
            rows[3][f"inspection.detection2.{key}"] = rows[3][f"inspection.detection.{key}"]
            rows[3][f"inspection.detection.{key}"] = value
        trace["scanCapture"]["detectionSlots"] = {"inspection": 2}
        station_ids = {"Inspect": "1.0000", "Outfeed": "2.0000"}
        event_ids = {ARRIVAL: "3.0000"}
        trace["scanCapture"].update(format="as-chart", stationNames={v: k for k, v in station_ids.items()},
                                    eventNames={v: k for k, v in event_ids.items()})
        meta = ('% TYPE=CHART-DATA-ASCII V=2.0 TITLE="{}" XUNIT="UnitX" YUNIT="UnitY" '
                'FORMULA="DO_NOT_CHANGE_ORIGINAL_DATA" ROWS=9 COLS=2 COLSEP="COMMA" ,\r\n')
        text = "".join(meta.format(name) for name in columns)
        end_of_header = len(text)
        for index, row in enumerate(rows, 1):
            for name in columns:
                raw = row[name]
                if isinstance(raw, int):
                    raw = f"{int(raw)}.0000"
                raw = station_ids.get(raw, event_ids.get(raw, raw))
                text += f"{index}.0100,{raw},"
            text += "\r\n"
        text += "\x00"
        normalized, capture = self.materialize(trace, text.encode())
        self.assertEqual(capture["format"], "as-chart")
        self.assertEqual(self.run_cycle(normalized), self.run_cycle(self.trace))
        self.assertEqual(normalized["nextHold"]["releaseTotal"], 1)
        release = normalized["inspectionLeg"]["scans"][2]
        self.assertEqual((release["exitVelocityMps"], release["exitAccelerationMps2"]), ("0.6000", "6.000"))
        for malformed, code in (
            (text[:end_of_header] + text[end_of_header:].replace("1.0100", "1.0101", 1),
             "cycle_capture_time_alignment"),
            (text.replace("ROWS=9", "ROWS=10"), "cycle_capture_count_mismatch"),
        ):
            with self.subTest(code=code), self.assertRaises(TraceIssue) as error:
                self.materialize(trace, malformed.encode())
            self.assertEqual(error.exception.code, code)


    def checkpoint_csv(self):
        trace, columns, rows = self.scan_csv()
        before, after = MONITOR_CHECKPOINTS
        columns.extend(f"{phase}.{field}" for phase in ("inspection", "return") for field in MONITOR_CHECKPOINTS)
        for phase, observed, last in (("inspection", range(10, 16), 20), ("return", range(15, 18), 70)):
            for scan in observed:
                row = rows[scan - 10]
                row[f"{phase}.{before}"] = last
                last = max(last, row.get(f"{phase}.detection.sequence", 0))
                row[f"{phase}.{after}"] = last
        trace["scanCapture"]["monitorCheckpoints"] = True
        return trace, columns, rows

    def monitor_queue_csv(self):
        trace, columns, rows = self.checkpoint_csv()
        trace["scanCapture"]["monitorQueue"] = {"maximumRemainingShuttleCount": 2}
        fields = {"monitorActive": True, "monitorError": False, "monitorGetNextShuttle": False,
                  "monitorRemainingShuttleCount": 0, "monitorStatusId": 0}
        for leg, start, end in (("inspection", 10, 15), ("return", 15, 17)):
            defaults = {f"{leg}.{field}": value for field, value in fields.items()}
            columns.extend(defaults)
            for scan in range(start, end + 1):
                rows[scan - 10].update(defaults)
        rows[2]["inspection.monitorRemainingShuttleCount"] = 2
        rows[3]["inspection.monitorGetNextShuttle"] = True
        rows[7]["return.monitorGetNextShuttle"] = True
        return trace, columns, rows

    def queue_trace_from_rows(self, trace, columns, rows):
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        return self.materialize(trace, output.getvalue().encode())[0]

    def test_monitor_queue_allows_arriving_backlog_and_reports_independent_edges(self):
        trace, columns, rows = self.monitor_queue_csv()
        rows[4]["inspection.monitorGetNextShuttle"] = True
        alias = "Saved queue depth"
        field = "inspection.monitorRemainingShuttleCount"
        trace["scanCapture"]["columns"] = {field: alias}
        columns[columns.index(field)] = alias
        for row in rows:
            if field in row:
                row[alias] = row.pop(field)
        report = self.run_cycle(self.queue_trace_from_rows(trace, columns, rows))["monitorQueueReview"]
        self.assertEqual(report, {"state": "matched", "maximumRemainingShuttleCount": 2, "legs": {
            "inspection": {"checkedScans": 6, "peakRemainingShuttleCount": 2, "risingEdges": 1, "consumed": 1},
            "return": {"checkedScans": 3, "peakRemainingShuttleCount": 0, "risingEdges": 1, "consumed": 1},
        }})

    def test_monitor_queue_rejects_unwitnessed_consumption_unhealthy_outputs_and_excess_depth(self):
        for scan, updates, expected, failure_scan in (
            (13, {"inspection.monitorGetNextShuttle": False}, "cycle_monitor_queue_read_edge", 13),
            (12, {"inspection.monitorGetNextShuttle": True}, "cycle_monitor_queue_read_edge", 13),
            (17, {"return.monitorActive": False}, "cycle_monitor_queue_unhealthy", 17),
            (16, {"return.monitorError": True, "return.monitorStatusId": -456}, "cycle_monitor_queue_unhealthy", 16),
            (12, {"inspection.monitorRemainingShuttleCount": 3}, "cycle_monitor_queue_depth", 12),
        ):
            with self.subTest(scan=scan, updates=updates):
                trace, columns, rows = self.monitor_queue_csv()
                rows[scan - 10].update(updates)
                normalized = self.queue_trace_from_rows(trace, columns, rows)
                result = {}
                with self.assertRaises(TraceIssue) as issue:
                    check_cycle(normalized, self.identity, self.outbound, self.inbound, result)
                self.assertEqual((issue.exception.code, issue.exception.severity), (expected, "warning"))
                self.assertEqual(result["phase"], "monitor_queue")
                review = result["monitorQueueReview"]
                self.assertEqual(review["state"], "incomplete")
                self.assertEqual(review["firstFailure"]["scan"], failure_scan)
                if expected == "cycle_monitor_queue_unhealthy":
                    self.assertEqual(review["firstFailure"]["statusId"], updates.get("return.monitorStatusId", 0))

    def test_monitor_queue_checks_consumption_count_per_invocation(self):
        trace, columns, rows = self.monitor_queue_csv()
        trace["scanCapture"]["detectionSlots"] = {"inspection": 2}
        extra = {f"inspection.detection2.{key}": value for key, value in self.arrival(22, "Outfeed").items()}
        columns.extend(extra)
        for row in rows:
            row["inspection.detection2.sequence"] = 0
        rows[3].update(extra)
        rows[3]["inspection.detection.event"] = "mpTRAFFIC_SH_PASSTHROUGH"
        rows[3]["inspection.monitorSequenceAfterScan"] = 22
        for row in rows[4:6]:
            row.update({"inspection.monitorSequenceBeforeScan": 22, "inspection.monitorSequenceAfterScan": 22})
        with self.assertRaisesRegex(TraceIssue, "2 consumed events with 1 witnessed") as error:
            self.run_cycle(self.queue_trace_from_rows(trace, columns, rows))
        self.assertEqual(error.exception.code, "cycle_monitor_queue_read_edge")

    def test_monitor_queue_requires_explicit_bound_and_capture_fields(self):
        trace, columns, rows = self.monitor_queue_csv()
        for invalid in (None, True, {}, {"maximumRemainingShuttleCount": False}, {"maximumRemainingShuttleCount": 65536}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "needs maximumRemainingShuttleCount"):
                trace["scanCapture"]["monitorQueue"] = invalid
                self.queue_trace_from_rows(trace, columns, rows)
        trace["scanCapture"]["monitorQueue"] = {"maximumRemainingShuttleCount": 0}
        trace["scanCapture"]["monitorCheckpoints"] = False
        with self.assertRaisesRegex(ValueError, "requires monitorCheckpoints"):
            self.queue_trace_from_rows(trace, columns, rows)
        trace["scanCapture"]["monitorCheckpoints"] = True
        field = "return.monitorStatusId"
        columns.remove(field)
        for row in rows:
            row.pop(field, None)
        with self.assertRaisesRegex(ValueError, "Missing CSV columns: return.monitorStatusId"):
            self.queue_trace_from_rows(trace, columns, rows)

    def test_monitor_checkpoints_supply_missing_baselines_from_raw_rows(self):
        trace, columns, rows = self.checkpoint_csv()
        del trace["inspectionLeg"]["monitorSequenceBeforeRelease"]
        del trace["returnLeg"]["monitorSequenceAtStart"]
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        normalized, capture = self.materialize(trace, output.getvalue().encode())
        self.assertEqual(self.run_cycle(normalized), self.run_cycle(self.trace))
        self.assertEqual(capture["monitorSequences"], {"inspection": {"start": 20, "end": 21},
                                                       "return": {"start": 70, "end": 71}})

    def test_checkpoint_in_final_return_sample_exposes_an_unrecorded_event(self):
        trace, columns, rows = self.checkpoint_csv()
        rows[7]["return.monitorSequenceAfterScan"] = 72
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        normalized, _ = self.materialize(trace, output.getvalue().encode())
        with self.assertRaisesRegex(TraceIssue, "Scan 17 monitorSequenceAfterScan is 72, expected 71") as issue:
            self.run_cycle(normalized)
        self.assertEqual((issue.exception.code, issue.exception.severity),
                         ("station_trace_monitor_checkpoint_mismatch", "warning"))

    def test_checkpoint_baseline_conflict_and_missing_column_are_rejected(self):
        trace, columns, rows = self.checkpoint_csv()
        trace["returnLeg"]["monitorSequenceAtStart"] = 69
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        with self.assertRaises(TraceIssue) as mismatch:
            self.materialize(trace, output.getvalue().encode())
        self.assertEqual(mismatch.exception.code, "cycle_capture_monitor_baseline_mismatch")

        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns[:-1], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        with self.assertRaisesRegex(ValueError, "Missing CSV columns: return.monitorSequenceAfterScan"):
            self.materialize(trace, output.getvalue().encode())


    def test_numeric_event_decoding_uses_the_project_declaration(self):
        trace, columns, rows = self.scan_csv()
        trace["scanCapture"]["eventEncoding"] = "project-mptraffic"
        codes = {0: "mpTRAFFIC_SH_NONE", 1: "mpTRAFFIC_SH_ASSIGNED", 2: ARRIVAL, 3: "mpTRAFFIC_SH_PASSTHROUGH"}
        rows[3]["inspection.detection.event"] = "2.000000"
        rows[7]["return.detection.event"] = "2"
        evidence = {"mode": "project-mptraffic", "libraryVersion": "2.07.0", "mapp6DVersion": "2.7.0"}
        event_source = lambda: (codes, evidence)
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        normalized, capture = self.materialize(trace, output.getvalue().encode(), event_source=event_source)
        self.assertEqual(self.run_cycle(normalized), self.run_cycle(self.trace))
        self.assertEqual(capture["eventEncoding"], evidence)

        for code, error_code in (("1", "station_trace_incomplete"), ("0.0", "cycle_capture_event_code_invalid"),
                                 ("99", "cycle_capture_event_code_invalid")):
            with self.subTest(code=code):
                rows[3]["inspection.detection.event"] = code
                output = StringIO(newline="")
                writer = csv.DictWriter(output, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
                with self.assertRaises(TraceIssue) as issue:
                    normalized, _ = self.materialize(trace, output.getvalue().encode(), event_source=event_source)
                    self.run_cycle(normalized)
                self.assertEqual(issue.exception.code, error_code)
        trace["scanCapture"]["eventNames"] = {"1": ARRIVAL}
        with self.assertRaisesRegex(ValueError, "either project-mptraffic eventEncoding or eventNames"):
            self.materialize(trace, output.getvalue().encode(), event_source=event_source)
