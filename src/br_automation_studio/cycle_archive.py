"""Inventory a portable inspection-cycle run and qualify its offline replay."""

from pathlib import Path

from .arsim_smoke import SESSION_RECEIPT
from .browser_smoke import LAYOUT_ASSET_DIRECTORY
from .json_io import read_json
from .launchpad_build import RETAINED
from .native_build import (RETAINED_ENVIRONMENT_REPORT, RETAINED_SIMULATION_PREFLIGHT_REPORT,
                           check_source, fingerprint, identity, source_tree)
from .ruc_review import RECEIPT_LIMIT
from .runtime_capture import CAPTURE_COPY
from .station_trace import TRACE_LIMIT

REQUEST_LIMIT = 1024 * 1024
PATH_ARGUMENTS = ("project", "jobDirectory", "trace", "hmiStatusReport", "launchPadProject", "launchPadReadback",
                  "nameMap", "scanCsv", "hmiEnvironmentReport", "hmiLayoutSvgReport")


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


def cycle_archive_review(cycle_request, execute):
    root = cycle_request.parent.resolve()
    inventory = ArchiveInventory(root)
    result = {"state": "issues", "root": str(root), "files": [], "replays": {}}
    report = {"cycleArchiveReview": result, "diagnostics": [], "evidence": "saved_archive_inventory"}
    try:
        request = read_json(inventory.collect(cycle_request.name), REQUEST_LIMIT)
        if request["operation"] != "cycle_trace_review":
            raise ValueError("Select a saved cycle_trace_review request at the archive root")
        args = request["arguments"]
        required_paths = PATH_ARGUMENTS[:6]
        if any(field not in args for field in required_paths):
            raise ValueError("The cycle request needs a project, job, trace, HMI and both LaunchPad files")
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
    except (AttributeError, KeyError, OSError, RecursionError, RuntimeError, TypeError, ValueError) as error:
        report["diagnostics"].append({"severity": "error", "scope": "cycle_archive", "code": "cycle_archive_input",
                                      "path": cycle_request.name, "message": str(error)})
    result["files"] = sorted(inventory.files.values(), key=lambda row: row["path"])
    if result["state"] == "matched":
        result["inventorySha256"] = identity(result["files"])
    return report
