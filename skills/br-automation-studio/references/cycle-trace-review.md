# Review a two-station inspection cycle trace

Use `cycle_trace_review` for a saved scan capture of one shuttle through an inspection leg, its return and the next held request. The source-station argument selects the inspection leg. The saved LaunchPad cycle and compiled Traffic Manager must define two station legs that return to the starting station. Use the same verified project inputs as the [inspection station trace review](station-trace-review.md).

## Run the review

Use `br-studio operation-help cycle_trace_review` for the request contract. Set the operation and replace the trace path in a copy of the [inspection leg request](station-trace-review.md#bind-the-trace-to-the-route). Run `br-studio run --request <request.json>` or add `--format markdown` for a readable report.

The cycle JSON has `schemaVersion` set to 1 and three objects. To supply the scans and hold from a saved CSV or Automation Studio chart export, use the [scan file workflow](cycle-scan-capture.md).

| Object | Contents |
| --- | --- |
| `inspectionLeg` | A complete [station trace](station-trace-review.md) with the source .lpj and RUC hashes and the captured request and shuttle. |
| `returnLeg` | Return source and destination identifiers, starting monitor sequence and consecutive scan observations. |
| `nextHold` | The first captured hold for a distinct request at the original station after return, with the same shuttle. |

With br-studio 0.59.0 or later, include both `expectedExitVelocityMps` and `expectedExitAccelerationMps2` to compare the outbound Release-edge inputs with the intended command. Use the same LaunchPad inputs as the RUC built with `verifyLaunchPadMotionLimits`. The cycle uses the values from the normalized `inspectionLeg.scans` or the [mapped scan capture](cycle-scan-capture.md#verify-the-motion-inputs-in-the-saved-scan-file). Read `cycleTraceReview.outbound.releaseMotion` for the result. If this check is requested, a supplied HMI pairing is evaluated after the motion check passes.

With br-studio 0.61.0 or later, set `positionToleranceMicrometres` to verify the same shuttle's XY sample on the outbound Release and accepted arrival scans. A requested position check must pass before any HMI pairing. [Sample fields and required RUC evidence](station-trace-review.md#check-position-at-the-two-station-events)

With br-studio 0.63.0 or later, set `waypointToleranceMicrometres` to check for an ordered position sample near each waypoint on both legs. The outbound window lies between Release and arrival. The return window lies between the first occupied source sample and accepted return arrival. Check `cycleTraceReview.outbound.waypointReview` and `cycleTraceReview.returnLeg.waypointReview` for the witnesses. [Waypoint criteria](station-trace-review.md#check-position-near-each-waypoint)

Use `verifySampledSpeed` to compare timed XY displacement rates on both legs with the verified assembly limit. The return interval starts at the first occupied source observation and ends at accepted return arrival. Read `cycleTraceReview.outbound.sampledSpeedReview` and `cycleTraceReview.returnLeg.sampledSpeedReview`. A requested speed check must pass before HMI pairing. [Timestamp and limit requirements](station-trace-review.md#check-sampled-in-plane-speed)

Use `maxSampleIntervalMicroseconds` with the speed check to apply the same maximum acquisition gap to both legs. The phase identifies the leg where a gap left the review incomplete. Capture the position stream again at the required cadence before attempting the HMI comparison. [Interval diagnostics](station-trace-review.md#limit-the-interval-between-position-samples)

## Compare timestamps at the handoff between legs

With br-studio 0.66.0 or later, set `verifyPositionTimeHandoff: true` with `verifySampledSpeed: true` when the capture uses one monotonic acquisition clock across both legs. If outbound arrival and the initial return-source occupancy use the same PLC scan, they must have the same position acquisition time. If occupancy is recorded on a later scan, its time must increase. Preserve the recorded clock and timestamps in both windows. [Capture column mapping](cycle-scan-capture.md#check-station-positions-in-the-scan-file)

Read `cycleTraceReview.positionTimeHandoff` for both scan and timestamp pairs and their signed difference in microseconds. A conflict fails the cycle in phase `position_time_handoff` before any supplied HMI comparison. The per-leg maximum sample interval applies inside each travel window. The handoff difference may include time held at the station.

## Check position sample age

With br-studio 0.82.0 or later, set `maxPositionSampleAgeMicroseconds` with `verifySampledSpeed` and `verifyScanClock`. Record the X/Y acquisition time in `positionTimeMicroseconds` and the PLC scan record time in `scanTimeMicroseconds` using the same monotonic clock and units. [Scan file fields](cycle-scan-capture.md#record-one-clock-for-cycle-timing)

For each X/Y sample used by the speed review, the tool subtracts the acquisition time from that sample's PLC scan record time. An age equal to the maximum passes. A position timestamp after its scan record fails the review. An over-age sample leaves the corresponding speed review incomplete.

Inspect `sampledSpeedReview.positionAge` on each leg for the approved maximum and the recorded scan and acquisition times of the oldest sample or the sample outside the limit. The age check applies to the same samples admitted to the speed calculation.

With br-studio 0.83.0 or later, the age limit also applies to requested station positions. Set `positionToleranceMicrometres` for Release and outbound arrival and `returnPositionToleranceMicrometres` for return source occupancy, return arrival and the next hold. Station-only requests can use the age limit with `verifyScanClock`. Read `outbound.positionReview.positionAge` and `returnPositionReview.positionAge` for the aggregate results, and `samples` within each position review for each accepted sample's age. Missing position time leaves the station witness incomplete even when its coordinates match.

With br-studio 0.84.0 or later, use the age limit and `verifyScanClock` with `waypointToleranceMicrometres` to check the ordered waypoint witnesses. An otherwise matching position with missing acquisition time or excessive age leaves the search open for a later fresh sample. A position timestamp after its scan record fails the review. Read `waypointReview.samples` on each leg for the selected witnesses and `waypointReview.positionAge` for the rejected candidate count and first rejection at each waypoint. A waypoint remains pending when no qualifying fresh sample was observed.

## Record the return leg

Use the same PLC scan index as the outbound trace. Start while the inspected shuttle occupies the return source station. This may overlap the outbound capture from its accepted arrival onward. A return starting after the outbound interval must begin at the next scan.

In `returnLeg`, set `sourceStation` and `destinationStation` to their imported identifiers. Set `monitorSequenceAtStart` to the last consumed destination event sequence before watching the return. Include each subsequent scan in `scans`.

- Record `scan`, `sourceHealthy` and `monitorHealthy`. Base validity on the active source observation and destination monitor, including queue continuity. Set `occupyingShuttleId` to the positive ID of the single shuttle at the return source. Use `null` after observing valid empty occupancy.
- Use the same `detections` list as the station trace. Preserve the station, shuttle, sequence and event enum. The cycle check requires a fresh `mpTRAFFIC_SH_ARRIVAL` at the original inspection station. It accepts either order of observing the return source clear and the destination arrival.
- Include Boolean `error` and integer `statusId` on a return error. The reviewer preserves that status and stops the return check.

Source occupancy and destination arrival support this check whether the recipe drives the return or station control requests it. Use the normalized source-clear observation for the return. The reported waypoint names come from the compiled route. Verify actual waypoint traversal separately when needed.

## Record the next request

Capture `nextHold` after the outbound interval and both return observations. Use a scan covered by the return capture or its immediately following scan. Record `scan`, `station`, `shuttleId`, `requestId`, `held`, `release` and `resultAccepted`. The new request needs a different ID, the same returned shuttle and `held: true` with `release` and `resultAccepted` clear.

Keep the raw PLC export, normalized trace, review output and RUC job together. The review records the trace SHA-256, compiled paths and decisive scan indexes. A gap or missing witness yields `incomplete`. An identity conflict, premature hold or recorded adapter error yields `issues`.

## Compare cycle timing in PLC scans

With br-studio 0.80.0 or later, read `cycleTraceReview.scanTiming.intervals` for the verified start scan, end scan and their difference. The report includes the spans from the approved inspection result to Release, from Release to ReleaseDone and outbound arrival, from outbound arrival to return source occupancy, from that occupancy to clearance and return arrival, and from return arrival to the next hold. The release-to-next-hold span covers both legs.

An interval is zero when its two events were observed in one scan. The occupancy-to-arrival interval can include dwell before the shuttle moves. For elapsed time on an acquisition clock, use the timestamped position workflow and retain the clock details. [Acquisition clock check](#compare-timestamps-at-the-handoff-between-legs)

Set `maxReleaseToNextHoldScans` when the rehearsal has an approved upper limit in scans. The exact limit passes. An exceeded limit produces `cycle_trace_scan_limit` in phase `scan_timing`, preserves the measured intervals, and stops the acceptance review before HMI pairing.

## Check the recorded fixed recipe

With br-studio 0.141.0 or later, pass `recipeReadback` in the cycle request to compare a recorded fixed recipe against the cycle's compiled station paths. Use the same LaunchPad files, selected CPU, manager and RUC that produced `stationReview.recipeReadbackTarget` in the station review. The recorded inspection station must agree with `sourceStation`. Read `stationReview.recipeReadback` for the receipt SHA-256, recipe name and label, recorded source, and per-station checks. [Recorded fixed recipe format](launchpad-station-review.md#compare-a-recorded-fixed-recipe)

### Require continuous recipe evidence through the reopen

With br-studio 0.148.0 or later, set `requireRecipeThroughReopen` with `recipeReadback` and `hmiStatusReport`. Keep the original `session.json` and retained `scan-capture.csv` beside the HMI response. The option runs all four recipe windows and requires the same-session held scans through the final direct heartbeat after reopen. It uses the captured `inspectionBusy` rise as the start.

Read `cycleTraceReview.recipeContinuityReview` for the unique PLC scan count, inspection and next-hold requests, shared milestone scans, session ID and evidence hashes. A failed required check leaves the combined review incomplete or in issues and identifies the phase. Portable archive review rebuilds the same summary and matches the session, scan bytes and final heartbeat to the independent held-status replay. [CSV recipe fields](cycle-scan-capture.md#record-the-recipe-from-the-start-of-inspection)

### Match the recipe and product label shown in the HMI

With br-studio 0.150.0 or later, set `requireHmiRecipeDisplay` with `recipeReadback` and `hmiStatusReport`. The option also requires continuous PLC recipe evidence through the same-session reopen. Use the same recipe role labels in the HMI request as in the build. With br-studio 0.153.0 or later, the cycle review can take both identifiers from the verified RUC pins. When you supply `hmi.recipeDisplayBindings`, its identifiers must agree with the pins if present. Supply the following mapping for builds with unpinned recipe displays. [Pin the recipe display bindings](native-build.md#pin-the-recipe-display-bindings)

```json
{
  "hmi": {
    "recipeDisplayBindings": {
      "recipeName": "::Inspection:ActiveRecipe",
      "productLabel": "::Inspection:ProductLabel"
    }
  }
}
```

The cycle reviewer matches the smoke request's text expectations, the direct before and after reads and the initial and reopened widget text to the recorded recipe. It checks the String type, read-only access and Good quality. With br-studio 0.151.0 or later, the reviewer also reads each selected binding from the saved project and compiled RUC and compares it with the status receipt's binding and source snapshot. Read `recipeDisplayReview.values` under the cycle HMI or archive review for the verified values and `bindingReadback` evidence. The readback identifies the saved and compiled binding files, saved-input snapshot and package hashes. Read `recipeDisplayReview.bindingSource` for the origin of the selected identifiers. Preserve labels such as `"0007"` as exact text. [Capture the HMI text observations](arsim-hmi-smoke.md#verify-read-only-text-on-both-hmi-loads)

### Check recipe continuity during inspection

With br-studio 0.147.0 or later, set `verifyRecipeDuringInspection` with `recipeReadback`. Start the inspection leg with `inspectionBusy` clear for the active request and shuttle. Capture the first rise and record a fresh `recipeObservation` on each scan through the approved and acknowledged result for that inspection. The check includes both endpoints. Starting the capture while busy or missing the rise leaves the review incomplete. [CSV recipe mapping](cycle-scan-capture.md#record-the-recipe-from-the-start-of-inspection)

Read `cycleTraceReview.inspectionRecipeReview` for the capture start, observed busy scan, matched count and first failed sample. The archive validates the window against the verified inspection start and accepted result for the same request and shuttle and rehashes the recipe record.

### Check recipe continuity from the accepted inspection result

With br-studio 0.146.0 or later, set `verifyRecipeFromResult` with `recipeReadback`. Include a fresh `recipeObservation` on every inspection row from the first matching approved and acknowledged result through the rising Release scan, including both endpoints. The review uses the accepted request and shuttle from the verified inspection leg. Read `cycleTraceReview.resultRecipeReview` for the request, verified scan count or first failed observation. [Record the recipe from result acceptance](cycle-scan-capture.md#record-the-recipe-from-result-acceptance)

Portable replay checks that this window matches the accepted-result and Release scans for the inspected request and shuttle. It also verifies the hash of the archived recipe record. Combine the result, transfer and extended hold checks for continuity from result acceptance through the HMI reopen.

### Match the recipe on the Release scan

With br-studio 0.142.0 or later, set `verifyRecipeAtRelease` with `recipeReadback`. On the Release row in `inspectionLeg.scans`, supply a `recipeObservation` object with the observed recipe `name`, `productLabel`, Boolean `active`, `shuttleId`, and `sampleScan`. The sample scan must equal the Release edge, the shuttle must match the inspected shuttle, and the active recipe name and label must match the readback. Record the label as text. The recipe comparison appears in `cycleTraceReview.releaseRecipeReview` with the recipe record hash. [CSV recipe columns](cycle-scan-capture.md#record-the-recipe-on-the-release-scan)

Capture the named recipe's active state and the selected shuttle's label from the runtime. Keep the observation's original scan index and preserve the cycle's `captureKind`. Keep the record with the cycle request. `cycle_archive_create` retains it for offline replay as `evidence/recipe-readback.json`.

### Match the recipe at the next inspection hold

With br-studio 0.143.0 or later, set `verifyRecipeAtNextHold` with `recipeReadback`. Put the same `recipeObservation` fields on `nextHold`, using the scan that first holds the returning shuttle for its new request. The review correlates that sample with the verified hold scan, shuttle and recipe record, and reports the new request ID in `cycleTraceReview.nextHoldRecipeReview`. The Release and next-hold checks can run together. [CSV recipe columns](cycle-scan-capture.md#record-the-recipe-at-the-next-hold)

### Check recipe continuity from Release to the next hold

With br-studio 0.145.0 or later, set `verifyRecipeThroughTransfer` with `recipeReadback`. Record a fresh `recipeObservation` in every inspection and return row between Release and the next hold, including both endpoints and the `nextHold` row itself. Match the same active recipe, product label and shuttle throughout. If two records cover one scan, each observation must match and the scan counts once. The first missing or mismatched observation appears under `cycleTraceReview.transferRecipeReview`. [CSV transfer recipe mapping](cycle-scan-capture.md#keep-recording-the-recipe-through-both-travel-legs)

The portable archive matches the recipe record hash and checks the transfer window against the Release scan and the first scan in the held-status replay. Use `verifyRecipeThroughHold` as well to continue from that scan through the extended hold.

### Check recipe continuity through the extended hold

With br-studio 0.144.0 or later, set `verifyRecipeThroughHold` with `recipeReadback`. Include a fresh `recipeObservation` on `nextHold` and every subsequent held scan in `holdContinuation`. The review checks the recipe, product label and same shuttle through the declared end of the held request. Read `cycleTraceReview.holdRecipeReview` for the checked count or the first failing scan. [CSV held recipe continuity](cycle-scan-capture.md#keep-recording-the-recipe-during-hold)

Pair it with `requireHoldThroughReopen` and the same-session HMI status response to establish that the recipe check covers the HMI reopen window. A portable replay checks that the recipe and held-status reviews cover the same held scans.

## Measure the cycle intervals with a recorded clock

With br-studio 0.81.0 or later, set `verifyScanClock: true` when the trace records `scanTimeMicroseconds` from one acquisition clock. Sample the clock at a consistent PLC task position from the first outbound scan through the first next hold. For a CSV or Automation Studio chart export, use a captured signal mapped to `scanTimeMicroseconds`. In normalized JSON, use this field on each selected outbound and return row and on `nextHold`. [Scan file clock mapping](cycle-scan-capture.md#record-one-clock-for-cycle-timing)

Distinct scan indexes must have strictly increasing nonnegative integer timestamps. When the two legs share a scan, their timestamps must agree. The review records the checked span in `cycleTraceReview.scanTiming.clock` and adds both endpoint times and `elapsedMicroseconds` to each interval. Missing timestamps leave the clock review incomplete. Invalid or conflicting timestamps fail it. Both outcomes retain the scan-count intervals.

With br-studio 0.85.0 or later, set `maxReleaseToNextHoldMicroseconds` with `verifyScanClock` to enforce an approved elapsed-time limit. The review compares the clock readings at Release and first next hold. The exact limit passes. An exceeded limit records `cycle_trace_elapsed_limit` and retains the measured interval. If both the scan-count and elapsed-time limits are supplied, `releaseToNextHoldLimit` and `releaseToNextHoldTimeLimit` report their outcomes separately. A clock failure leaves the elapsed-time limit unevaluated.

## Check when the release total increments

With br-studio 0.79.0 or later, set `releaseTotalEvent` for an isolated one-shuttle cycle when the project's counter semantics and sample timing are known.

| Value | Scan where the reviewer expects the increment |
| --- | --- |
| `release` | The accepted rising edge of Release |
| `releaseDone` | The first observed ReleaseDone for that departure |
| `arrival` | The accepted fresh arrival at the outbound destination |

Record the same nonnegative count at the end of each PLC task scan throughout the selected outbound leg, return and first next hold. The reviewer expects the initial count before the chosen event, exactly one increment at the event and the resulting value through the next hold. In a normalized trace, include `releaseTotal` on each selected inspection and return row and on `nextHold`. In a scan file, use one column mapped to `hold.releaseTotal` across those scans. [Scan column mapping](cycle-scan-capture.md#check-the-release-total-across-both-legs)

Read `cycleTraceReview.releaseTotalReview` for the event scan and before and after values. A requested review of the HMI still checks that the browser and OPC UA show the count observed on the next hold.

## Verify positions on return and at the next hold

With br-studio 0.62.0 or later, set `returnPositionToleranceMicrometres` to the maximum difference on each axis. Use the same LaunchPad inputs as the RUC built with `verifyLaunchPadPositions` and explicit X and Y in `launchPadReadAxes`. Capture the same shuttle's valid XY sample on the first occupied return-source scan, the accepted return-arrival scan and the next held request scan. Use the [station sample fields](station-trace-review.md#check-position-at-the-two-station-events) in the selected `returnLeg.scans` and `nextHold` rows. Supply the outbound position tolerance as well when the capture includes both outbound witnesses.

Read `cycleTraceReview.returnPositionReview.samples` for the three witnesses. A stale sample or unavailable position leaves the check incomplete. A different shuttle or a position outside the tolerance fails it. A requested position check must pass before any supplied HMI pairing. [Map the capture columns](cycle-scan-capture.md#check-station-positions-in-the-scan-file)

## Match the HMI reopen to that hold

Build one PC simulation RUC with the selected Traffic Manager route and read-only HMI status bindings. Configure the [status smoke](arsim-status-smoke.md) to wait for the next hold, using the request ID, shuttle ID, held phase and release count expected in that run. Size its OPC UA timeout for the inspection cycle. Hold the new request across both browser documents and direct read windows.

Collect the scan trace during that same disposable runtime with your project's trace instrumentation. Record the observed heartbeat at the next hold in `nextHold.heartbeat` and the actual status integers in `nextHold.phase` and `nextHold.releaseTotal`. Use a nonnegative heartbeat and release count. Save the ARsim `sessionId` from that run's `session.json` with the raw trace. The normalized cycle trace adds this top-level object.

```json
{
  "hmi": {
    "sessionId": "<recorded from session.json>",
    "heartbeatIdentifier": "::Status:Heartbeat",
    "bindings": {
      "requestId": "::Status:RequestId",
      "shuttleId": "::Status:ShuttleId",
      "phase": "::Status:Phase",
      "releaseTotal": "::Status:ReleaseTotal"
    }
  }
}
```

Set the optional `arguments.hmiStatusReport` to the completed `arsim_status_smoke` JSON response from that runtime. The path resolves from the cycle request directory. Use br-studio 0.29.0 or later to capture and pair the reports.

- The cycle and HMI results must identify the same build, RUC and runtime session. Keep the trace's original `captureKind` of `arsim` or `synthetic`.
- The heartbeat at the hold must be at or before the last direct pre-browser sample. The direct samples bracket increasing browser samples across the initial, blank and reopened pages.
- The four status values must agree with the hold in both OPC UA read windows and both rendered documents. The reviewer checks the matched compiled bindings, node types and read-only access and quality of the OPC UA samples.

If the status smoke retained a scan file, point `arguments.scanCsv` to that file and use its SHA-256 in the scan descriptor. The paired review checks its bytes against the same session's receipt. Set `requireSessionScanCapture` to true when this acquisition is part of acceptance. [Retain a scan file during the HMI status smoke](arsim-status-smoke.md#retain-a-scan-file-from-the-same-runtime)

Use `cycleHmiReview.state` for the pairing outcome. A failed pairing yields `issues` while preserving an independently matched cycle. Retain both input reports and the raw capture provenance. The joined check establishes consistency across supplied observations. A synthetic trace retains its synthetic capture classification.

A status response recorded with br-studio 0.91.0 or later can carry the workstation package report identity from its native build. The paired cycle review checks the recorded identity against the current RUC review and keeps a match in `cycleHmiReview.environmentReport`. Older responses still pair by their verified plan, RUC and session identities. [ARsim session retention](arsim-smoke.md#keep-the-workstation-review-with-the-session)

### Recheck the archived HMI bindings

With br-studio 0.129.0 or later, when the selected build pins the startup heartbeat or held-status bindings, offline review compares the archived HMI evidence with the bindings read from the RUC. It checks the role, widget, PLC identifier and compiled binding details before using the session to derive scan inputs. The cycle and focused held-status reviews report `cycle_hmi_build_binding_mismatch` when a receipt differs. An SVG review using the HMI response also checks the applicable pinned bindings. [Pin the held-status bindings](native-build.md#pin-the-held-status-bindings)

### Rehash the retained workstation report

With br-studio 0.92.0 or later, put `simulation-environment.json` beside the completed `hmiStatusReport` that records its hash. Cycle review compares the file bytes with the hash matched to the RUC. Use `hmiEnvironmentReport` to require the same check from a different path. The explicit path requires a status response that records the workstation report.

Read `cycleHmiReview.environmentReportFile` for the path and SHA-256 after byte verification. When no explicit file is supplied and the adjacent copy is absent, the review can still compare the recorded identities. That comparison is recorded in `environmentReport`.

### Rehash the retained simulation preflight

For a RUC built with a pinned `simulationPreflightReport`, use br-studio 0.123.0 or later to capture the HMI response and keep `simulation-preflight.json` beside it. Cycle review matches the identities in the response against the selected RUC and rehashes the adjacent file. A match records the path and SHA-256 in `cycleHmiReview.simulationPreflightReportFile`. The held-status scan review and HMI-derived SVG review also verify and report the file. [Keep the receipt with the ARsim session](arsim-smoke.md#keep-the-saved-project-simulation-preflight-with-the-session)

## Verify the retained ARsim session receipt

With br-studio 0.118.0 or later, set `requireHmiSessionReceipt: true` with `hmiStatusReport`. Archive the original `session.json` beside the completed status response. The reviewer checks the response against the selected build and compares the full parsed session with `result.arsimSmoke` before deriving scan inputs. A missing file or changed session data stops the cycle review at `verify_session_receipt`. On a match, `cycleHmiReview.sessionReceipt` records the file's path and SHA-256. [Combined request](inspection-cycle-rehearsal.md#review-the-saved-svgs-and-plc-scans)

## Use the status receipt for scan identity

With br-studio 0.72.0 or later, set `requireSessionScanCapture: true` and supply `scanCsv` and `hmiStatusReport`. You can omit `scanCapture.sha256`, `hmi.sessionId`, or both. Keep the captured scan windows and column mapping, the HMI binding identifiers, and the LaunchPad and RUC hashes in the descriptor.

When either field is omitted, the reviewer checks the status receipt against the selected build and fills the missing fields in memory. It checks the actual scan bytes against the receipt and uses the same status snapshot for HMI pairing. Any hash or session ID supplied in the descriptor must agree with the receipt. Read `cycleTraceReview.sessionScanBinding` for the derived fields, source report hash and exact identities used.

With br-studio 0.73.0 or later, the same strict review can also derive `hmi.heartbeatIdentifier` and `hmi.bindings`. To omit the entire `hmi` object, use an HMI receipt with one binding explicitly labeled for each held-status role. The reviewer takes the heartbeat identifier from the reviewed counter binding. If the descriptor supplies a binding map, each recorded role must agree with it. [Status binding roles](arsim-status-smoke.md#select-the-expected-status)

## Use the pinned build for inspection hashes

With br-studio 0.74.0 or later, the strict review can also fill omitted `inspectionLeg.launchPadSha256` and `inspectionLeg.rucSha256`. Supply the completed status receipt and original retained scan with `requireSessionScanCapture: true`. Select the Traffic Manager and use the same LaunchPad save, decoded readback and name map that were pinned and verified in the build. The reviewer checks that the completed status receipt identifies that same build and RUC.

Read `cycleTraceReview.buildBinding` for the job ID, plan hash, both inspection hashes and which fields were derived. The reviewer fills missing fields in memory. Explicit hashes, including fields whose value is `null`, must match the reviewed inputs. Use explicit hashes for normalized traces and scan reviews that lack the matching pinned inputs and same-session receipt. [Complete rehearsal example](inspection-cycle-rehearsal.md#review-the-saved-svgs-and-plc-scans)

## Review the scan beside its status response

With br-studio 0.75.0 or later, place the completed status response beside the original `scan-capture.csv`. Set `hmiStatusReport` and `requireSessionScanCapture: true` and omit `scanCsv`. Keep the `scanCapture` descriptor with the selected windows and any column mappings.

The reviewer checks the status receipt against the selected build and uses the regular file named `scan-capture.csv` in the response's current directory. It verifies the captured bytes against the receipt. Move both files together when archiving the run. Look for `scanCsv` in `cycleTraceReview.sessionScanBinding.derivedFields` and the actual path in `cycleTraceReview.scanCapture.path`. Supply `scanCsv` explicitly when the retained copy is in a different directory or has been renamed. [Complete rehearsal example](inspection-cycle-rehearsal.md#capture-the-hmi-and-cycle-together)

## Verify the held request through the reopen

With br-studio 0.67.0 or later, record each consecutive PLC scan from the first new hold through the final direct heartbeat after the browser reopen. Use [`scanCapture.holdThroughScan`](cycle-scan-capture.md#keep-recording-the-next-held-request) with a scan file. In a normalized JSON trace, set a top-level `holdContinuation` with `throughScan` and `scans`. Put each subsequent scan, starting at `nextHold.scan + 1`, in that array. Use the same fields as `nextHold`, including `phase`, `releaseTotal` and `heartbeat`.

The held request, station, shuttle, phase and release total must agree on all scans. Hold stays active and release and result acceptance stay clear. The heartbeat is nondecreasing. Read `cycleTraceReview.holdContinuation` for the checked range. Missing scans leave the review incomplete. A recorded state change fails it before HMI pairing.

With a supplied HMI report, the last held heartbeat must reach the final direct OPC UA heartbeat after the reopen. Read `cycleHmiReview.holdCoverage` for both values. Use `requireSessionScanCapture` with the raw scan file retained by the HMI session when the original file is part of acceptance.

With br-studio 0.78.0 or later, include `requireHoldThroughReopen: true` with `hmiStatusReport` to require this check. A trace with only the first held sample can establish the return and next hold. The HMI review returns `cycle_hmi_hold_missing` for that trace when the full window is required. For CSV or chart exports that end while the request is held, use `scanCapture.holdThroughScan: "last"`. Use a numeric endpoint for a selected window or `holdContinuation` for a normalized trace. [Saved hold window](cycle-scan-capture.md#keep-recording-the-next-held-request)

## Verify the cycle's Assembly6D widget

With br-studio 0.68.0 or later, set `requireHmiAssemblyWidget: true` with `hmiStatusReport`. In the [status smoke request](arsim-status-smoke.md#select-the-assembly6d-widget-and-layout), select the Assembly6D DOM ID and enable the start-page and layout checks. Use the RUC from the cycle review. The startup widget must link to the compiled assembly and Traffic Manager used for the observed cycle.

Read `cycleHmiReview.assemblyWidget` for the selected widget, compiled content, startup map and both layout paths. The initial and reopened documents each need the widget, a successful startup-map request, both expected layout SVGs and a rendered SVG with bounds. A mismatch fails the HMI pairing while preserving the independent cycle result.

## Verify the cycle's rendered mapping lines

With br-studio 0.117.0 or later, set `requireTrafficMappingLines: true` in the status smoke request and `requireHmiTrafficMappingLines: true` in the cycle review with its `hmiStatusReport`. This enables the Assembly6D check. The reviewer derives the one-way IDs from the cycle's compiled Traffic Manager and checks the plan and line observations in both browser documents. Each expected line needs one matching group, one visible line and nonzero bounds. [Browser evidence](arsim-browser-smoke.md#verify-one-way-mapping-lines-in-chrome)

Read `cycleHmiReview.trafficMappings` for the IDs and each document's result. A missing plan or a mismatched manager fails the mapping review. Missing, ambiguous or hidden lines identify the affected document. Use `verifyCapturedLayout` with `verifyMappingLineEndpoints` to also compare the archived SVG coordinates. [Combined request](inspection-cycle-rehearsal.md#review-the-saved-svgs-and-plc-scans)

## Match the captured layout geometry to the cycle

With br-studio 0.69.0 or later, enable `captureLayoutAssets` and `requireStartPage` in the status smoke request. Review the two SVGs saved by that run with [`layout_svg_review`](layout-svg-review.md#run-the-comparison) and save the complete JSON response. Pass that response as `hmiLayoutSvgReport` alongside `hmiStatusReport` in the cycle review. This also runs the Assembly6D widget check.

The cycle, status and geometry reports must identify the same build and RUC. The geometry report must match the widget's assembly and manager, and both SVG hashes must match the capture from the status report's owned HTTP listener. Read `cycleHmiReview.layoutGeometry` for the layout ID and the two hashes. Browser observations cover both documents. The geometry review covers the SVG bodies saved by the status probe's HTTP capture.

If the geometry review includes `verifyMappingLineEndpoints`, the paired layout receipt also carries that result. [Check the drawn mapping endpoints](layout-svg-review.md#check-the-drawn-mapping-endpoints)

If the geometry review includes `verifyTrafficLabels`, the paired layout receipt carries the label count and largest anchor delta. [Check station and waypoint labels](layout-svg-review.md#check-station-and-waypoint-labels)
## Verify the captured layout in one review

With br-studio 0.77.0 or later, provide `hmiStatusReport` and set `verifyCapturedLayout: true`. Keep both SVG files in the `layout-assets/` directory beside the completed status response. The cycle reviewer uses the same status snapshot for the held-status comparison and the SVG checks. It verifies the Assembly6D widget on both documents, checks the captured SVGs against the build and includes the full result at `layoutSvgReview`. [Combined request](inspection-cycle-rehearsal.md#review-the-saved-svgs-and-plc-scans)

Set `verifyMappingLineEndpoints` and `verifyTrafficLabels` when the capture supports those checks. Read `cycleHmiReview.layoutGeometry` for the pairing outcome. If an SVG check fails, `cycleTraceReview` retains the PLC cycle result and the layout diagnostic names the failed input. An unsupported SVG format leaves the combined review partial. Use `hmiLayoutSvgReport` when pairing a separate, completed layout review.
