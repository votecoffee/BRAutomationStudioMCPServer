"""Correlate a selected cycle's next hold with a completed loopback status report."""

from functools import partial
from pathlib import Path
import re

from .arsim_smoke import HOST
from .binding_review import BINDING_FIELDS, HELD_STATUS_ROLES, RECIPE_DISPLAY_ROLES, STATUS_BINDING_GROUPS, BindingTarget
from .browser_smoke import ASSEMBLY_WIDGET, http_status, layout_asset_paths, numeric_text, traffic_mapping_observation
from .hmi_smoke import check_samples
from .json_io import json_snapshot
from .links import UnsupportedTrafficMapping, directed_svg_mapping_ids
from .native_build import (RETAINED_ENVIRONMENT_REPORT, RETAINED_SIMULATION_PREFLIGHT_REPORT,
                           SIMULATION_PREFLIGHT_REPORT_LIMIT, check_source, identity)
from .opcua_smoke import CURRENT_READ, INTEGER_NODE_TYPES
from .runtime_capture import CAPTURE_COPY
from .simulation_preflight import ENVIRONMENT_REPORT_LIMIT
from .station_trace import TRACE_LIMIT, TraceIssue, integer


SHA256 = re.compile(r"[a-f0-9]{64}")


def good_status(code):
    return integer(code) and code < 0x40000000


def read_only(node):
    return all(type(node.get(key)) is int and node[key] == CURRENT_READ
               for key in ("accessLevel", "userAccessLevel"))


def matches_pinned_binding(observed, pinned):
    fields = (*BINDING_FIELDS, "domId", "state", "compiled")
    return isinstance(observed, dict) and all(observed.get(field) == pinned[field] for field in fields)


def check_pinned_bindings(ruc, archived, hmi, *, combined, code):
    pinned_fields = ("heartbeatBinding", *(key for key, _ in STATUS_BINDING_GROUPS))
    if any(archived.get(field) != ruc.get(field) for field in pinned_fields):
        raise TraceIssue(code, "The archived HMI report and selected RUC identify different pinned HMI bindings")
    heartbeat = ruc.get("heartbeatBinding")
    if heartbeat is not None and not matches_pinned_binding(hmi.get("bindingReview"), heartbeat):
        raise TraceIssue(code, "The HMI session heartbeat differs from the pinned RUC binding")
    statuses = {role: binding for key, _ in STATUS_BINDING_GROUPS for role, binding in ruc.get(key, {}).items()}
    if combined or not statuses:
        return
    rows = hmi.get("statusBindingReviews")
    if not isinstance(rows, list):
        raise TraceIssue(code, "The HMI session needs one observation for each pinned status binding")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("archive") != ruc["archive"]:
            raise TraceIssue(code, "The HMI session status observations must identify the selected RUC")
        if "role" not in row:
            continue
        role = row["role"]
        if role in RECIPE_DISPLAY_ROLES and "recipeDisplayBindings" not in ruc:
            continue
        if not isinstance(role, str) or role not in statuses or role in seen:
            raise TraceIssue(code, "The HMI session needs the distinct status roles pinned in the RUC")
        if not matches_pinned_binding(row.get("bindingReview"), statuses[role]):
            raise TraceIssue(code, f"The HMI session's {role} differs from its pinned RUC binding")
        seen.add(role)
    if seen != statuses.keys():
        raise TraceIssue(code, "The HMI session needs one observation for each pinned status binding")


def hmi_run(document, ruc, *, combined=False):
    operation = "arsim_hmi_smoke" if combined else "arsim_status_smoke"
    evidence = "arsim_loopback_hmi" if combined else "arsim_loopback_status"
    diagnostic = "layout_svg_hmi" if combined else "cycle_hmi"
    name = "HMI report" if combined else "status report"
    review = "layout review" if combined else "cycle review"
    if (not isinstance(document, dict) or type(document.get("schemaVersion")) is not int or document["schemaVersion"] != 1
            or document.get("operation") != operation or document.get("status") != "complete"):
        raise ValueError(f"Supply a complete schemaVersion 1 {operation} JSON response")
    receipt = document["result"]
    if receipt["evidence"] != evidence or receipt["diagnostics"]:
        check = "HMI" if combined else "status"
        raise ValueError(f"The {name} needs a successful loopback {check} check")
    reviewed, smoke = receipt["rucReview"], receipt["arsimSmoke"]
    package = ruc["archive"]["sha256"]
    if (reviewed["archive"]["sha256"] != package or smoke["packageSha256"] != package
            or any(reviewed[key] != ruc[key] for key in ("jobId", "planSha256"))
            or smoke["planSha256"] != ruc["planSha256"] or reviewed["sourceMatched"] is not True):
        raise TraceIssue(f"{diagnostic}_package_mismatch", f"The {name} and {review} identify different builds or RUCs")
    environment = ruc.get("environmentReport")
    if any("environmentReport" in receipt and receipt["environmentReport"] != environment
           for receipt in (reviewed, smoke)):
        raise TraceIssue(f"{diagnostic}_environment_mismatch",
                         f"The {name} records a different workstation package review than the selected RUC")
    preflight = ruc.get("simulationPreflightReport")
    if any(receipt.get("simulationPreflightReport") != preflight for receipt in (reviewed, smoke)):
        raise TraceIssue(f"{diagnostic}_preflight_mismatch",
                         f"The {name} and the selected RUC must identify the same saved-project simulation preflight")
    if smoke["state"] != "complete" or smoke["cleanup"] != "empty" or smoke["hmi"]["state"] != "complete":
        raise ValueError("The ARsim runtime and HMI check must complete with verified cleanup")
    check_pinned_bindings(ruc, reviewed, smoke["hmi"], combined=combined, code=f"{diagnostic}_build_binding_mismatch")
    return reviewed, smoke


def status_run(document, ruc):
    return hmi_run(document, ruc)


def check_session_receipt(path, smoke, *, code):
    if not path.is_file() or not path.resolve().is_relative_to(path.parent):
        raise TraceIssue(code, "Keep the retained session.json beside the HMI report")
    saved, snapshot = json_snapshot(path, TRACE_LIMIT)
    if identity(saved) != identity(smoke):
        raise TraceIssue(code, "The HMI report and retained session.json identify different session data")
    return snapshot


def check_simulation_preflight_receipt(path, expected):
    code = "hmi_simulation_preflight_receipt"
    try:
        check_source(path, False)
        _, snapshot = json_snapshot(path, SIMULATION_PREFLIGHT_REPORT_LIMIT)
    except FileNotFoundError as error:
        raise TraceIssue(code, "Keep simulation-preflight.json beside the HMI response") from error
    except (OSError, RecursionError, RuntimeError, ValueError) as error:
        raise TraceIssue(code, f"Could not read the retained saved-project simulation preflight. {error}") from error
    if snapshot["sha256"] != expected["sha256"]:
        raise TraceIssue(code, "The retained simulation preflight SHA-256 differs from the selected RUC and HMI session")
    return snapshot


def check_run(document, ruc, trace, result):
    reviewed, smoke = status_run(document, ruc)
    capture = trace["inspectionLeg"]["captureKind"]
    if capture not in ("arsim", "synthetic"):
        raise TraceIssue("cycle_hmi_capture_kind", "Pair a loopback status report with an ARsim or synthetic cycle")
    session = smoke.get("sessionId")
    witness = trace.get("hmi")
    if (not isinstance(session, str) or not session.strip() or not isinstance(witness, dict)
            or witness.get("sessionId") != session):
        raise TraceIssue("cycle_hmi_session_mismatch", "The cycle and status report need the same ARsim session ID")
    result.update(sessionId=session, captureKind=capture, packageSha256=ruc["archive"]["sha256"])
    if environment := smoke.get("environmentReport"):
        result["environmentReport"] = environment
    return smoke["hmi"], witness, reviewed


def check_heartbeat(hmi, witness, heartbeat, result):
    binding = hmi["bindingReview"]
    before, browser, after = (hmi[key] for key in ("opcUaBefore", "browser", "opcUaAfter"))
    identifier = witness["heartbeatIdentifier"]
    compiled = binding["compiled"]
    endpoint = compiled["endpoint"]
    variant_type = INTEGER_NODE_TYPES.get(compiled["dataType"])
    owner = before["ownedListener"]
    if (not isinstance(identifier, str) or not identifier.strip()
            or binding["state"] != "matched" or binding["stringIdentifier"] != identifier
            or variant_type is None
            or (owner["protocol"], owner["address"], owner["port"]) != ("tcp", HOST, endpoint["port"])
            or endpoint["host"] != HOST or browser["counterWidgetId"] != binding["domId"]):
        raise ValueError("The held heartbeat needs the matched integer counter and its owned loopback listener")
    for probe in (before, after):
        index = probe["namespaceIndex"]
        if (probe["state"] != "complete" or probe["clientDisconnected"] is not True or not read_only(probe)
                or probe["namespaceUri"] != endpoint["namespaceUri"] or probe["stringIdentifier"] != identifier
                or not integer(index, 1) or probe["nodeId"] != f"ns={index};s={identifier}"):
            raise ValueError("The heartbeat needs completed read-only observations of the same OPC UA counter")
        samples = probe["samples"]
        if len(samples) != 3 or any(not integer(row["value"]) or not good_status(row["statusCode"]) for row in samples):
            raise ValueError("Each direct heartbeat window needs three nonnegative good integer samples")
        counts = [row["value"] for row in samples]
        if counts != sorted(set(counts)):
            raise ValueError("The direct heartbeat must advance in each window")

    origins = [browser["initial"]["timeOrigin"], browser["blankTimeOrigin"], browser["reopened"]["timeOrigin"]]
    if (browser["state"] != "complete" or browser["cleanup"] != "empty"
            or not all(type(origin) in (int, float) for origin in origins)
            or not 0 < origins[0] < origins[1] < origins[2] < float("inf")):
        raise TraceIssue("cycle_hmi_reopen", "The browser needs the initial, blank and reopened documents and verified cleanup")
    initial, reopened = (browser[key]["counterSamples"] for key in ("initial", "reopened"))
    if len(initial) != 3 or len(reopened) != 2:
        raise ValueError("The heartbeat needs three initial and two reopened browser samples")
    counts = [numeric_text(value) for value in initial + reopened]
    if any(value is None for value in counts) or counts != sorted(set(counts)):
        raise ValueError("The browser heartbeat must advance through the reopen")
    comparison = result["heartbeat"] = {"identifier": identifier, "atHold": heartbeat}
    check_samples(before, browser, after, variant_type, comparison)
    if not integer(heartbeat) or heartbeat > comparison["directBeforeLast"]:
        raise TraceIssue("cycle_hmi_hold_order", "The next hold heartbeat must be at or before the last direct pre-browser sample")


def check_status_role(hmi, package, role, identifier, expected, widgets, *, verify_binding=None):
    text = isinstance(expected, str)
    binding_code = "cycle_hmi_recipe_display_binding" if text else "cycle_hmi_binding_mismatch"
    value_code = "cycle_hmi_recipe_display" if text else "cycle_hmi_status"
    subject = "the recorded recipe" if text else "the next hold"
    matches = [row for row in hmi["statusBindingReviews"]
               if row["bindingReview"]["stringIdentifier"] == identifier]
    if len(matches) != 1:
        raise TraceIssue(binding_code, f"Expected one reviewed status binding for {role}")
    review = matches[0]
    binding = review["bindingReview"]
    widget = binding["domId"]
    compiled = binding["compiled"]
    if text:
        declaration = binding.get("saved", {}).get("iecDeclaration", {})
        if (compiled["dataType"] != "i=12" or declaration.get("expectedDataType") != "i=12"
                or compiled.get("accessLevel") != "0x01"):
            raise TraceIssue(binding_code, f"{role} needs a verified read-only PLC STRING binding")
        variant_type = "String"
    else:
        variant_type = INTEGER_NODE_TYPES.get(compiled["dataType"])
    if (review["archive"]["sha256"] != package or binding["state"] != "matched"
            or compiled["endpoint"] != hmi["bindingReview"]["compiled"]["endpoint"] or variant_type is None
            or not isinstance(widget, str) or not widget.strip() or widget in widgets):
        raise TraceIssue(binding_code, f"The compiled binding for {role} differs from the reviewed HMI")
    widgets.add(widget)
    if type(review["expectedValue"]) is not type(expected) or review["expectedValue"] != expected:
        raise TraceIssue(f"{value_code}_mismatch", f"The status check expected a different {role} than {subject}")
    for window in ("opcUaBefore", "opcUaAfter"):
        probe = hmi[window]
        node = probe["statusValues"].get(identifier, {})
        index = probe["namespaceIndex"]
        if (node.get("nodeId") != f"ns={index};s={identifier}" or node.get("variantType") != variant_type
                or not read_only(node) or not good_status(node.get("statusCode"))):
            raise TraceIssue(f"{value_code}_quality", f"{role} needs a good read-only {variant_type} node in {window}")
        if type(node.get("value")) is not type(expected) or node["value"] != expected:
            raise TraceIssue(f"{value_code}_mismatch", f"{role} differs from {subject} in {window}")
    for document in ("initial", "reopened"):
        shown = hmi["browser"][document]["statusValues"].get(widget)
        observed = shown if text else numeric_text(shown)
        if observed != expected:
            raise TraceIssue(f"{value_code}_mismatch", f"{role} differs from {subject} in the {document} page")
    result = {"identifier": identifier, "widget": widget, "value": expected, "variantType": variant_type}
    if verify_binding is not None:
        result["bindingReadback"] = verify_binding(role, review)
    return result


def check_recipe_display_binding(review_binding, ruc, role, recorded):
    code = "cycle_hmi_recipe_display_binding_readback"
    selected = recorded["bindingReview"]
    fields = [selected.get(field) for field in BINDING_FIELDS]
    if not all(isinstance(value, str) and value.strip() for value in fields):
        raise TraceIssue(code, f"The {role} observation needs the saved visualization, content, widget and PLC identifier")
    current = review_binding(BindingTarget(*fields, require_default=True, verify_iec_type=True))
    fresh_ruc = current["rucReview"]
    if (current["evidence"] != "ruc_binding_readback" or current["diagnostics"]
            or fresh_ruc["sourceMatched"] is not True
            or any(fresh_ruc[key] != ruc[key] for key in ("jobId", "planSha256", "archive"))):
        detail = next((item["message"] for item in current["diagnostics"]),
                      "The binding review did not verify the selected build and RUC.")
        raise TraceIssue(code, f"Could not verify the {role} binding against the saved project and RUC. {detail}")
    if current["bindingReview"] != selected or current["snapshot"] != recorded.get("snapshot"):
        raise TraceIssue(code, f"The retained {role} binding or source snapshot differs from the saved project and RUC")
    return {"state": "matched", "snapshotSha256": current["snapshot"]["sha256"],
            "packageSha256": fresh_ruc["archive"]["sha256"],
            "savedBinding": selected["saved"]["binding"], "compiledBinding": selected["compiled"]["binding"]}


def check_recipe_display(hmi, witness, ruc, recipe, widgets, result, verify_binding):
    review = result["recipeDisplayReview"] = {
        "state": "issues", "recipeReadbackSha256": recipe["receipt"]["sha256"],
        "sessionId": result["sessionId"], "values": {},
    }
    pins = ruc.get("recipeDisplayBindings")
    pinned = None
    if pins is not None:
        if set(pins) != set(RECIPE_DISPLAY_ROLES):
            raise TraceIssue("cycle_hmi_recipe_display_bindings", "The RUC needs both pinned recipe display roles")
        pinned = {role: pins[role]["stringIdentifier"] for role in RECIPE_DISPLAY_ROLES}
    bindings = witness.get("recipeDisplayBindings", pinned)
    if (not isinstance(bindings, dict) or set(bindings) != set(RECIPE_DISPLAY_ROLES)
            or not all(isinstance(value, str) and value.strip() and "\0" not in value for value in bindings.values())
            or len(set(bindings.values())) != len(RECIPE_DISPLAY_ROLES)
            or set(bindings.values()) & {witness["heartbeatIdentifier"], *witness["bindings"].values()}):
        raise TraceIssue("cycle_hmi_recipe_display_bindings",
                         "Supply separate hmi.recipeDisplayBindings identifiers for recipeName and productLabel")
    if pinned is not None and bindings != pinned:
        raise TraceIssue("cycle_hmi_recipe_display_bindings",
                         "The cycle descriptor's recipe display identifiers differ from the pinned RUC bindings")
    review["bindingSource"] = "descriptor" if "recipeDisplayBindings" in witness else "pinned_ruc"
    for row in hmi["statusBindingReviews"]:
        role = row.get("role")
        if role in RECIPE_DISPLAY_ROLES and bindings[role] != row["bindingReview"]["stringIdentifier"]:
            raise TraceIssue("cycle_hmi_recipe_display_bindings",
                             f"The selected {role} identifier differs from the HMI receipt's recipe-display role")
    for role in RECIPE_DISPLAY_ROLES:
        review["values"][role] = check_status_role(hmi, result["packageSha256"], role, bindings[role], recipe[role],
                                                   widgets, verify_binding=verify_binding)
    review["state"] = "matched"


def retained_scan(hmi, required):
    if "scanCapture" not in hmi:
        if required:
            raise TraceIssue("cycle_hmi_scan_capture_missing", "The HMI session has no retained scan capture")
        return
    retained = hmi["scanCapture"]
    owner = hmi["opcUaAfter"]["ownedListener"]
    if (not isinstance(retained, dict) or retained.get("state") != "retained" or retained.get("path") != CAPTURE_COPY
            or not isinstance(owner, dict) or retained.get("ownedListener") != owner
            or not integer(retained.get("bytes"), 1) or not isinstance(retained.get("sha256"), str)
            or not SHA256.fullmatch(retained["sha256"])):
        raise TraceIssue("cycle_hmi_scan_capture_mismatch", "The HMI report has an invalid retained scan receipt")
    return retained


def check_session_capture(hmi, cycle, result, required):
    retained = retained_scan(hmi, required)
    if retained is None:
        return
    reviewed = cycle.get("scanCapture", {})
    if retained["bytes"] != reviewed.get("bytes") or retained["sha256"] != reviewed.get("sha256"):
        raise TraceIssue("cycle_hmi_scan_capture_mismatch", "The reviewed scan file differs from the one retained by the HMI session")
    result["scanCapture"] = {"state": "matched", "sha256": retained["sha256"], "bytes": retained["bytes"]}


def recorded_status_roles(hmi):
    roles = {}
    for row in hmi.get("statusBindingReviews", ()):
        if "role" not in row:
            continue
        role = row["role"]
        if role in RECIPE_DISPLAY_ROLES:
            continue
        identifier = row["bindingReview"]["stringIdentifier"]
        if (role not in HELD_STATUS_ROLES or role in roles or not isinstance(identifier, str)
                or not identifier.strip() or identifier in roles.values()):
            raise TraceIssue("cycle_hmi_status_roles", "The HMI receipt needs unique held-status roles and identifiers")
        roles[role] = identifier
    return roles


def check_held_status_identifiers(hmi, identifiers, heartbeat):
    if (set(identifiers) != set(HELD_STATUS_ROLES)
            or not all(isinstance(value, str) and value.strip() for value in identifiers.values())
            or len(set(identifiers.values()) | {heartbeat}) != len(HELD_STATUS_ROLES) + 1):
        raise ValueError("Select four distinct status identifiers, separate from the heartbeat")
    if any(identifiers[role] != identifier for role, identifier in recorded_status_roles(hmi).items()):
        raise TraceIssue("cycle_hmi_status_roles", "The selected binding identifiers disagree with the HMI receipt's held-status roles")


def bind_session_scan_capture(trace, document, ruc):
    try:
        _, smoke = status_run(document, ruc)
        status = smoke["hmi"]
        retained = retained_scan(status, required=True)
        roles = recorded_status_roles(status)
        heartbeat = status["bindingReview"]["stringIdentifier"]
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("The status report has missing or malformed session capture fields") from error
    session = smoke.get("sessionId")
    if not isinstance(session, str) or not session.strip():
        raise TraceIssue("cycle_hmi_session_mismatch", "The status report needs its ARsim session ID")
    scan, hmi = trace["scanCapture"], trace.get("hmi", {})
    digest = retained["sha256"]
    if scan.get("sha256", digest) != digest:
        raise TraceIssue("cycle_hmi_scan_capture_mismatch", "The trace descriptor's scan hash differs from the HMI receipt")
    if hmi.get("sessionId", session) != session:
        raise TraceIssue("cycle_hmi_session_mismatch", "The trace descriptor's session ID differs from the HMI receipt")
    if hmi.get("heartbeatIdentifier", heartbeat) != heartbeat:
        raise TraceIssue("cycle_hmi_binding_mismatch", "The descriptor's heartbeat identifier differs from the HMI receipt")
    if "bindings" not in hmi and set(roles) != set(HELD_STATUS_ROLES):
        raise TraceIssue("cycle_hmi_status_roles", "Supply hmi.bindings or all four held-status roles in the HMI receipt")
    if "heartbeatIdentifier" not in hmi and (not isinstance(heartbeat, str) or not heartbeat.strip()):
        raise TraceIssue("cycle_hmi_binding_mismatch", "The HMI receipt needs a reviewed heartbeat identifier")
    defaults = {"sessionId": session, "heartbeatIdentifier": heartbeat, "bindings": roles}
    derived = ["scanCapture.sha256"] if "sha256" not in scan else []
    derived.extend(f"hmi.{key}" for key in defaults if key not in hmi)
    bound = {**trace, "scanCapture": {**scan, "sha256": digest}, "hmi": defaults | hmi}
    return bound, {"derivedFields": derived, "sessionId": session, "scanSha256": digest}


def check_assembly_widget(ruc, reviewed, browser, route, result):
    manager, assembly = route["managerId"], route["assembly"]
    browser_id = browser.get("assemblyWidgetId")
    widget_result = result["assemblyWidget"] = {"state": "issues", "domId": browser_id, "manager": manager,
                                                "assembly": assembly, "documents": {}}
    start = reviewed.get("startPageWidget", {})
    pinned_start = ruc.get("startPageWidget")
    if (not isinstance(browser_id, str) or not browser_id or browser_id == browser.get("counterWidgetId")
            or start.get("state") != "matched" or start.get("domId") != browser_id
            or (pinned_start is not None and pinned_start.get("domId") != browser_id)):
        raise TraceIssue("cycle_hmi_assembly_widget", "The HMI report needs the reviewed Assembly6D start-page widget")
    widgets = ruc["widgets"]
    matches = [row for row in widgets if f"{row['contentId']}_{row['id']}" == browser_id]
    compiled = start["compiled"]
    if (len(matches) != 1 or not assembly or compiled["widgetType"] != ASSEMBLY_WIDGET
            or compiled["assembly"] != assembly or compiled["manager"] not in (manager, f"mapp6D::{manager}")):
        raise TraceIssue("cycle_hmi_assembly_route", "The HMI widget must show the cycle's compiled assembly and Traffic Manager")
    widget, = matches
    if (widget["className"] != ASSEMBLY_WIDGET or (widget["assembly"], widget["manager"], widget["path"]) !=
            (compiled["assembly"], compiled["manager"], compiled["content"])):
        raise TraceIssue("cycle_hmi_assembly_route", "The HMI widget differs from the widget read from the cycle RUC")
    client_map = compiled["clientMapUrl"]
    paths = layout_asset_paths(widgets, browser_id)
    if (set(paths) != {"assembly", "trafficManager"} or not isinstance(client_map, str) or not client_map
            or browser.get("startPageMapPath") != client_map
            or (pinned_start is not None and pinned_start.get("compiled") != compiled)):
        raise TraceIssue("cycle_hmi_assembly_route", "The cycle widget needs its verified startup map and both layout paths")
    widget_result.update(content=compiled["content"], clientMapPath=client_map, layoutPaths=paths)
    for phase in ("initial", "reopened"):
        observed = browser[phase]
        startup = observed.get("startPageMap", {})
        layout = observed.get("layout", {})
        assets = layout.get("assets", {})
        if (observed.get("widgetType") != ASSEMBLY_WIDGET or startup.get("state") != "observed"
                or startup.get("path") != client_map or http_status(startup.get("httpStatus")) not in (200, 304)):
            raise TraceIssue("cycle_hmi_assembly_document", f"The {phase} HMI document needs the widget and its startup map")
        if layout.get("state") != "observed" or not integer(layout.get("boundedSvgCount"), 1):
            raise TraceIssue("cycle_hmi_assembly_layout", f"The {phase} HMI document needs a rendered 6D layout")
        statuses = {}
        for role, path in paths.items():
            asset = assets.get(role, {})
            if asset.get("path") != path or http_status(asset.get("httpStatus")) not in (200, 304):
                raise TraceIssue("cycle_hmi_assembly_layout", f"The {phase} HMI document did not load the expected {role} SVG")
            statuses[role] = asset["httpStatus"]
        widget_result["documents"][phase] = {"startPageMapStatus": startup["httpStatus"], "layoutStatuses": statuses}
    widget_result["state"] = "matched"


def captured_layout_assets(smoke, paths, *, code="cycle_hmi_layout_capture"):
    browser = smoke["hmi"]["browser"]
    capture = browser.get("layoutCapture", {})
    owner = capture.get("ownedListener", {})
    if (capture.get("state") != "complete" or not isinstance(owner, dict) or owner not in smoke.get("ownedEndpoints", [])
            or owner.get("protocol") != "tcp" or owner.get("address") != HOST
            or not integer(owner.get("port"), 1) or browser.get("url") != f"http://{HOST}:{owner['port']}/"):
        raise TraceIssue(code, "The HMI report needs SVGs captured from its owned HTTP listener")
    assets = {}
    for role, path in paths.items():
        retained = capture.get("assets", {}).get(role, {})
        digest = retained.get("sha256")
        if (path is None or retained.get("path") != path or http_status(retained.get("status")) != 200
                or not integer(retained.get("bytes"), 1) or not isinstance(digest, str) or not SHA256.fullmatch(digest)):
            raise TraceIssue(code, f"The HMI report needs a complete capture of the {role} SVG")
        assets[role] = retained
    return assets


def check_cycle_mapping_lines(ruc, browser, route, result):
    manager = route["managerId"]
    checked = result["trafficMappings"] = {"state": "issues", "managerId": manager, "ids": [], "documents": {}}
    managers = [row for row in ruc["trafficManagers"]
                if row["manager"] == manager and row["assembly"] == route["assembly"]]
    if len(managers) != 1:
        raise TraceIssue("cycle_hmi_mapping_plan", "Select the compiled Traffic Manager for the cycle assembly")
    try:
        ids = sorted(directed_svg_mapping_ids(managers[0]["edges"]))
    except UnsupportedTrafficMapping as error:
        raise TraceIssue("cycle_hmi_mapping_plan", str(error)) from error
    expected = {"managerId": manager, "ids": ids}
    checked.update(expected)
    if not ids or browser.get("expectedTrafficMappings") != expected:
        raise TraceIssue("cycle_hmi_mapping_plan",
                         "The cycle's compiled one-way mappings must match the plan recorded by requireTrafficMappingLines")

    invalid = []
    for phase in ("initial", "reopened"):
        observed = browser[phase].get("trafficMappings")
        normalized = checked["documents"][phase] = traffic_mapping_observation(observed, expected)
        if (normalized["state"] != "observed" or observed.get("state") != "observed"
                or observed.get("managerId") != manager or observed.get("unverifiedMappings") != []
                or observed["mappings"].keys() != normalized["mappings"].keys()):
            normalized["state"] = "unverified"
            invalid.append(phase)
    if invalid:
        phases = " and ".join(invalid)
        raise TraceIssue("cycle_hmi_mapping_document",
                         f"Compiled one-way mapping lines were not verified in the {phases} HMI document evidence")
    checked["state"] = "matched"


def check_layout_svg_pairing(ruc, smoke, response, result):
    if (type(response.get("schemaVersion")) is not int or response["schemaVersion"] != 1
            or response.get("operation") != "layout_svg_review" or response.get("status") != "complete"):
        result["layoutGeometry"] = {"state": "issues", "assets": {}}
        raise TraceIssue("cycle_hmi_layout_review_invalid", "Supply a completed layout_svg_review JSON response")
    pair_layout_geometry(ruc, smoke, response["result"], result)


def pair_layout_geometry(ruc, smoke, reviewed, result):
    geometry = result["layoutGeometry"] = {"state": "issues", "assets": {}}
    svg, svg_ruc = reviewed["layoutSvgReview"], reviewed["rucReview"]
    if reviewed["evidence"] != "layout_svg_readback" or reviewed["diagnostics"] or svg["state"] != "matched":
        raise TraceIssue("cycle_hmi_layout_review_invalid", "The saved and compiled geometry must match both reviewed SVGs")
    if (svg_ruc["archive"]["sha256"] != ruc["archive"]["sha256"] or svg_ruc["sourceMatched"] is not True
            or any(svg_ruc[key] != ruc[key] for key in ("jobId", "planSha256"))):
        raise TraceIssue("cycle_hmi_layout_package", "The layout SVG review and cycle identify different builds or RUCs")
    widget = result["assemblyWidget"]
    if svg["assemblyId"] != widget["assembly"] or svg["managerId"] != widget["manager"]:
        raise TraceIssue("cycle_hmi_layout_route", "The layout SVG review identifies a different assembly or Traffic Manager")
    if any(key in svg and svg[key].get("sessionId") != smoke.get("sessionId") for key in ("statusCapture", "hmiCapture")):
        raise TraceIssue("cycle_hmi_layout_session", "The layout SVG review and cycle identify different HMI sessions")
    for role, retained in captured_layout_assets(smoke, widget["layoutPaths"]).items():
        digest = retained["sha256"]
        if svg.get("assets", {}).get(role, {}).get("sha256") != digest:
            raise TraceIssue("cycle_hmi_layout_hash", f"The reviewed {role} SVG differs from the SVG captured in the HMI session")
        geometry["assets"][role] = {"path": retained["path"], "sha256": digest}
    if "mappingLineEndpoints" in svg:
        endpoints = svg["mappingLineEndpoints"]
        if endpoints.get("state") != "matched":
            raise TraceIssue("cycle_hmi_layout_review_invalid", "The geometry report's mapping line endpoint review must match")
        geometry["mappingLineEndpoints"] = endpoints
    if "trafficLabels" in svg:
        labels = svg["trafficLabels"]
        if labels.get("state") != "matched":
            raise TraceIssue("cycle_hmi_layout_review_invalid", "The geometry report's traffic label review must match")
        geometry["trafficLabels"] = {key: labels[key] for key in ("state", "checkedLabels", "failedLabels", "maxAxisDeltaMm")}
    geometry.update(state="matched", layoutId=svg["layoutId"], positionToleranceMm=svg["positionToleranceMm"])


def check_cycle_hmi(cycle, trace, ruc, document, result, *, require_session_capture=False,
                    require_hold_through_reopen=False, assembly_route=None, require_traffic_mapping_lines=False,
                    recipe_display=None, verify_recipe_binding=None):
    hmi, witness, reviewed = check_run(document, ruc, trace, result)
    check_session_capture(hmi, cycle, result, require_session_capture)
    identifiers = witness["bindings"]
    check_held_status_identifiers(hmi, identifiers, witness["heartbeatIdentifier"])
    hold = trace["nextHold"]
    if type(hold.get("phase")) is not int or not integer(hold.get("releaseTotal")):
        raise ValueError("The next hold needs integer phase and nonnegative releaseTotal values")
    check_heartbeat(hmi, witness, hold.get("heartbeat"), result)
    continuation = cycle.get("holdContinuation")
    if require_hold_through_reopen and not continuation:
        raise TraceIssue("cycle_hmi_hold_missing", "Capture consecutive held scans through the last direct heartbeat after reopen")
    if continuation:
        after_last = hmi["opcUaAfter"]["samples"][-1]["value"]
        end_heartbeat = continuation["lastHeartbeat"]
        coverage = result["holdCoverage"] = {
            "state": "issues", "lastHoldScan": continuation["lastScan"],
            "lastHoldHeartbeat": end_heartbeat, "directAfterLast": after_last,
        }
        if end_heartbeat < after_last:
            raise TraceIssue("cycle_hmi_hold_coverage", "The held scan window ends before the final direct sample after reopen")
        coverage["state"] = "matched"
    expected = {**cycle["nextHold"], "phase": hold["phase"], "releaseTotal": hold["releaseTotal"]}
    widgets = {hmi["bindingReview"]["domId"]}
    result["status"] = checked = {}
    for role in HELD_STATUS_ROLES:
        checked[role] = check_status_role(hmi, result["packageSha256"], role, identifiers[role], expected[role], widgets)
    if recipe_display is not None:
        if verify_recipe_binding is None:
            raise ValueError("Recipe display review needs a saved and compiled binding check")
        check_recipe_display(hmi, witness, ruc, recipe_display, widgets, result, verify_recipe_binding)
    if assembly_route is not None:
        check_assembly_widget(ruc, reviewed, hmi["browser"], assembly_route, result)
        if require_traffic_mapping_lines:
            check_cycle_mapping_lines(ruc, hmi["browser"], assembly_route, result)


def check_environment_file(path, expected, *, required):
    if expected is None:
        raise TraceIssue("cycle_hmi_environment_file_unbound",
                         "The HMI status response must record the retained workstation package report")
    found = False
    try:
        check_source(path, False)
        found = True
        _, snapshot = json_snapshot(path, ENVIRONMENT_REPORT_LIMIT)
    except FileNotFoundError as error:
        if not found and not required:
            return None
        raise TraceIssue("cycle_hmi_environment_file_missing", "The selected workstation report file is missing") from error
    except (OSError, RecursionError, RuntimeError, ValueError) as error:
        raise TraceIssue("cycle_hmi_environment_file_invalid",
                         f"Could not read the retained workstation report as a regular JSON file. {error}") from error
    if snapshot["sha256"] != expected["sha256"]:
        raise TraceIssue("cycle_hmi_environment_file_mismatch",
                         "The retained workstation report SHA-256 differs from the reviewed RUC and HMI status response")
    return snapshot


def review_cycle_hmi(report, trace, path, *, require_session_capture=False, require_assembly_widget=False,
                     require_traffic_mapping_lines=False,
                     require_hold_through_reopen=False, layout_report_path=None, captured_layout_review=None,
                     status_snapshot=None, environment_report_path=None, review_recipe_binding=None):
    result = report["cycleHmiReview"]
    evidence_path = path
    try:
        if status_snapshot is None:
            status_snapshot = json_snapshot(path, TRACE_LIMIT)
        document, result["statusReport"] = status_snapshot
        ruc = report["rucReview"]
        check_widget = (require_assembly_widget or require_traffic_mapping_lines
                        or layout_report_path is not None or captured_layout_review is not None)
        assembly_route = report["routeReview"] if check_widget else None
        recipe, verify_binding = None, None
        if review_recipe_binding is not None:
            recipe = report["stationReview"]["recipeReadback"]
            verify_binding = partial(check_recipe_display_binding, review_recipe_binding, ruc)
        check_cycle_hmi(report["cycleTraceReview"], trace, ruc, document, result,
                        require_session_capture=require_session_capture, require_hold_through_reopen=require_hold_through_reopen,
                        assembly_route=assembly_route, require_traffic_mapping_lines=require_traffic_mapping_lines,
                        recipe_display=recipe, verify_recipe_binding=verify_binding)
        environment = result.get("environmentReport")
        if environment_report_path is not None or environment is not None:
            evidence_path = environment_report_path or Path(result["statusReport"]["path"]).with_name(
                RETAINED_ENVIRONMENT_REPORT.name)
            snapshot = check_environment_file(evidence_path, environment, required=environment_report_path is not None)
            if snapshot is not None:
                result["environmentReportFile"] = snapshot
            evidence_path = path
        if preflight := ruc.get("simulationPreflightReport"):
            evidence_path = Path(result["statusReport"]["path"]).with_name(RETAINED_SIMULATION_PREFLIGHT_REPORT.name)
            result["simulationPreflightReportFile"] = check_simulation_preflight_receipt(evidence_path, preflight)
            evidence_path = path
        if layout_report_path is not None:
            evidence_path = layout_report_path
            reviewed, result["layoutSvgReport"] = json_snapshot(layout_report_path, TRACE_LIMIT)
            check_layout_svg_pairing(ruc, document["result"]["arsimSmoke"], reviewed, result)
        elif captured_layout_review is not None:
            reviewed = captured_layout_review(status_snapshot=status_snapshot)
            svg = report["layoutSvgReview"] = reviewed["layoutSvgReview"]
            if diagnostics := reviewed["diagnostics"]:
                result["layoutGeometry"] = {"state": svg["state"], "assets": {}}
                result["state"] = "issues" if any(row["severity"] == "error" for row in diagnostics) else "incomplete"
                report["diagnostics"].extend(diagnostics)
                return
            pair_layout_geometry(ruc, document["result"]["arsimSmoke"], reviewed, result)
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        code = error.code if isinstance(error, TraceIssue) else "cycle_hmi_invalid"
        message = str(error) if isinstance(error, (OSError, RuntimeError, ValueError)) else "The status or cycle evidence has missing or malformed fields"
        result["state"] = "issues"
        report["diagnostics"].append({"scope": "cycle_hmi", "severity": "error", "code": code,
                                      "path": evidence_path.as_posix(), "message": message})
    else:
        result["state"] = "matched"
        report["evidence"] = "cycle_hmi_readback"
