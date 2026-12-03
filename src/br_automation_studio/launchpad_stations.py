"""Read the station-to-station legs and LaunchPad model processes of a matched cycle."""

from math import isfinite

from .json_io import json_snapshot


RECIPE_READBACK_LIMIT = 1024 * 1024


def model_process(node):
    fixed = node.get("fixed_dwell_time")
    fixed = fixed if type(fixed) is bool else None
    items = node.get("process_steps")
    steps = []
    verified = fixed is not None and isinstance(items, list)
    if isinstance(items, list):
        for item in items:
            item = item if isinstance(item, dict) else {}
            kind = item.get("type")
            raw = item.get("dwell_time")
            numeric = type(raw) is int or (type(raw) is float and isfinite(raw))
            dwell = raw if numeric else None
            steps.append({"type": kind if isinstance(kind, str) else None, "dwellTimeRaw": dwell})
            verified &= kind == "Wait" and dwell is not None and dwell >= 0
    return {"state": "read" if verified else "unverified", "recipeNodeId": node["recipe_id"],
            "fixedDwellTime": fixed, "steps": steps}


def station_legs(objects, renamed):
    stations = [index for index, obj in enumerate(objects) if obj["type"] == "Station"]
    legs = []
    for start, end in zip(stations, stations[1:] + stations[:1]):
        wraps = end <= start
        path = objects[start:] + objects[:end + 1] if wraps else objects[start:end + 1]
        legs.append({
            "path": [{"name": obj["name"], "importedName": renamed[obj["name"]], "type": obj["type"]} for obj in path],
            "wrapsReturnMarker": wraps,
            "modelProcess": objects[start]["modelProcess"],
        })
    return legs


def fixed_recipe_readback(path, target, legs):
    review = {"state": "unverified", "receipt": None}
    expected = {leg["path"][0]["importedName"]: leg["path"][-1]["importedName"] for leg in legs}
    try:
        document, review["receipt"] = json_snapshot(path, RECIPE_READBACK_LIMIT)
        if (not isinstance(document, dict) or type(document.get("schemaVersion")) is not int
                or document["schemaVersion"] != 1):
            raise ValueError("Select a schemaVersion 1 fixed recipe readback")
        if document["source"] not in ("operator", "synthetic"):
            raise ValueError("The recipe readback source must be operator or synthetic")
        recipe, label, inspection = (document[key] for key in ("recipeName", "productLabel", "inspectionStation"))
        if not all(isinstance(value, str) and value.strip() for value in (recipe, label, inspection)):
            raise ValueError("Record the recipe name, product label and inspection station")
        if not isinstance(document.get("stations"), list) or not isinstance(document.get("target"), dict):
            raise ValueError("Record the target object and station list")
        observed = {}
        for row in document["stations"]:
            station, process, transition, destination = (row[key] for key in ("station", "process", "transition",
                                                                               "nextStation"))
            if not all(isinstance(value, str) and value.strip() for value in (station, process, transition, destination)):
                raise ValueError("Each recipe station needs a name, process, transition and next station")
            if station in observed:
                raise ValueError(f"The recipe readback repeats station {station!r}")
            observed[station] = {"process": process, "transition": transition, "nextStation": destination}
    except (AttributeError, KeyError, OSError, RecursionError, RuntimeError, TypeError, ValueError) as error:
        return review, [("launchpad_recipe_readback_invalid", f"Could not read the fixed recipe observations. {error}")]

    if document["target"] != target:
        return review, [("launchpad_recipe_target_mismatch",
                         "The recipe readback target differs from the selected project and reviewed route")]

    issues = []
    if inspection not in expected:
        issues.append(("launchpad_recipe_station_mismatch", f"Inspection station {inspection!r} is outside the reviewed cycle"))
    extras = sorted(observed.keys() - expected.keys())
    if extras:
        issues.append(("launchpad_recipe_station_mismatch", f"Additional stations in the recorded recipe ({', '.join(extras)})"))
    checks = []
    for station, destination in expected.items():
        actual = observed.get(station)
        expected_process = "User-defined" if station == inspection else None
        if actual is None:
            mismatches = ["station"]
        else:
            mismatches = [key for key, value in (("transition", "Next"), ("nextStation", destination),
                                                 ("process", expected_process)) if value is not None and actual[key] != value]
        if mismatches:
            issues.append(("launchpad_recipe_station_mismatch",
                           f"Recorded recipe station {station!r} differs in {', '.join(mismatches)}"))
        checks.append({"station": station, "expectedNextStation": destination, "observed": actual,
                       "expectedProcess": expected_process, "mismatchedFields": mismatches})
    review.update(state="issues" if issues else "matched", source=document["source"], recipeName=recipe,
                  productLabel=label, inspectionStation=inspection, stations=checks, extraStations=extras)
    return review, issues
