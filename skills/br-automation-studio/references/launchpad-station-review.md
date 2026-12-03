# Read station paths and LaunchPad model waits

Use `launchpad_station_review` to turn a matched LaunchPad cycle into paths between consecutive stations. Run it with the same inputs as [LaunchPad route review](launchpad-route-review.md). A leg includes its source Station, any intervening Waypoints, and the next Station. The final leg follows the return marker through to its station destination.

Use the [inspection trace review](station-trace-review.md) with a retained compiled job when checking recorded inspection results, Release and destination arrival for one of those legs.

## Run the review

Discover the request with `br-studio operation-help launchpad_station_review`. Start with the route review request and set `operation` to `launchpad_station_review`. Retain the original `.lpj` and its decoded JSON readback. Use `nameMap` if names changed on import. Add `jobDirectory` when reviewing a source-matched RUC, then run `br-studio run --request station-review.json --format markdown`.

## Read the result

- `routeReview` compares the typed directed edges with the selected manager. `stationReview.legs` is populated when the route matches. Each leg keeps the saved geometry names and imported names, and identifies whether it crosses the terminal return marker.
- Each leg's `modelProcess` describes its **source station**. The report retains the ordered Wait entries, raw `dwell_time` values, `fixed_dwell_time` flag, and recipe-node ID. The return marker provides the last edge. It does not add a process step at the starting station.
- The supported process shape is the Wait array observed in LaunchPad 1.4. An explicitly empty array is readable. Missing fields, malformed durations or unfamiliar steps produce an unverified process while preserving the matched paths. No conversion or total is applied to the raw durations.

Use [LaunchPad recovery review](launchpad-recovery-review.md) to check the station declarations before the first recovery test. Follow the [motion parameter review](launchpad-motion-review.md) to inspect the assembly caps and modeled exit values before reviewing PLC release settings.

## Verify the native recipe

In the target Automation Studio project, record the manager's linked recipe and product label, the Process and Transition at each station, and the effective Next station. Use the imported station names from the station review. For a fixed inspection recipe, the inspection station uses a User-defined process and Next transition. The path report identifies intermediate waypoints and the destination station. [B&R mapp 6D recipe management](https://help.br-automation.com/#/en/4/motion/mapp_6d/konzept/traffic_manager/recipe_management.html)

### Compare a recorded fixed recipe

With br-studio 0.140.0 or later, first run `launchpad_station_review` and copy `stationReview.recipeReadbackTarget` into the `target` object below. Use the same saved or compiled review inputs when comparing the record. The target includes the project read-set SHA-256, the LaunchPad save and readback hashes, and the RUC SHA-256 when reviewing a build.

```json
{
  "schemaVersion": 1,
  "source": "operator",
  "target": {},
  "recipeName": "Inspection",
  "productLabel": "InspectionPart",
  "inspectionStation": "Load",
  "stations": [
    {"station": "Load", "process": "User-defined", "transition": "Next", "nextStation": "Inspect"},
    {"station": "Inspect", "process": "Wait", "transition": "Next", "nextStation": "Load"}
  ]
}
```

Record the product label as text and use `source: synthetic` for modeled records. Save the record as JSON and supply its path as `recipeReadback`. Read `stationReview.recipeReadback` for the receipt SHA-256 and each station comparison. The check requires every reviewed station, the Next transitions, the expected destinations and the User-defined inspection process. The other recorded processes and the product label are retained for review. The evidence comes from the record. Use the matched simulator to verify recipe activation, the PLC release, and fresh arrival for the same shuttle.
