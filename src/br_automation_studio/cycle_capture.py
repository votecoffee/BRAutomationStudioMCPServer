"""Read a column-mapped scan capture for the cycle trace reviewer."""

import csv
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import re

from .monitor_queue import QUEUE_FIELDS, QUEUE_FLAGS, validate_queue_request
from .mptraffic_definition import NONE
from .station_trace import (
    FLAGS, MONITOR_CHECKPOINTS, POSITION_FIELDS, POSITION_IDENTIFIERS, POSITION_TIME, RELEASE_MOTION_FIELDS,
    SCAN_TIME, TRACE_LIMIT, TraceIssue, integer,
)


HOLD_RELEASE_TOTAL = "hold.releaseTotal"
HOLD_HMI = ("hold.phase", HOLD_RELEASE_TOTAL, "hold.heartbeat")
INSPECTION_MOTION = tuple(f"inspection.{field}" for field in RELEASE_MOTION_FIELDS)
RECIPE_FIELDS = ("sampleScan", "shuttleId", "active", "name", "productLabel")
RECIPE_COLUMNS = tuple(f"inspection.recipeObservation.{field}" for field in RECIPE_FIELDS)
RETURN_RECIPE_COLUMNS = tuple(f"return.recipeObservation.{field}" for field in RECIPE_FIELDS)
HOLD_RECIPE_COLUMNS = tuple(f"hold.recipeObservation.{field}" for field in RECIPE_FIELDS)
POSITION_COLUMNS = tuple(f"{phase}.{field}" for phase in ("inspection", "return", "hold")
                         for field in (*POSITION_FIELDS, POSITION_TIME))
RESULT = ("requestId", "shuttleId", "acknowledged", "approved")
DETECTION = ("sequence", "station", "shuttleId", "event")
FIELDS = {
    "scan",
    "inspection.requestId", "inspection.selectedShuttleId", "inspection.statusId", "inspection.resultPresent",
    *(f"inspection.{flag}" for flag in FLAGS),
    *(f"inspection.result.{key}" for key in RESULT),
    "return.sourceHealthy", "return.occupyingShuttleId", "return.monitorHealthy", "return.error", "return.statusId",
    *(f"{leg}.detection.{key}" for leg in ("inspection", "return") for key in DETECTION),
    "hold.station", "hold.requestId", "hold.shuttleId", "hold.held", "hold.release", "hold.resultAccepted",
}
DECIMAL_INTEGER = re.compile(r"[+-]?[0-9]{1,20}(?:\.0{1,32})?", re.ASCII)
CHART_TIME = re.compile(r"[+-]?[0-9]{1,20}(?:\.[0-9]{1,32})?", re.ASCII)
CHART_HEADER = re.compile(
    r'% TYPE=CHART-DATA-ASCII V=2\.0 TITLE="([^"\x00]+)" XUNIT="[^"]*" YUNIT="[^"]*" '
    r'FORMULA="[^"]*" ROWS=([0-9]{1,9}) COLS=2 COLSEP="COMMA" *,'
)


def chart_table(text):
    """Yield the stored AS chart values after checking signal alignment."""
    stream = StringIO(text.removesuffix("\x00"), newline="")
    titles, counts = [], set()
    while True:
        offset = stream.tell()
        line = stream.readline()
        if not line.startswith("%"):
            stream.seek(offset)
            break
        match = CHART_HEADER.fullmatch(line.rstrip("\r\n"))
        if match is None:
            raise ValueError("Expected AS CHART-DATA-ASCII V2.0 comma-separated timestamp/value metadata")
        titles.append(match[1])
        counts.add(int(match[2]))
    if not titles or len(counts) != 1 or 0 in counts:
        raise ValueError("AS chart signals need a single positive declared sample count")
    yield titles
    expected = counts.pop()
    previous = None
    count = 0
    for record, row in enumerate(csv.reader(stream, strict=True), 1):
        if len(row) != 2 * len(titles) + 1 or row[-1] != "":
            raise ValueError(f"AS chart sample {record} needs one timestamp/value pair per signal and a trailing comma")
        timestamps = row[:-1:2]
        timestamp = timestamps[0]
        if any(value != timestamp for value in timestamps) or not CHART_TIME.fullmatch(timestamp):
            raise TraceIssue("cycle_capture_time_alignment", f"AS chart signal timestamps differ or are invalid at sample {record}")
        moment = Decimal(timestamp)
        if previous is not None and moment <= previous:
            raise TraceIssue("cycle_capture_time_alignment", f"AS chart timestamp does not increase at sample {record}")
        previous = moment
        count += 1
        yield row[1:-1:2]
    if count != expected:
        raise TraceIssue("cycle_capture_count_mismatch", f"AS chart declares {expected} samples and contains {count}")


def interval(capture, key):
    scans = capture.get(key)
    if (not isinstance(scans, list) or len(scans) != 2 or not all(integer(scan) for scan in scans)
            or scans[0] > scans[1]):
        raise ValueError(f"scanCapture.{key} needs inclusive first and last PLC scan indexes")
    return scans


def string_map(value, label):
    if not isinstance(value, dict) or not all(key and isinstance(item, str) and item.strip()
                                             for key, item in value.items()):
        raise ValueError(f"scanCapture.{label} needs a mapping of nonempty strings")
    return value


class Sample:
    def __init__(self, header, cells, columns, record, project_events):
        self.cells = dict(zip(header, cells))
        self.columns = columns
        self.record = record
        self.project_events = project_events

    def get(self, role):
        return self.cells[self.columns.get(role, role)]

    def number(self, role):
        raw = self.get(role)
        if not DECIMAL_INTEGER.fullmatch(raw):
            raise ValueError(f"Scan sample {self.record} needs a decimal integer for {role}")
        return int(raw.partition(".")[0])

    def flag(self, role):
        raw = self.get(role).lower()
        if raw in ("true", "false"):
            return raw == "true"
        if DECIMAL_INTEGER.fullmatch(raw):
            value = int(raw.partition(".")[0])
            if value in (0, 1):
                return bool(value)
        raise ValueError(f"Scan sample {self.record} needs a Boolean for {role}")

    def label(self, role, names):
        raw = self.get(role)
        if names is not None and raw not in names:
            raise ValueError(f"Scan sample {self.record} has no label mapping for {role} value {raw!r}")
        translated = raw if names is None else names[raw]
        if not translated.strip() or DECIMAL_INTEGER.fullmatch(translated):
            raise ValueError(f"Scan sample {self.record} needs a named value for {role}")
        return translated

    def event(self, role, names):
        if self.project_events is None:
            return self.label(role, names)
        raw = self.get(role)
        key = int(raw.partition(".")[0]) if DECIMAL_INTEGER.fullmatch(raw) else raw.casefold()
        event = self.project_events.get(key)
        if event is None or event == NONE:
            raise TraceIssue("cycle_capture_event_code_invalid",
                             f"Scan sample {self.record} {role} has no consumed MpTraffic detection for {raw!r}")
        return event

    def detections(self, leg, slots, stations, events):
        observed = []
        for slot in range(1, slots + 1):
            prefix = f"{leg}.detection{slot if slot > 1 else ''}"
            sequence = self.number(f"{prefix}.sequence")
            if sequence != 0:
                observed.append({"sequence": sequence, "station": self.label(f"{prefix}.station", stations),
                                 "shuttleId": self.number(f"{prefix}.shuttleId"),
                                 "event": self.event(f"{prefix}.event", events)})
        return observed

    def inspection(self, scan, slots, stations, events):
        row = {"scan": scan, "requestId": self.number("inspection.requestId"),
               "selectedShuttleId": self.number("inspection.selectedShuttleId") or None,
               "detections": self.detections("inspection", slots, stations, events)}
        row.update({flag: self.flag(f"inspection.{flag}") for flag in FLAGS})
        if row["error"] or row["releaseAborted"]:
            row["statusId"] = self.number("inspection.statusId")
        if self.flag("inspection.resultPresent"):
            row["inspectionResult"] = {
                "requestId": self.number("inspection.result.requestId"),
                "shuttleId": self.number("inspection.result.shuttleId"),
                "acknowledged": self.flag("inspection.result.acknowledged"),
                "approved": self.flag("inspection.result.approved"),
            }
        return row

    def recipe_observation(self, roles):
        values = {}
        for role in roles:
            field = role.rpartition(".")[2]
            raw = self.get(role)
            if raw == "":
                continue
            if field in ("sampleScan", "shuttleId"):
                values[field] = self.number(role)
            elif field == "active":
                values[field] = self.flag(role)
            else:
                values[field] = raw
        return values

    def returned(self, scan, slots, stations, events):
        row = {"scan": scan, "occupyingShuttleId": self.number("return.occupyingShuttleId") or None,
               "detections": self.detections("return", slots, stations, events)}
        row.update({flag: self.flag(f"return.{flag}") for flag in ("sourceHealthy", "monitorHealthy", "error")})
        if row["error"]:
            row["statusId"] = self.number("return.statusId")
        return row

    def monitor_queue(self, leg):
        return {field: self.flag(f"{leg}.{field}") if field in QUEUE_FLAGS else self.number(f"{leg}.{field}")
                for field in QUEUE_FIELDS}

    def position(self, phase, roles):
        values = {role.partition(".")[2]: self.get(role) for role in roles if role.startswith(f"{phase}.")}
        for name in (*POSITION_IDENTIFIERS, POSITION_TIME):
            if values.get(name) not in (None, ""):
                values[name] = self.number(f"{phase}.{name}")
        if values.get("positionValid") not in (None, ""):
            values["positionValid"] = self.flag(f"{phase}.positionValid")
        return values

    def hold(self, scan, stations, status_fields, recipe_roles=()):
        row = {"scan": scan, "station": self.label("hold.station", stations),
               "requestId": self.number("hold.requestId"), "shuttleId": self.number("hold.shuttleId")}
        row.update({flag: self.flag(f"hold.{flag}") for flag in ("held", "release", "resultAccepted")})
        row.update({role.partition(".")[2]: self.number(role) for role in status_fields})
        if recipe_roles:
            row["recipeObservation"] = self.recipe_observation(recipe_roles)
        return row


def anchored_monitor_window(leg, rows, field):
    before, after = MONITOR_CHECKPOINTS
    start, end = rows[0][before], rows[-1][after]
    if field in leg and (not integer(leg[field]) or leg[field] != start):
        raise TraceIssue("cycle_capture_monitor_baseline_mismatch",
                         f"{field} differs from the captured baseline at PLC scan {rows[0]['scan']}")
    return {**leg, field: start, "scans": rows}, {"start": start, "end": end}


def scan_hold_range(capture):
    first = capture.get("nextHoldScan")
    if not integer(first):
        raise ValueError("scanCapture.nextHoldScan needs the observed PLC scan index")
    last = capture.get("holdThroughScan", first)
    if "holdThroughScan" in capture and last != "last" and not integer(last, first + 1):
        raise ValueError("scanCapture.holdThroughScan must be an integer after nextHoldScan or 'last'")
    return first, last


def materialize_cycle(trace, path, summary, *, read_project_events=None, verify_release_total=False,
                      verify_scan_clock=False, verify_recipe_at_release=False, verify_recipe_at_next_hold=False,
                      verify_recipe_through_hold=False, verify_recipe_through_transfer=False,
                      verify_recipe_from_result=False, verify_recipe_during_inspection=False):
    capture = trace.get("scanCapture") if isinstance(trace, dict) else None
    if not isinstance(capture, dict):
        raise ValueError("A CSV input needs a scanCapture object in the cycle trace")
    leg, returned = trace.get("inspectionLeg"), trace.get("returnLeg")
    if (not isinstance(leg, dict) or not isinstance(returned, dict)
            or "scans" in leg or "scans" in returned or "nextHold" in trace or "holdContinuation" in trace):
        raise ValueError("Select scan-file rows or JSON scan arrays and hold observations, using only one source")
    start, end = interval(capture, "inspectionScans")
    return_start, return_end = interval(capture, "returnScans")
    hold_scan, hold_end = scan_hold_range(capture)
    extended_hold = "holdThroughScan" in capture
    hold_through_last = hold_end == "last"
    format_name = capture.get("format", "csv")
    delimiter = capture.get("delimiter", ",")
    if format_name not in ("csv", "as-chart"):
        raise ValueError("scanCapture.format must be csv or as-chart")
    if delimiter not in (",", ";", "\t") or (format_name == "as-chart" and delimiter != ","):
        raise ValueError("Use comma, semicolon or tab for CSV and comma for AS charts")
    columns = string_map(capture.get("columns", {}), "columns")
    stations, events = (string_map(capture[key], key) if key in capture else None
                        for key in ("stationNames", "eventNames"))
    with path.open("rb") as stream:
        raw = stream.read(TRACE_LIMIT + 1)
    if len(raw) > TRACE_LIMIT:
        raise ValueError(f"CSV input exceeds {TRACE_LIMIT} bytes")
    digest = sha256(raw).hexdigest()
    summary.update(path=str(path.resolve()), bytes=len(raw), sha256=digest, format=format_name, delimiter=delimiter)
    if capture.get("sha256") != digest:
        raise TraceIssue("cycle_capture_hash_mismatch", "The CSV hash differs from its cycle trace descriptor")
    project_events = None
    encoding = capture.get("eventEncoding", "capture")
    if encoding == "project-mptraffic":
        if events is not None:
            raise ValueError("Use either project-mptraffic eventEncoding or eventNames")
        if read_project_events is None:
            raise ValueError("Project event encoding requires the verified saved build")
        codes, summary["eventEncoding"] = read_project_events()
        project_events = {**codes, **{label.casefold(): label for label in codes.values()}}
    elif encoding != "capture":
        raise ValueError("scanCapture.eventEncoding must be project-mptraffic or capture")
    decoded = raw.decode("utf-8-sig")
    reader = (chart_table(decoded) if format_name == "as-chart"
              else csv.reader(StringIO(decoded, newline=""), delimiter=delimiter, strict=True))
    header = next(reader, [])
    slots = capture.get("detectionSlots", {})
    if (not isinstance(slots, dict) or set(slots) - {"inspection", "return"}
            or not all(integer(value, 1) and value <= len(header) // len(DETECTION) for value in slots.values())):
        raise ValueError("scanCapture.detectionSlots needs positive counts for inspection or return supported by the capture")
    required = FIELDS | {f"{leg}.detection{slot}.{key}" for leg, count in slots.items()
                         for slot in range(2, count + 1) for key in DETECTION}
    checkpoints = capture.get("monitorCheckpoints", False)
    if type(checkpoints) is not bool:
        raise ValueError("scanCapture.monitorCheckpoints must be a Boolean")
    if checkpoints:
        required.update(f"{phase}.{field}" for phase in ("inspection", "return") for field in MONITOR_CHECKPOINTS)
    queue = "monitorQueue" in capture
    if queue:
        validate_queue_request(capture["monitorQueue"], checkpoints)
        required.update(f"{phase}.{field}" for phase in ("inspection", "return") for field in QUEUE_FIELDS)
    scan_time_column = columns.get(SCAN_TIME, SCAN_TIME)
    read_scan_time = verify_scan_clock and scan_time_column in header
    if read_scan_time:
        required.add(SCAN_TIME)
    known_optional = {SCAN_TIME, *HOLD_HMI, *INSPECTION_MOTION, *POSITION_COLUMNS, *RECIPE_COLUMNS,
                      *RETURN_RECIPE_COLUMNS, *HOLD_RECIPE_COLUMNS}
    if set(columns) - (required | known_optional):
        raise ValueError("scanCapture.columns refers to an unknown scan field")
    motion_columns = {role: columns.get(role, role) for role in INSPECTION_MOTION if role in columns or role in header}
    position_columns = {role: columns.get(role, role) for role in POSITION_COLUMNS if role in columns or role in header}
    recipe_roles = []
    read_inspection_recipe = verify_recipe_during_inspection or verify_recipe_from_result or verify_recipe_at_release
    if read_inspection_recipe or verify_recipe_through_transfer:
        recipe_roles.extend(RECIPE_COLUMNS)
    if verify_recipe_through_transfer:
        recipe_roles.extend(RETURN_RECIPE_COLUMNS)
    if verify_recipe_at_next_hold or verify_recipe_through_hold or verify_recipe_through_transfer:
        recipe_roles.extend(HOLD_RECIPE_COLUMNS)
    recipe_columns = {role: columns.get(role, role) for role in recipe_roles if role in columns or role in header}
    release_recipe_roles = [role for role in recipe_columns if role.startswith("inspection.")]
    return_recipe_roles = [role for role in recipe_columns if role.startswith("return.")]
    hold_recipe_roles = [role for role in recipe_columns if role.startswith("hold.")]
    required.update(motion_columns)
    fields = {columns.get(role, role) for role in required}
    detect_status = ("hold.phase", "hold.heartbeat") if verify_release_total else HOLD_HMI
    status_fields = HOLD_HMI if extended_hold or any(columns.get(role, role) in header for role in detect_status) else ()
    if verify_release_total and not status_fields:
        status_fields = (HOLD_RELEASE_TOTAL,)
    wanted = fields | {columns.get(role, role) for role in status_fields}
    if len(fields) != len(required) or len(wanted) != len(required) + len(status_fields):
        raise ValueError("Each scan field needs a distinct CSV column")
    position_sources = {(column, role.partition(".")[2]) for role, column in position_columns.items()}
    position_headers = set(position_columns.values())
    if position_headers & wanted or len(position_sources) != len(position_headers):
        raise ValueError("A CSV position column can be shared across phases only for the same position field")
    wanted.update(position_headers)
    recipe_sources = {(column, role.rpartition(".")[2]) for role, column in recipe_columns.items()}
    recipe_headers = set(recipe_columns.values())
    if recipe_headers & wanted or len(recipe_sources) != len(recipe_headers):
        raise ValueError("A CSV recipe column can be shared across phases only for the same recipe field")
    wanted.update(recipe_headers)
    if not header or not all(column.strip() for column in header) or len(set(header)) != len(header):
        raise ValueError("The CSV header needs distinct nonempty column names")
    if missing := wanted.difference(header):
        raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")
    if motion_columns:
        summary["releaseMotionColumns"] = motion_columns
    if recipe_columns:
        summary["recipeObservationColumns"] = recipe_columns
    if position_columns:
        summary["positionColumns"] = position_columns
    if verify_scan_clock:
        summary["scanTimeColumn"] = scan_time_column

    outbound_rows, return_rows, hold = [], [], None
    held_rows = []
    boundaries = {start, end, return_start, return_end, hold_scan}
    if not hold_through_last:
        boundaries.add(hold_end)
    previous, records = -1, 0
    release_seen = False
    for record, cells in enumerate(reader, 1):
        if len(cells) != len(header):
            raise ValueError(f"Scan sample {record} does not match the header width")
        row = Sample(header, cells, columns, record, project_events)
        scan = row.number("scan")
        if scan <= previous:
            raise TraceIssue("cycle_capture_scan_order", f"PLC scan {scan} at sample {record} does not follow {previous}")
        previous = scan
        records += 1
        boundaries.discard(scan)
        time_sample = {}
        if read_scan_time and start <= scan <= hold_scan and (raw_time := row.get(SCAN_TIME)) != "":
            time_sample[SCAN_TIME] = row.number(SCAN_TIME) if DECIMAL_INTEGER.fullmatch(raw_time) else raw_time
        if start <= scan <= end:
            outbound = row.inspection(scan, slots.get("inspection", 1), stations, events)
            outbound.update(time_sample)
            if verify_release_total:
                outbound["releaseTotal"] = row.number(HOLD_RELEASE_TOTAL)
            outbound.update({role.partition(".")[2]: row.get(role) for role in motion_columns})
            release_seen |= outbound["release"]
            if release_recipe_roles and (read_inspection_recipe or release_seen):
                outbound["recipeObservation"] = row.recipe_observation(release_recipe_roles)
            outbound.update(row.position("inspection", position_columns))
            if checkpoints:
                outbound.update({field: row.number(f"inspection.{field}") for field in MONITOR_CHECKPOINTS})
            if queue:
                outbound["monitorQueue"] = row.monitor_queue("inspection")
            outbound_rows.append(outbound)
        if return_start <= scan <= return_end:
            inbound = row.returned(scan, slots.get("return", 1), stations, events)
            inbound.update(time_sample)
            if verify_release_total and scan <= hold_scan:
                inbound["releaseTotal"] = row.number(HOLD_RELEASE_TOTAL)
            if return_recipe_roles and release_seen and scan <= hold_scan:
                inbound["recipeObservation"] = row.recipe_observation(return_recipe_roles)
            inbound.update(row.position("return", position_columns))
            if checkpoints:
                inbound.update({field: row.number(f"return.{field}") for field in MONITOR_CHECKPOINTS})
            if queue:
                inbound["monitorQueue"] = row.monitor_queue("return")
            return_rows.append(inbound)
        if scan == hold_scan:
            hold = row.hold(scan, stations, status_fields, hold_recipe_roles)
            hold.update(time_sample)
            hold.update(row.position("hold", position_columns))
        elif hold_scan < scan and (hold_through_last or scan <= hold_end):
            held_rows.append(row.hold(scan, stations, status_fields, hold_recipe_roles if verify_recipe_through_hold else ()))
    summary.update(records=records, inspectionScans=[start, end], returnScans=[return_start, return_end],
                   nextHoldScan=hold_scan)
    if boundaries:
        missing_scans = ", ".join(str(scan) for scan in sorted(boundaries))
        raise TraceIssue("cycle_capture_boundary_missing", f"CSV is missing selected scan indexes {missing_scans}", "warning")
    leg, returned = {**leg, "scans": outbound_rows}, {**returned, "scans": return_rows}
    if checkpoints:
        leg, inspection_sequence = anchored_monitor_window(leg, outbound_rows, "monitorSequenceBeforeRelease")
        returned, return_sequence = anchored_monitor_window(returned, return_rows, "monitorSequenceAtStart")
        summary["monitorSequences"] = {"inspection": inspection_sequence, "return": return_sequence}
    normalized = {**trace, "inspectionLeg": leg, "returnLeg": returned, "nextHold": hold}
    if extended_hold:
        if hold_through_last:
            if not held_rows:
                raise TraceIssue("cycle_capture_hold_end_missing", "The scan file ends at the first held request", "warning")
            hold_end = previous
            summary["holdThroughScanSource"] = "last_recorded_scan"
        summary["holdThroughScan"] = hold_end
        normalized["holdContinuation"] = {"throughScan": hold_end, "scans": held_rows}
    return normalized
