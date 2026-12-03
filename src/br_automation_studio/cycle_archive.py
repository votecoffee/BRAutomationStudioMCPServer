"""Inventory a portable inspection-cycle run and qualify its offline replay."""

from pathlib import Path
from shutil import copyfileobj

from .arsim_smoke import SESSION_RECEIPT
from .browser_smoke import LAYOUT_ASSET_DIRECTORY
from .json_io import read_json
from .launchpad_build import RETAINED
from .native_build import (RETAINED_ENVIRONMENT_REPORT, RETAINED_SIMULATION_PREFLIGHT_REPORT,
                           check_source, fingerprint, identity, source_tree, stage_inputs, write_json)
from .ruc_review import DIGEST, RECEIPT_LIMIT
from .runtime_capture import CAPTURE_COPY
from .station_trace import TRACE_LIMIT

REQUEST_LIMIT = 1024 * 1024
PATH_ARGUMENTS = ("project", "jobDirectory", "trace", "hmiStatusReport", "launchPadProject", "launchPadReadback",
                  "nameMap", "scanCsv", "hmiEnvironmentReport", "hmiLayoutSvgReport")
ARCHIVE_ERRORS = (AttributeError, KeyError, OSError, RecursionError, RuntimeError, TypeError, ValueError)


class ArchiveInventory:
    def __init__(self, root):
        self.root = root
        self.files = {}

    def path(self, value, *, directory=False):
        if not isinstance(value, (str, Path)):
            raise ValueError("Expected a relative archive path")
        relative = Path(value)
        if ((not directory and not relative.parts) or relative.anchor or ".." in relative.parts
                or any(":" in part for part in relative.parts)):
            raise ValueError(f"Use a path inside the archive for {value!r}")
        try:
            for parent in reversed(relative.parents):
                check_source(self.root / parent, True)
            check_source(self.root / relative, directory)
        except OSError as error:
            raise ValueError(f"Could not read archive input {relative.as_posix()}") from error
        return relative

    def collect(self, value, *, expected=None):
        relative = self.path(value)
        path = self.root / relative
        entry = {"path": relative.as_posix(), "sha256": fingerprint(path), "bytes": path.stat().st_size}
        if expected is not None and any(entry[key] != expected[key] for key in ("bytes", "sha256")):
            raise ValueError(f"Archive member {entry['path']} differs from its recorded size or SHA-256")
        self.files[entry["path"]] = entry
        return path

    def entries(self):
        return sorted(self.files.values(), key=lambda row: row["path"])


def collect_job(inventory, directory):
    plan_file = inventory.collect(directory / "plan.json")
    job_file = inventory.collect(directory / "job.json")
    manifest = read_json(plan_file, RECEIPT_LIMIT)["manifest"]
    job = read_json(job_file, RECEIPT_LIMIT)
    inventory.collect(directory / job["package"]["path"], expected=job["package"])
    for key, name in (("environmentReview", RETAINED_ENVIRONMENT_REPORT),
                      ("simulationPreflightReview", RETAINED_SIMULATION_PREFLIGHT_REPORT)):
        if key in manifest:
            inventory.collect(directory / name)
    if route := manifest.get("launchPadRoute"):
        for name in route["files"]:
            inventory.collect(directory / RETAINED[name])
    for symbol in job.get("motionSymbols", ()):
        inventory.collect(directory / symbol["path"], expected=symbol)
    return manifest


def collect_session(inventory, status, directory, manifest):
    inventory.collect(directory / SESSION_RECEIPT)
    smoke = read_json(status, TRACE_LIMIT)["result"]["arsimSmoke"]
    hmi = smoke["hmi"]
    inventory.collect(directory / CAPTURE_COPY, expected=hmi["scanCapture"])
    if "simulationPreflightReview" in manifest:
        inventory.collect(directory / RETAINED_SIMULATION_PREFLIGHT_REPORT)
    if capture := hmi["browser"].get("layoutCapture"):
        for role in ("assembly", "trafficManager"):
            inventory.collect(directory / LAYOUT_ASSET_DIRECTORY / f"{role}.svg", expected=capture["assets"][role])
    return smoke


def read_cycle_request(path):
    request = read_json(path, REQUEST_LIMIT)
    if request["operation"] != "cycle_trace_review":
        raise ValueError("Select a saved cycle_trace_review request")
    if any(field not in request["arguments"] for field in PATH_ARGUMENTS[:6]):
        raise ValueError("The cycle request needs a project, job, trace, HMI and both LaunchPad files")
    return request


def cycle_archive_review(cycle_request, execute, *, expected_inventory_sha256=None):
    root = cycle_request.parent.resolve()
    inventory = ArchiveInventory(root)
    result = {"state": "issues", "root": str(root), "files": [], "replays": {}}
    report = {"cycleArchiveReview": result, "diagnostics": [], "evidence": "saved_archive_inventory"}
    try:
        if expected_inventory_sha256 is not None and not DIGEST.fullmatch(expected_inventory_sha256):
            raise ValueError("expectedInventorySha256 must be a SHA-256 with 64 lowercase hex characters")
        request = read_cycle_request(inventory.collect(cycle_request.name))
        args = request["arguments"]
        paths = {}
        for key in PATH_ARGUMENTS:
            if key in args:
                paths[key] = (inventory.path(args[key], directory=True) if key == "jobDirectory"
                              else inventory.collect(args[key]).relative_to(root))
        project = paths["project"].parent
        for row in source_tree(root / project)["files"]:
            name = (project / row["path"]).as_posix()
            inventory.files[name] = {**row, "path": name}
        manifest = collect_job(inventory, paths["jobDirectory"])
        status = paths["hmiStatusReport"]
        smoke = collect_session(inventory, root / status, status.parent, manifest)
        cycle_args = args | {"requireHmiSessionReceipt": True, "requireSessionScanCapture": True}
        if smoke.get("environmentReport") and "hmiEnvironmentReport" not in args:
            companion = status.parent / RETAINED_ENVIRONMENT_REPORT
            inventory.collect(companion)
            cycle_args["hmiEnvironmentReport"] = companion.as_posix()
        result["files"] = inventory.entries()
        digest = identity(result["files"])
        if expected_inventory_sha256 is not None:
            matched = digest == expected_inventory_sha256
            result["inventoryExpectation"] = {"state": "matched" if matched else "mismatched",
                                              "expectedSha256": expected_inventory_sha256, "observedSha256": digest}
            if not matched:
                report["diagnostics"].append({"severity": "error", "scope": "cycle_archive",
                                              "code": "cycle_archive_inventory_mismatch", "path": cycle_request.name,
                                              "message": "The archive inventory differs from its reviewed SHA-256"})
                return report
        responses = {
            "cycle": execute(request | {"arguments": cycle_args}, root),
            "hold": execute(request | {"operation": "held_status_scan_review", "arguments": {
                **{key: args[key] for key in ("project", "jobDirectory", "hmiStatusReport")}, "cycleTrace": args["trace"],
            }}, root),
        }
        for name, response in responses.items():
            result["replays"][name] = response["status"]
            report["diagnostics"].extend(response["result"]["diagnostics"])
        statuses = set(result["replays"].values())
        cycle, hold = responses["cycle"]["result"], responses["hold"]["result"]["heldStatusScanReview"]
        if statuses == {"complete"} and any(evidence["state"] != "matched" for evidence in (
            cycle["cycleTraceReview"], cycle["cycleHmiReview"], hold,
        )):
            raise ValueError("Both replays need completed cycle and held-status evidence")
        result.update(state="issues" if "issues" in statuses else "partial" if "partial" in statuses else "matched",
                      captureKind=cycle.get("cycleHmiReview", {}).get("captureKind"),
                      sessionId=smoke.get("sessionId"), holdWindow=hold.get("window"))
    except ARCHIVE_ERRORS as error:
        result["files"] = inventory.entries()
        report["diagnostics"].append({"severity": "error", "scope": "cycle_archive", "code": "cycle_archive_input",
                                      "path": cycle_request.name, "message": str(error)})
    if result["state"] == "matched":
        result["inventorySha256"] = digest
    return report


def cycle_archive_create(cycle_request, destination, execute):
    creation = {"directory": str(destination), "created": False}
    try:
        destination = destination.resolve()
        creation["directory"] = str(destination)
        if destination.exists():
            raise ValueError("Select an unused archive directory")
        check_source(cycle_request, False)
        request = read_cycle_request(cycle_request)
        args = request["arguments"]
        paths = {key: cycle_request.parent / args[key] for key in PATH_ARGUMENTS if key in args}
        for key, path in paths.items():
            check_source(path, key == "jobDirectory")
        paths = {key: path.resolve() for key, path in paths.items()}
        project = paths["project"]
        job = paths["jobDirectory"]
        status = paths["hmiStatusReport"]
        if any(destination.is_relative_to(root) for root in (project.parent, job)):
            raise ValueError("Select an archive directory outside the saved project and build job")

        job_inputs, session_inputs = ArchiveInventory(job), ArchiveInventory(status.parent)
        manifest = collect_job(job_inputs, Path("."))
        smoke = collect_session(session_inputs, status, Path("."), manifest)
        tree = source_tree(project.parent)
        if tree != manifest["inputs"] or project.name != manifest["project"]:
            raise ValueError("The saved project differs from the native build inputs")

        copies = {}

        def add(source, target, record=None):
            if record is None:
                check_source(source, False)
                expected = (source.stat().st_size, fingerprint(source))
            else:
                expected = (record["bytes"], record["sha256"])
            if target in copies and copies[target][1] != expected:
                raise ValueError(f"Different source bytes selected for {target.as_posix()}")
            copies.setdefault(target, (source, expected))

        for inputs, prefix in ((job_inputs, Path("build-job")), (session_inputs, Path("evidence"))):
            for relative, record in inputs.files.items():
                add(inputs.root / relative, prefix / relative, record)

        targets = {
            "project": Path("source-project", project.name), "jobDirectory": Path("build-job"),
            "trace": Path("evidence/cycle-trace.json"), "hmiStatusReport": Path("evidence/status-response.json"),
            "launchPadProject": Path("build-job") / RETAINED["project"],
            "launchPadReadback": Path("build-job") / RETAINED["readback"],
            "nameMap": Path("build-job") / RETAINED["nameMap"],
            "scanCsv": Path("evidence") / CAPTURE_COPY,
            "hmiEnvironmentReport": Path("evidence") / RETAINED_ENVIRONMENT_REPORT,
            "hmiLayoutSvgReport": Path("evidence/layout-review.json"),
        }
        for key, source in paths.items():
            if key not in ("project", "jobDirectory"):
                add(source, targets[key])
        if smoke.get("environmentReport") and "hmiEnvironmentReport" not in paths:
            companion = session_inputs.path(RETAINED_ENVIRONMENT_REPORT)
            add(status.parent / companion, targets["hmiEnvironmentReport"])

        destination.mkdir(parents=True)
        creation["created"] = True
        stage_inputs({"sourceRoot": str(project.parent), "inputs": tree}, destination / "source-project")
        for relative, (source, expected) in copies.items():
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open("rb") as incoming, target.open("xb") as outgoing:
                copyfileobj(incoming, outgoing, length=1024 * 1024)
            if (target.stat().st_size, fingerprint(target)) != expected:
                raise ValueError(f"Source changed while copying {relative.as_posix()}")

        cycle = destination / "cycle-review-request.json"
        write_json(cycle, request | {"arguments": args | {key: targets[key].as_posix() for key in paths}})
        report = cycle_archive_review(cycle, execute)
        replay_args = {"cycleRequest": cycle.name}
        if digest := report["cycleArchiveReview"].get("inventorySha256"):
            replay_args["expectedInventorySha256"] = digest
        replay = destination / "archive-request.json"
        write_json(replay, {"schemaVersion": 1, "workspace": request["workspace"], "operation": "cycle_archive_review",
                            "arguments": replay_args})
        creation["archiveRequest"] = str(replay)
        report["cycleArchiveCreate"] = creation
        return report
    except ARCHIVE_ERRORS as error:
        return {"cycleArchiveCreate": creation,
                "cycleArchiveReview": {"state": "issues", "root": str(destination), "files": [], "replays": {}},
                "diagnostics": [{"severity": "error", "scope": "cycle_archive", "code": "cycle_archive_create",
                                 "path": str(destination), "message": str(error)}],
                "evidence": "saved_archive_inventory"}
