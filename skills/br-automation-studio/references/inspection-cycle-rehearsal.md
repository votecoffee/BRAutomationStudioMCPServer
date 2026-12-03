# Rehearse one ACOPOS 6D inspection cycle with its HMI

Use this workflow with br-studio 0.118.0 or later for a saved AS4 PC simulation project, a two-station LaunchPad route and a PLC-hosted mapp View page. Work in one run directory with a reviewed project and build as inputs. Keep installation paths, project identifiers and captures in the local run directory.

## Qualify the project and build

1. Check the installed packages and simulator with `simulation_environment`. Run `simulation_preflight` with the exact configuration, CPU, target mapp 6D family and native LaunchPad export. Record the saved project and export identity. Review the selected `McAcp6D` and `MpTraffic` declarations for the adapter signals being captured. [Simulation preflight](simulation-preflight.md)
2. Compare the LaunchPad save and decoded readback with the native export. After import, verify the saved Traffic Manager, linked assembly and the two station paths. Record the imported station names and retain the name map if the import changed any identifiers. [Export and route review](launchpad-route-review.md)
3. Use the same project and route inputs for `build_plan` and `build_execute`. Pin `launchPadWidgetId` if the default page should show the reviewed route. Enable the build checks needed for the evidence selected below. Retain `plan.json`, `job.json`, `builder.log`, the RUC and `launchpad/` inputs in the build directory. Use the native job status and RUC readback to assess a warnings-only build. With br-studio 0.139.0 or later, supply `launchPadExportReport` in both build requests if the handoff should include the original export review response. [Native build](native-build.md) · [RUC review](ruc-review.md)
4. Confirm the compiled default page, widget links, read-only status bindings and `6DData` file device. For the scan producer, record the PLC task scan, inspection result identity and Release, the consumed outbound and return monitor events, and the next held request through the post-reopen window. [Bindings](ruc-binding-review.md) · [File device](layout-device-review.md) · [Required scan columns](cycle-scan-capture.md#bind-the-scan-file)

## Keep one directory for the run

Copy the JSON examples into the names shown. Replace the example paths, IDs, status integers and scan numbers with values from the selected project and run. Relative paths resolve from each request file. Keep `session/` outside `project/` and `build/`. That session directory must be new when the status command starts.

```text
run/
  project/Example.apj
  build/                           Retained native job, RUC and launchpad/ inputs
  status-bindings.json
  status-request.json
  session/
    status-response.json
    session.json
    scan-capture.csv
    layout-assets/assembly.svg
    layout-assets/trafficManager.svg
  cycle-trace.json
  cycle-request.json
  cycle-response.json
```

## Capture the HMI and cycle together

Select the four read-only status bindings for the **next** held request at the starting station after return. Set their expected integers for a deterministic rehearsal and select a separate read-only heartbeat that advances through the capture. Use the compiled identifiers. In these requests, `widgetId` means the widget ID within its content, whereas `assemblyWidgetId` is the full `ContentId_WidgetId` DOM ID. [Status smoke setup](arsim-status-smoke.md#select-the-expected-status)

Save the [status binding example](../../../examples/inspection-cycle/status-bindings.json) as `status-bindings.json`. With br-studio 0.128.0 or later, use `statusBindingFile` in both build requests to pin the four role mappings before starting ARsim. Keep each role's widget and PLC source consistent across build and rehearsal. Update `expectedValue` for the held request in the current run. [Pin the held-status bindings](native-build.md#pin-the-held-status-bindings)

```json
{
  "schemaVersion": 1,
  "bindings": [
    {"widgetId": "RequestValue", "stringIdentifier": "::Status:RequestId", "expectedValue": 18, "role": "requestId"},
    {"widgetId": "ShuttleValue", "stringIdentifier": "::Status:ShuttleId", "expectedValue": 7, "role": "shuttleId"},
    {"widgetId": "PhaseValue", "stringIdentifier": "::Status:Phase", "expectedValue": 10, "role": "phase"},
    {"widgetId": "ReleaseValue", "stringIdentifier": "::Status:ReleaseTotal", "expectedValue": 4, "role": "releaseTotal"}
  ]
}
```

Save as `status-request.json`. The PVI and Chrome paths are examples. Use actual installed executables and timing budgets that cover your test.

```json
{
  "schemaVersion": 1,
  "workspace": "inspection-rehearsal",
  "operation": "arsim_status_smoke",
  "arguments": {
    "project": "project/Example.apj",
    "jobDirectory": "build",
    "pviTransfer": "C:/Tools/PVI/PVITransfer.exe",
    "sessionDirectory": "session",
    "browserExecutable": "C:/Tools/Chrome/chrome.exe",
    "visualizationId": "Overview",
    "contentId": "Main",
    "widgetId": "HeartbeatValue",
    "stringIdentifier": "::Status:Heartbeat",
    "statusBindingFile": "status-bindings.json",
    "assemblyWidgetId": "Main_AssemblyOverview",
    "requireStartPage": true,
    "requireTrafficMappingLines": true,
    "captureLayoutAssets": true,
    "scanCaptureFile": "cycle.csv",
    "timeoutSeconds": 90,
    "opcUaTimeoutSeconds": 120,
    "browserTimeoutSeconds": 60,
    "scanCaptureTimeoutSeconds": 75
  }
}
```

From the run directory in PowerShell 7, save the JSON result at the run root. Move the completed response next to the retained scan once the command succeeds. Use the installed executable's full path in place of `br-studio` if it is outside PATH.

```powershell
br-studio run --request ./status-request.json | Set-Content -LiteralPath ./status-response.json -Encoding utf8NoBOM
if ($LASTEXITCODE -eq 0) {
    Move-Item -LiteralPath ./status-response.json -Destination ./session/status-response.json
}
```

Coordinate the matched Planar Motor Simulator and inspection stimuli with the owner of the ARsim session that the status probe opens. Keep the Logger connection evidence with that session. The probe waits for the expected held status, reads the initial and reopened browser documents, performs the direct reads and retains the finalized scan CSV and SVGs before cleanup. Have the producer record through the last post-reopen read, then publish `cycle.csv` in the owned ARsim USER device. Review the completed JSON for `result.arsimSmoke.sessionId`, cleanup, the browser layout capture and the retained scan receipt. [Same-runtime scan capture](arsim-status-smoke.md#retain-a-scan-file-from-the-same-runtime)

## Review the saved SVGs and PLC scans

Save as `cycle-trace.json`. Use the recorded monitor baselines, captured request and shuttle IDs, imported names and actual scan windows. The `captureKind` example applies to a real ARsim acquisition. Keep the original classification when replaying evidence. The strict review takes the LaunchPad and RUC hashes from the matched pinned build. It obtains the scan hash, session ID, heartbeat and status bindings from the role-labeled status receipt and verifies the CSV bytes. [Pinned input checks](cycle-trace-review.md#use-the-pinned-build-for-inspection-hashes) · [Supply a binding map for an older receipt](cycle-trace-review.md#match-the-hmi-reopen-to-that-hold)

```json
{
  "schemaVersion": 1,
  "inspectionLeg": {
    "schemaVersion": 1,
    "captureKind": "arsim",
    "managerId": "ExampleTraffic",
    "sourceStation": "Inspect",
    "destinationStation": "Outfeed",
    "requestId": 17,
    "shuttleId": 7,
    "monitorSequenceBeforeRelease": 51
  },
  "returnLeg": {
    "sourceStation": "Outfeed",
    "destinationStation": "Inspect",
    "monitorSequenceAtStart": 80
  },
  "scanCapture": {
    "format": "csv",
    "inspectionScans": [100, 107],
    "returnScans": [107, 110],
    "nextHoldScan": 111,
    "holdThroughScan": "last"
  }
}
```

The example uses canonical CSV column names and named detection events. Set `scanCapture.columns` for differing headers, `detectionSlots` for multiple consumed events on a scan, and `monitorCheckpoints` if the capture includes the before-and-after counters. Use `eventEncoding: "project-mptraffic"` for the selected verified library's numeric event values, or preserve an explicit versioned event map. Keep the request held through the end of the captured scan file. For a capture that continues beyond the hold, give the inclusive last held scan index. [Scan windows and mapping](cycle-scan-capture.md) · [Hold window](cycle-trace-review.md#verify-the-held-request-through-the-reopen)

Save as `cycle-request.json`. If the build retained a name map, supply the same file as `nameMap`.

```json
{
  "schemaVersion": 1,
  "workspace": "inspection-rehearsal",
  "operation": "cycle_trace_review",
  "arguments": {
    "project": "project/Example.apj",
    "jobDirectory": "build",
    "managerId": "ExampleTraffic",
    "sourceStation": "Inspect",
    "launchPadProject": "build/launchpad/source.lpj",
    "launchPadReadback": "build/launchpad/readback.json",
    "trace": "cycle-trace.json",
    "hmiStatusReport": "session/status-response.json",
    "requireHmiSessionReceipt": true,
    "requireHmiTrafficMappingLines": true,
    "verifyCapturedLayout": true,
    "verifyMappingLineEndpoints": true,
    "verifyTrafficLabels": true,
    "requireHoldThroughReopen": true,
    "requireSessionScanCapture": true
  }
}
```

The review uses `session.json`, `scan-capture.csv` and `layout-assets/` beside the selected status response. The session comparison runs before the scan is bound to the response. Supply `scanCsv` explicitly when the retained scan copy is stored elsewhere. `requireHoldThroughReopen` requires consecutive held scans that reach the final direct heartbeat after the reopen. `requireHmiTrafficMappingLines` compares the recorded mapping lines in both browser documents with the cycle's compiled one-way mappings. `verifyCapturedLayout` checks the archived SVGs separately. Select the mapping checks for a supported one-way layout. Add motion checks when their source evidence is present and the test defines the expected values. [Session receipt check](cycle-trace-review.md#verify-the-retained-arsim-session-receipt) · [Cycle mapping-line check](cycle-trace-review.md#verify-the-cycles-rendered-mapping-lines)

For a focused hold and HMI check with br-studio 0.120.0 or later, pass this same descriptor as `cycleTrace` to `held_status_scan_review`. It rehashes the complete retained CSV and matches the selected held scans to each browser and direct OPC UA heartbeat. Use the full cycle review for release, arrival and return. [Select the hold from the complete CSV](plc-scan-file-publisher.md#select-the-hold-from-a-complete-cycle-csv)

With br-studio 0.129.0 or later, both reviews compare the archived heartbeat and role mappings against any bindings pinned in the RUC before using the HMI evidence. [Archived HMI binding checks](cycle-trace-review.md#recheck-the-archived-hmi-bindings)

| Check | Request inputs | Evidence needed |
| --- | --- | --- |
| Release setpoints | `expectedExitVelocityMps` and `expectedExitAccelerationMps2` as decimal strings | Both inputs sampled on the Release edge and a RUC with pinned motion limits |
| Release count | `releaseTotalEvent` set to `release`, `releaseDone` or `arrival` | The project's counter milestone and one counter sampled through both legs and the next hold. [Release count review](cycle-trace-review.md#check-when-the-release-total-increments) |
| Release-to-next-hold limit | `maxReleaseToNextHoldScans` | An approved maximum scan index difference. The review reports the milestone intervals even when the limit is omitted. [Cycle scan timing](cycle-trace-review.md#compare-cycle-timing-in-plc-scans) |
| Elapsed cycle intervals | `verifyScanClock` | A recorded `scanTimeMicroseconds` sample from one acquisition clock through the next hold. [Cycle clock review](cycle-trace-review.md#measure-the-cycle-intervals-with-a-recorded-clock) · [AS4 runtime clock](cycle-scan-capture.md#sample-the-as4-runtime-clock) |
| Elapsed Release-to-next-hold limit | `maxReleaseToNextHoldMicroseconds` with `verifyScanClock` | An approved duration and the recorded scan clock. [Elapsed-time limit](cycle-trace-review.md#measure-the-cycle-intervals-with-a-recorded-clock) |
| Station and return positions | `positionToleranceMicrometres` and `returnPositionToleranceMicrometres` | Approved tolerances, pinned positions, explicit X/Y read axes, valid same-shuttle XY at each boundary |
| Ordered waypoints | `waypointToleranceMicrometres` | Pinned waypoint positions and synchronized intermediate samples |
| Timed sampled speed | `verifySampledSpeed` and optional `maxSampleIntervalMicroseconds` | Pinned positions and motion limits, explicit X/Y read axes, timed positions in both legs |
| Shared acquisition clock | `verifyPositionTimeHandoff` with `verifySampledSpeed` | One monotonic clock across outbound arrival and return occupancy |
| Position sample age | `maxPositionSampleAgeMicroseconds` with `verifyScanClock` and a station position, waypoint, or sampled-speed check | An approved age limit and the X/Y acquisition and scan record times from one clock. Include the next-hold acquisition time for the return position check. [Age review](cycle-trace-review.md#check-position-sample-age) |

Run the combined cycle review and save its response.

```powershell
br-studio run --request ./cycle-request.json | Set-Content -LiteralPath ./cycle-response.json -Encoding utf8NoBOM
$LASTEXITCODE
```

When the PLC records the two monitor checkpoints and raw numeric events, enable both checks on the same cycle descriptor. The reviewer derives the two starting counters from the rows and verifies the event codes against the compiled library. [Capture counters and numeric events together](cycle-scan-capture.md#capture-counters-and-numeric-events-together)

If the capture includes the raw station monitor inputs and outputs, add the optional queue review to check the recorded depth and the read edges that account for consumed events. [Station monitor queue observations](cycle-scan-capture.md#check-the-station-monitor-queue-observations)

When reviewing a release command and count together, take the setpoints from the Release-edge row and the counter from the same PLC samples that supply the next held status. [Capture the command and the release count together](cycle-scan-capture.md#capture-the-command-and-the-release-count-together)

When one X/Y acquisition stream covers the cycle, map it across outbound, return and the next hold. Preserve the same timestamp on a shared handoff scan. [Review one timed X/Y stream](cycle-scan-capture.md#review-one-timed-xy-stream-across-both-legs)

## Rehearse the capture with synthetic station observations

Use a disposable PC simulation configuration to exercise the capture and review chain ahead of the motion run. Keep the motion and Traffic Manager command function blocks disabled. In the capture task, script the outbound Release and arrival, the return and the next inspection hold. Record them with the same column names and scan boundaries planned for the target task. Advance the heartbeat from that task and bind the four held-status fields read-only to mapp View and OPC UA.

Leave the Assembly6D widget and its Traffic Manager overlay on the default page. Keep the configuration's `6DData` device for the widget and use a separate `CaptureData` device on `USER_PATH` for the CSV. Choose a held window that covers browser start, both documents and the last direct read. Keep the heartbeat running through the final required scan, then freeze the buffer and publish it with FileIO. Give `scanCaptureTimeoutSeconds` time for the remainder of the window and the close and rename. [PLC scan file publisher](plc-scan-file-publisher.md) · [Status and layout capture](arsim-status-smoke.md)

Set `inspectionLeg.captureKind` to `"synthetic"` for scripted station observations. Check that the retained CSV matches the published file in `runtime/USER`, then run `cycle_trace_review` and `held_status_scan_review` with the same capture and descriptor. Keep the native build, finalized CSV, browser and direct OPC UA witnesses, both SVGs and both review responses together. Repeat with the matched simulator and actual consumed station events to qualify the target motion configuration.

In the AS4.12 fixture with Automation Runtime J4.93 and mapp 6D 2.2.0, the PLC published 161 records, including 150 consecutive held scans. The focused review matched all 11 distinct browser and direct OPC UA heartbeat observations. Both browser documents showed all five mapping lines, and the cycle review matched the line endpoints and traffic label anchors in the two archived SVGs.

## Create the portable archive

With br-studio 0.131.0 or later, use the completed run's saved cycle request as the input to `cycle_archive_create`. Choose a new output directory outside the saved project and native build job. Paths in the original cycle request resolve from that file's directory.

```json
{
  "schemaVersion": 1,
  "workspace": "inspection-cycle",
  "operation": "cycle_archive_create",
  "arguments": {
    "cycleRequest": "cycle-review-request.json",
    "archiveDirectory": "handoff"
  }
}
```

Run the request with `br-studio run --request <archive-create-request.json>`. The command copies the saved source, build and capture inputs, preserves the recorded evidence bytes, and writes `cycle-review-request.json` with relative paths. It verifies both offline replays and reports the inventory SHA-256. With br-studio 0.132.0 or later, a successful creation records that hash as `expectedInventorySha256` in the generated `archive-request.json`. With br-studio 0.133.0 or later, successful creation also writes `archive-inventory.json` and selects it with `expectedInventoryFile`. Move both files with the archive and use the generated request for offline replay.

The destination must be unused. A stopped copy can leave files in the new directory for diagnosis. Check `cycleArchiveCreate` for the destination and `cycleArchiveReview.state` for the result before using the handoff. [Verify the portable archive](#verify-the-portable-archive)

## Replay a relocated run

Copy the complete saved project read set, the retained build job and the HMI session evidence into one directory. Keep the saved project filename and the paths inside the build job, including the archive path in `job.json`. Keep the status response, its original `session.json`, scan CSV and two SVGs together. Preserve the saved evidence bytes when changing directories. Change the paths in the review requests to select the copied files.

```text
run/
  source-project/
    Example.apj
    Logical/
    Physical/
  build-job/
    plan.json
    job.json
    builder.log
    binary/.../RUCPackage.zip
    launchpad/
      source.lpj
      readback.json
      export.x6d
  evidence/
    cycle-trace.json
    status-response.json
    session.json
    scan-capture.csv
    layout-assets/
      assembly.svg
      trafficManager.svg
  cycle-review-request.json
  hold-review-request.json
```

Keep any pinned name map in the job's LaunchPad inputs and select it in the cycle request. For a build with generated motion symbols, also copy the files named by `job.json` under `motionSymbols[].path`, preserving their job-relative paths. When the build carries a workstation report, keep `simulation-environment.json` in the copied build job and beside the copied HMI status response. Set `hmiEnvironmentReport` to `evidence/simulation-environment.json` to require the hash comparison for that HMI run. [Verify the retained workstation report](cycle-trace-review.md#rehash-the-retained-workstation-report)

When the build pins the saved-project simulation preflight, use br-studio 0.123.0 or later for the ARsim run. Copy `simulation-preflight.json` with the build job and beside `evidence/status-response.json`. The HMI review checks both the recorded identities and the archived bytes. [Verify the retained simulation preflight](cycle-trace-review.md#rehash-the-retained-simulation-preflight)

Copy the [cycle request](../../../examples/inspection-cycle/cycle-review.json) and [held-status request](../../../examples/inspection-cycle/hold-review.json) into the run root under the names above. Replace the example project filename, Traffic Manager and source station. The cycle template selects the strict same-session checks for a supported one-way Assembly6D route. Preserve any additional command, counter, clock or position checks from the original cycle request by carrying their options into the copied request.

For a fixed-recipe run, set `recipeReadback` and `requireRecipeThroughReopen` in the cycle request. The combined review checks the recipe from the witnessed inspection start through the retained held scans covering the HMI reopen. It records the accepted result, Release, next hold and total unique scans. Keep the recipe JSON with the run. [Combined recipe review](cycle-trace-review.md#require-continuous-recipe-evidence-through-the-reopen)

From the run directory, save the two review responses alongside the requests.

```powershell
br-studio run --request ./cycle-review-request.json |
    Set-Content -LiteralPath ./cycle-review-response.json -Encoding utf8NoBOM

br-studio run --request ./hold-review-request.json |
    Set-Content -LiteralPath ./hold-review-response.json -Encoding utf8NoBOM
```

The AS4.12 synthetic rehearsal replayed both requests and the full cycle profile in an offline review from a separate copy of the evidence. The retained capture still matched the same HMI session and 150 held scans. Separate control copies omitted `session.json`, omitted the scan CSV, or changed one SVG. Each produced its corresponding receipt or asset diagnostic.

### Verify the portable archive

With br-studio 0.130.0 or later, save this request beside `cycle-review-request.json` in the copied archive.

```json
{
  "schemaVersion": 1,
  "workspace": "inspection-cycle",
  "operation": "cycle_archive_review",
  "arguments": {"cycleRequest": "cycle-review-request.json"}
}
```

Run it offline with `br-studio run --request <archive-request.json>`. Use relative paths inside the archive for the cycle request's project, job, route and capture inputs. The operation inventories each replay input by relative path, size and SHA-256. It checks the retained session and scan, preserves the cycle request's selected engineering checks, and derives the held-status replay from that cycle's descriptor. The report includes both outcomes and a location-independent inventory SHA-256 when both match. Keep the builder log separately with the native job for build troubleshooting.

If the build retained an export review response, look for `build-job/launchpad/export-review.json` in `archive-inventory.json`. Its SHA-256 should match `rucReview.launchPadRoute.files.exportReview.sha256` from the reviewed job. When the cycle request uses `recipeReadback`, the archive also inventories `evidence/recipe-readback.json` and reports the replayed recipe and receipt hash in `cycleArchiveReview.recipeReadback`. If the file is missing or its bytes change, a review with the pinned inventory identifies that path before the cycle and held-status replays.

To verify a received archive against a recorded handoff, set `expectedInventorySha256` in the archive review request to the inventory SHA-256 from that handoff. Br-studio compares it before running either replay. Keep the generated archive request and its reported digest with the handoff record.

With br-studio 0.133.0 or later, `expectedInventoryFile` selects the saved per-file inventory relative to the archive root. When the read set differs, `inventoryDifference` lists the added, missing and changed replay paths. If a missing or damaged input interrupts collection, the review can still identify missing, changed and unreadable files from the saved inventory. In that case it cannot report additions or compute a complete observed SHA-256. Existing requests with just the digest continue to verify it.

## Read the handoff

| Receipt | Fields to record |
| --- | --- |
| Build and RUC | Native job status and warnings, package SHA-256, matched route and pinned inputs |
| Status | `result.arsimSmoke.sessionId`, retained scan SHA-256, both browser documents and cleanup |
| Geometry | `result.layoutSvgReview.state`, assembly and manager, `statusCapture`, both SVG hashes, requested line and label results |
| Cycle | `result.cycleTraceReview.state` and phase, derived hashes in `buildBinding`, milestone intervals in `scanTiming`, requested motion and release count checks |
| Fixed recipe when requested | `result.cycleTraceReview.recipeContinuityReview` and the matching `result.cycleArchiveReview.recipeContinuityReview` |
| Same-run HMI | `result.cycleHmiReview.state`, `sessionReceipt`, `scanCapture`, `holdCoverage`, `assemblyWidget`, `trafficMappings` and `layoutGeometry` |

Record an incomplete scan window or unsupported SVG format with its diagnostic and the last accepted evidence. Keep the JSON receipts alongside the exact files they reference. The first rehearsal handoff covers the saved project, compiled build and observed simulation. Record hardware observations separately if they are later collected.
