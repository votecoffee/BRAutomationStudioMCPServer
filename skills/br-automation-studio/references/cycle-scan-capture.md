# Review saved PLC scan samples for a two-station cycle

Use br-studio 0.30.0 or later to pass a saved scan file directly to [cycle_trace_review](cycle-trace-review.md). The reviewer reads the original file and projects explicitly selected PLC scan indexes into the existing cycle checks. It records the raw file's SHA-256, format, record count and scan windows.

## Capture one sample per PLC task cycle

Keep an increasing PLC scan counter from the task that owns the station observations. Sample all selected signals in a common capture, once per task cycle. Include the held inspection request and approved result, Release through Done and arrival, occupancy at the return station through clearance and arrival, and the next valid held request. Keep the applied monitor sequence baselines with the raw capture. Use an acquisition that preserves every event consumed by each monitor during the scan, in queue order.

The operation accepts either format. Preserve the raw file bytes after capture.

| `scanCapture.format` | Shape |
| --- | --- |
| `csv` or omitted | A single header row and one record per PLC scan. Use UTF-8 with optional BOM. Select comma, semicolon or tab with `delimiter`, which defaults to comma. |
| `as-chart` | Automation Studio `CHART-DATA-ASCII` V2.0 comma-separated data, with one metadata line and one timestamp/value pair per signal. Map columns using their exact `TITLE` strings. The reviewer checks the declared sample count, increasing timestamps and exact timestamp agreement across all signals in each sample. Values come from the saved data columns. |

Signal timestamps establish alignment. The PLC scan counter establishes continuity and the selected window boundaries. Use exact integer signals for IDs, sequence numbers and status. Whole-valued decimal text such as `17.0000` is accepted for numeric fields.

## Bind the scan file

1. Add `arguments.scanCsv` to the `cycle_trace_review` request and point it to the capture. Paths resolve from the request directory. Keep `arguments.trace` pointing to the cycle JSON.
2. Keep the existing `inspectionLeg` and `returnLeg` headers with their captured baseline sequences. Use the original `captureKind`, source .lpj hash and compiled RUC hash from those receipts. Leave out `inspectionLeg.scans`, `returnLeg.scans`, `nextHold` and `holdContinuation` when using a scan file.
3. Add the `scanCapture` object below to the cycle JSON. Hash the exact file with `(Get-FileHash -LiteralPath <capture.csv> -Algorithm SHA256).Hash.ToLowerInvariant()`. Choose the inclusive inspection and return windows and the hold scan from the original capture.

With br-studio 0.72.0 or later, a [strict same-session review](cycle-trace-review.md#use-the-status-receipt-for-scan-identity) can read the scan hash and HMI session ID from the status receipt when those fields are omitted.

```json
{
  "scanCapture": {
    "format": "as-chart",
    "sha256": "<lowercase SHA-256>",
    "inspectionScans": [100, 106],
    "returnScans": [106, 109],
    "nextHoldScan": 110,
    "columns": {
      "scan": "TARGET_DATA   Capture.Scan",
      "inspection.release": "TARGET_DATA   Capture.OutboundRelease"
    }
  }
}
```

The field names below are the default column names. In `columns`, map every field whose captured header or AS chart title differs. Additional recorded columns may be present. Each selected field needs a distinct column.

| Witness | Fields |
| --- | --- |
| PLC scan | `scan` |
| Outbound station | `inspection.requestId`, `inspection.selectedShuttleId`, `inspection.inspectionBusy`, `inspection.routePermitted`, `inspection.stationClear`, `inspection.release`, `inspection.releaseBuffered`, `inspection.releaseDone`, `inspection.releaseAborted`, `inspection.error`, `inspection.monitorHealthy`, `inspection.statusId` |
| Inspection result | `inspection.resultPresent`, `inspection.result.requestId`, `inspection.result.shuttleId`, `inspection.result.acknowledged`, `inspection.result.approved` |
| Optional release motion | `inspection.exitVelocityMps` and `inspection.exitAccelerationMps2` |
| Optional station positions | `inspection.positionSampleScan`, `inspection.positionShuttleId`, `inspection.positionValid`, `inspection.positionXM` and `inspection.positionYM` |
| Optional position acquisition time | `inspection.positionTimeMicroseconds` and `return.positionTimeMicroseconds` |
| Return source | `return.sourceHealthy`, `return.occupyingShuttleId`, `return.monitorHealthy`, `return.error`, `return.statusId` |
| Destination monitors | Each of `inspection.detection` and `return.detection` needs `.sequence`, `.station`, `.shuttleId`, `.event`. |
| Next held request | `hold.station`, `hold.requestId`, `hold.shuttleId`, `hold.held`, `hold.release`, `hold.resultAccepted` |
| HMI pairing | Include all of `hold.phase`, `hold.releaseTotal` and `hold.heartbeat` when supplying `hmiStatusReport`. Keep the cycle JSON's [`hmi` object](cycle-trace-review.md#match-the-hmi-reopen-to-that-hold). |

The first monitor slot uses `.detection`. For multiple consumed events in one scan, declare the recorded slot counts in `detectionSlots`, for example `{"inspection": 2, "return": 1}`. Add the same four fields for each additional slot using `.detection2`, `.detection3` and subsequent suffixes. Keep the event order from the capture and set unused slot sequences to `0`.

Use `0` for the absent selected or occupying shuttle and for a slot with no observed monitor event. Boolean cells accept `TRUE`, `FALSE` or numeric 0/1. On an observed event, use the sequence, station, shuttle and enum preserved by the capture. For numeric station codes, add `stationNames` to `scanCapture` with exact raw text keys and the imported station names as values. For numeric detection codes, use the project declaration below or supply a reviewed `eventNames` map with the exact capture cell text as keys. For example, `{"1.0000": "Inspect"}` maps a recorded station code once the capture defines that correspondence.

Read only the window-specific columns for each selected phase. A fault needs its raw `statusId`. The result details are read when `resultPresent` is true. The detection details are read when the event sequence is positive. All columns still need headers so missing signal definitions surface before review.

## Keep recording the next held request

With br-studio 0.67.0 or later, set `scanCapture.holdThroughScan` to the inclusive end of the hold window, later than `nextHoldScan`. Record every PLC scan from the first hold through that end, with all six next-hold fields and the three HMI fields in the table. Use the same heartbeat exposed by the HMI and capture a window within one nondecreasing span of that counter. [Hold and HMI review criteria](cycle-trace-review.md#verify-the-held-request-through-the-reopen)

With br-studio 0.78.0 or later, use `holdThroughScan: "last"` when the capture ends while the next request is still held. The review uses every recorded scan after `nextHoldScan` through the end of the file and reports the resolved index in `cycleTraceReview.scanCapture.holdThroughScan`. It requires at least one subsequent scan. Use an explicit scan index when the file continues past the held interval.

## Verify the motion inputs in the saved scan file

With br-studio 0.59.0 or later, record the outbound station's `ExitVelocity` and `ExitAcceleration` in the same PLC task sample as Release. The optional default column names are `inspection.exitVelocityMps` and `inspection.exitAccelerationMps2`. Map other CSV headers or AS chart titles under `scanCapture.columns`. Preserve the original decimal strings including exponent notation and trailing zeros. Use m/s and m/s².

Pass both expected inputs as decimal strings to `cycle_trace_review` and use the RUC and LaunchPad files from a build with `verifyLaunchPadMotionLimits`. The check uses the exact Release-edge row. A blank cell or an absent observation on that scan leaves the motion check incomplete. Read `cycleTraceReview.scanCapture.releaseMotionColumns` for the source columns and `cycleTraceReview.outbound.releaseMotion` for the comparison. [Expected inputs](station-trace-review.md#check-the-motion-inputs-on-the-release-edge)

### Capture the command and the release count together

Use one task sample for the rising Release flag and the two command inputs applied to the station function block. Preserve the inputs at that invocation and serialize the latched values into the corresponding scan row. Keep the same application release counter in `hold.releaseTotal` from the first outbound scan through the first next hold and the HMI reopen window.

For a counter of release attempts, count the low-to-high Release transition once. For a counter tied to completion or arrival, capture its actual increment and set the matching `releaseTotalEvent`. In the combined review request, supply both expected command values and the counter event. Retain the matched HMI session and the build with `verifyLaunchPadMotionLimits`. The resulting `outbound.releaseMotion` shows the recorded inputs and compiled settings, and `releaseTotalReview` shows the counter's baseline and next-hold value. [Counter milestone review](cycle-trace-review.md#check-when-the-release-total-increments)

In the AS4.12 / J4.93 synthetic rehearsal, the PLC published 0.5 m/s and 4 m/s² at Release scan 103 and incremented the attempt counter from zero to one once. The RUC matched the saved in-plane assembly limits of 0.75 m/s and 8 m/s². The count held at one through the HMI reopen. The replay flagged a different expected acceleration and a ReleaseDone counter milestone. Moving the commands to the following scan left the Release-edge check incomplete.

## Record the recipe from the start of inspection

For `verifyRecipeDuringInspection`, start the selected `inspectionScans` range while `inspection.inspectionBusy` is clear for the selected request and shuttle. Record the five `inspection.recipeObservation.` fields on every scan from the first busy rise through the accepted result. Keep recording across any intervening clear scans. A capture that starts busy leaves the start unverified. [Inspection recipe review](cycle-trace-review.md#check-recipe-continuity-during-inspection)

## Record the recipe from result acceptance

For `verifyRecipeFromResult`, record the five `inspection.recipeObservation.` fields starting with the scan that contains the approved, acknowledged result for the active request and shuttle. Keep recording through Release. Capture the sample scan for each observation and preserve the product label as text. Leave cells blank on rows where no observation was acquired. [Result-to-Release recipe review](cycle-trace-review.md#check-recipe-continuity-from-the-accepted-inspection-result)

## Record the recipe on the Release scan

For `verifyRecipeAtRelease`, map the PLC observation to `inspection.recipeObservation.sampleScan`, `inspection.recipeObservation.shuttleId`, `inspection.recipeObservation.active`, `inspection.recipeObservation.name` and `inspection.recipeObservation.productLabel`. Use exact text for the name and label, including any leading zeros in the label. The matched observation goes on the same scan row as the rising Release flag. Other rows may leave these cells blank. [Match the recipe on the Release scan](cycle-trace-review.md#match-the-recipe-on-the-release-scan)

### Record the recipe at the next hold

For `verifyRecipeAtNextHold`, record the same five fields with the `hold.recipeObservation.` prefix on the first next-hold row. If one PLC sample stream serves both phases, map the inspection and hold roles for each field to the same physical column. Br-studio reads the hold observation at `scanCapture.nextHoldScan`. [Next-hold recipe check](cycle-trace-review.md#match-the-recipe-at-the-next-inspection-hold)

### Keep recording the recipe through both travel legs

For `verifyRecipeThroughTransfer`, populate the five `inspection.recipeObservation.` fields from Release through the last inspection row. Use the same fields with the `return.recipeObservation.` prefix on every return row up to the first next hold, and `hold.recipeObservation.` on the next-hold row. Map the three roles for each field to one physical column if the PLC records one observation per scan. Leave cells before Release blank when no observation was taken. [Recipe transfer review](cycle-trace-review.md#check-recipe-continuity-from-release-to-the-next-hold)

### Keep recording the recipe during hold

For `verifyRecipeThroughHold`, populate the same five `hold.recipeObservation.` columns on every held scan from `nextHoldScan` through `holdThroughScan`. Record each observation's actual sample scan. A blank cell leaves the requested recipe review incomplete. A stale sample or a changed recipe, label or shuttle fails the review. [Extended hold recipe review](cycle-trace-review.md#check-recipe-continuity-through-the-extended-hold)

## Check station positions in the scan file

Map the five optional position columns to the recorded PLC sample fields and set `positionToleranceMicrometres` in the cycle review request. Check the source position on the Release edge and the destination position on the accepted arrival scan. Use the position sample's own scan index and shuttle ID. Preserve coordinate text in metres and the sample validity flag. Blank values are permitted where the capture provides no observation. Read `cycleTraceReview.scanCapture.positionColumns` for the selected headers and `cycleTraceReview.outbound.positionReview` for the comparison. [Position checks and required RUC evidence](station-trace-review.md#check-position-at-the-two-station-events)

For the return and hold check, map the same five field names under the `return.` and `hold.` prefixes and set `returnPositionToleranceMicrometres`. You can map the same physical column to the same position field across phases. For example, use one captured X column for `inspection.positionXM`, `return.positionXM` and `hold.positionXM`. Keep each different field in its own column. [Return and hold witnesses](cycle-trace-review.md#verify-positions-on-return-and-at-the-next-hold)

For waypoint evidence, keep intermediate position rows in both legs and pass `waypointToleranceMicrometres` in the request. Use the same position columns as for station witnesses. [Check both waypoint sequences](cycle-trace-review.md#run-the-review)

For sampled speed, add the recorded monotonic position acquisition time under the `inspection.` and `return.` prefixes. Map the time signal explicitly when the capture header differs and set `verifySampledSpeed` in the request. Use a common clock within each leg and retain the original integer microsecond values. [Sampled speed criteria](station-trace-review.md#check-sampled-in-plane-speed)

Set `maxSampleIntervalMicroseconds` in the review request to enforce the permitted time gap between usable position samples. Keep the original scan rows when a position sample is unavailable so the report can distinguish the missing observation from a missing PLC scan. [Sampling interval check](station-trace-review.md#limit-the-interval-between-position-samples)

For a shared clock, add `verifyPositionTimeHandoff` to compare the last outbound and first return timestamps. When both windows use the same recorded acquisition signal, map both time fields to that one column. [Handoff rules](cycle-trace-review.md#compare-timestamps-at-the-handoff-between-legs)

### Review one timed X/Y stream across both legs

Pin the route positions and explicit X and Y read axes in both native build requests. Pin the in-plane motion limits when sampling speed. Record the position's own scan index, shuttle ID, validity, X and Y in metres, and acquisition time in microseconds. Preserve the separate scan record time on the same clock when checking sample age. [Pin assembly read axes and positions](native-build.md)

When one position stream feeds the cycle, map each recorded position column to its same role under `inspection.`, `return.` and `hold.`. If outbound arrival and return occupancy share a PLC scan, map them to the same observed position and acquisition time. Select the station and waypoint tolerances, the sample age limit, and the sampled-speed and clock-handoff checks that apply to the run. Retain the accepted scan and shuttle for each position witness. [Review the position handoff](cycle-trace-review.md#compare-timestamps-at-the-handoff-between-legs)

Use the position review results with the captured clock and HMI receipts. The sampled-speed result describes displacement over recorded intervals. Preserve the compiled assembly limit and the contributing samples for any reported interval. [Sampled-speed inputs and outputs](station-trace-review.md#check-sampled-in-plane-speed)

The AS4.12 / J4.93 synthetic rehearsal published nine X/Y samples using the PLC task clock. It matched the station positions, all three waypoints and the common outbound and return sample at scan 107, then matched the HMI reopen. Peak displacement rates were about 0.30 m/s outbound and 0.60 m/s on return against the compiled 0.75 m/s limit. Separate replay controls flagged an over-age waypoint, a position from a different PLC scan, and a timestamp disagreement at the handoff.

## Decode events from the saved project and RUC

Use the [enum declaration lookup](build-preflight.md#read-explicit-enumeration-values) to inspect the selected library's event map during preflight. The scan review below verifies the definition against the retained build and RUC.

With br-studio 0.33.0 or later, set `scanCapture.eventEncoding` to `"project-mptraffic"` to verify event codes against the selected build. Leave out `eventNames` in this mode. The decoder reads the explicit `MpTrafficShDetectionEnum` values from the project's registered `Logical/Libraries/MpTraffic/MpTraffic.typ`. It checks that the library descriptor's version agrees with the .apj selection, that the source read set matches the retained build manifest and that the saved IA32 `MpTraffic.br` matches the RUC member byte for byte. The scan review reports the library version, type declaration hash, binary hash and event map.

CSV cells may hold an exact integer or its whole-valued decimal form, such as `2.0000`, or the member name. Unknown values and `NONE` fail when a slot records a consumed detection. A recognized assignment or pass-through keeps its own identity and cannot satisfy an arrival. If the project has no verified saved library definition or the RUC differs, the requested check reports an issue. [B&R detection enum](https://help.br-automation.com/#/en/4/motion/mapp_6d/bibliotheken/mptraffic/datatype_constants/mptrafficshdetectionenum.html)

For captures with trusted enum names or a separately verified `eventNames` map, omit `eventEncoding`. Retain the mapping and its version provenance alongside the trace.

## Check the consumed-event sequence in every scan

With br-studio 0.32.0 or later, set `scanCapture.monitorCheckpoints` to true to require four additional columns.

| Destination monitor | Columns |
| --- | --- |
| Inspection leg destination | `inspection.monitorSequenceBeforeScan` and `inspection.monitorSequenceAfterScan` |
| Return leg destination | `return.monitorSequenceBeforeScan` and `return.monitorSequenceAfterScan` |

Use the same monotonic application sequence as the detection slots. Record the counter before consuming this scan's detections and again after the final consumption in that task scan. Increment once for each actual consumed detection before copying its slot. Retain the original sequence on an observation that repeats. Keep each monitor's sequence independent. A scan that consumed no detections has equal before and after counters.

The first inspection row begins after the old queue has been drained and before Release. The first return row witnesses the returned shuttle occupying the return source before the return arrival. The tool uses each first row's before value for its leg baseline. The corresponding JSON baseline fields can be omitted in this mode. When supplied, they must match the captured values.

For each scan the checker compares the before value with the running sequence, walks the ordered slots, then compares the after value with the result. A mismatch leaves the cycle incomplete, including when an unrecorded consumption occurs on the final scan. Keep monitor health and queue occupancy evidence available to assess loss before the application consumed an event. [B&R station monitor behavior](https://help.br-automation.com/#/en/4/motion/mapp_6d/bibliotheken/mptraffic/function_block/mptrafficstationmonitor/fb_mptrafficstationmonitor_functiondescription.html)

### Capture counters and numeric events together

For each destination monitor, snapshot its application sequence before consuming any available events in that scan. Advance it for every new consumption, including a pass-through or an arrival for a different shuttle. Copy the sequence, station, shuttle ID and raw event to the same scan row before publishing it. Keep the starting baseline when a previously consumed slot is observed again. The arrival check uses a fresh matching event after Release.

Set both `monitorCheckpoints: true` and `eventEncoding: "project-mptraffic"` in `scanCapture`. Omit the explicit monitor baselines to derive them from the first before-counter values. Keep the aggregate start and end values in `cycleTraceReview.scanCapture.monitorSequences` and the enum and binary provenance in `cycleTraceReview.scanCapture.eventEncoding`. Save the original monitor validity and queue observations with the capture to assess losses before the PLC consumed a detection. [Packaged numeric enum review](#decode-events-from-the-saved-project-and-ruc)

In the AS4.12 / J4.93 rehearsal, the PLC published its synthetic consumption records with the full cycle and HMI reopen capture. The outbound monitor advanced from 51 to 54 and the return monitor from 80 to 81. The review decoded the raw codes from the verified MpTraffic 2.02.0 build and accepted only the matching fresh arrivals. It reported a conflicting baseline, an unaccounted-for return consumption on the final scan and a NONE code in an occupied detection slot.

### Check the station monitor queue observations

With br-studio 0.121.0 or later, add the optional queue review to the same `scanCapture` descriptor. Select the maximum observed backlog for the run. This example uses 1.

```json
{
  "monitorCheckpoints": true,
  "monitorQueue": {"maximumRemainingShuttleCount": 1}
}
```

For each scan in the two selected leg windows, record the values below using both the `inspection.` and `return.` prefixes. Map alternate headers through `scanCapture.columns`. Record the input applied to the single station monitor call for that scan and the raw outputs from that call, at the same acquisition point as the consumption counters.

| Suffix | Recorded field |
| --- | --- |
| `monitorGetNextShuttle` | `GetNextShuttle` input level, including low scans |
| `monitorActive` | `Active` output |
| `monitorError` | `Error` output |
| `monitorStatusId` | Raw `StatusID` output |
| `monitorRemainingShuttleCount` | `RemainingShuttleCount` output |

The review requires active, error-free observations and checks the count against the inclusive limit. It attributes each new consumption to a low-to-high change witnessed in two consecutive scan rows. Preserve a low observation before the first consumed read. A rising input can occur without consumption. The report gives checked scans, rising edges, consumed events and peak observed depth per monitor. When this check finds a failed queue sample, `monitorQueueReview` records the first failure with its raw status, input level and count.

The peak covers the captured output samples. Queue changes can include arrivals between calls. Use Logger and the matched simulator to investigate losses or transitions between samples. [Station monitor function description](https://help.br-automation.com/#/en/4/motion/mapp_6d/bibliotheken/mptraffic/function_block/mptrafficstationmonitor/fb_mptrafficstationmonitor_functiondescription.html)

An AS4.12 / J4.93 mock-queue rehearsal wrote the signals in the same PLC CSV as the HMI reopen. The review accounted for three outbound reads and one return read, and the peak remaining count was one in each monitor. The unchanged capture passed with a limit of one and was incomplete with a limit of zero. Isolated controls also reported a held-high read input and a monitor fault.

## Check the release total across both legs

When `releaseTotalEvent` is set on the cycle request, use `hold.releaseTotal` for the same sampled counter from the start of the outbound leg through the first next-hold scan. If the export uses a different header or chart title, map it through `scanCapture.columns`. Use the value published to the HMI when pairing with a status report. [Event selection and review](cycle-trace-review.md#check-when-the-release-total-increments)

## Record one clock for cycle timing

Use `verifyScanClock` in the cycle request and map the recorded clock column to `scanTimeMicroseconds` in `scanCapture.columns`. Use a nonnegative integer microsecond value at the same task position on every selected PLC scan through the first next hold. In an Automation Studio chart, use the captured clock signal as a data column. The chart's time coordinates still serve the chart alignment check. [Cycle clock review](cycle-trace-review.md#measure-the-cycle-intervals-with-a-recorded-clock)

For `maxPositionSampleAgeMicroseconds`, record the PLC scan and the X/Y acquisition as separate timestamps on that same clock. Map the X/Y acquisition times through `inspection.positionTimeMicroseconds` and `return.positionTimeMicroseconds`. Include `hold.positionTimeMicroseconds` when checking the return and next-hold positions. [Position sample age review](cycle-trace-review.md#check-position-sample-age)

### Sample the AS4 runtime clock

For the AS4 ARsim capture task, register `AsIoTime` and sample `AsIOTimeStamp()` once at the same point in each scan as the station observations. The installed declaration returns the I/O system timestamp as a `DINT` in microseconds. Start a new elapsed-time series at zero on the first recorded scan. Use the same elapsed series across the outbound and return observations and the next hold. Write it as `scanTimeMicroseconds` in the same CSV row as the sampled values. [B&R AsIOTimeStamp help](https://help.br-automation.com/#/en/4/libraries%2Fasiotime%2Ffbks%2Fasiotimestamp.html)

For a bounded capture, interpret each raw timestamp as an unsigned 32-bit counter. Calculate the difference from the previous sample, accounting for the wrap from 4,294,967,295 to zero, and accumulate the differences. Treat a zero or implausibly large difference as a capture error. When using `brsitoa` for the CSV, check that the accumulated value stays within 2,147,483,647 µs before converting to `DINT`. Start a fresh capture after a task restart. Keep the task period in the run record as configuration and take the elapsed interval from the recorded clock.

Run the full cycle review with `verifyScanClock` and retain `cycleTraceReview.scanTiming.clock` and `scanTiming.intervals`. The elapsed span ends at the first next hold. The HMI reopen and later held scans are verified separately through the same retained CSV. Use the measured interval to exercise the comparator in a rehearsal and use an approved threshold for the target run. [Elapsed-time limit review](cycle-trace-review.md#measure-the-cycle-intervals-with-a-recorded-clock)

In the AS4.12 / J4.93 synthetic rehearsal, the PLC published 161 timestamped scans in the same session as the HMI reopen. The measured interval from the scripted Release to the first next hold was 1,600,013 µs over eight scans. The review accepted a limit of 1,600,013 µs and rejected 1,600,012 µs while retaining the measured interval.

## Review the output

Run `br-studio run --request <request.json>` and retain the response with the descriptor, scan file and build receipts. Missing boundary scans or an internal gap leave the cycle incomplete. Duplicate or decreasing scan indexes, a changed scan file, malformed required values or unaligned chart signals produce issues. The existing cycle reviewer still checks request identity, event continuity, return and the next hold. Compare with a same-session HMI report when validating the page reopen. If `arsim_status_smoke` retained the file in that runtime, point `scanCsv` to the retained copy and set `requireSessionScanCapture` to require the receipt. [Same-run scan retention](arsim-status-smoke.md#retain-a-scan-file-from-the-same-runtime)
