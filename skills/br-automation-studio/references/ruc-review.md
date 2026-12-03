# Review the contents of an AS4 RUC package

Use `ruc_review` after a successful [native build](native-build.md). Supply the saved `.apj` and the retained directory with `job.json`, `plan.json`, and the RUC at its receipt-relative path. The directory can move as a unit. The source project can also move if its staged files and filenames still match the plan.

## Run the review

Discover the contract with `br-studio operation-help ruc_review`. Write a UTF-8 JSON request without a BOM.

```json
{
  "schemaVersion": 1,
  "workspace": "arsim-package-review",
  "operation": "ruc_review",
  "arguments": {
    "project": "C:/Projects/Example/Example.apj",
    "jobDirectory": "C:/BuildJobs/example-arsim-001"
  }
}
```

Run `br-studio run --request <review-request.json>`. Add `--format markdown` to read the result as a report. If you save both formats, confirm that the RUC and plan hashes agree.

## Check the saved Assembly6D widget before build

With br-studio 0.102.0 or later, run `saved_assembly_widget_review` with the saved project, the expected `assemblyId` and `managerId`, and the selected configuration and CPU. Set `startPageWidgetId` to the exact `ContentId_WidgetId` when several Assembly6D widgets exist. The review follows the default visualization, start page and layout area to a unique saved content and widget. It then verifies both widget links and the Traffic Manager's base assembly. [B&R Assembly6D widget and Traffic Manager](https://help.br-automation.com/#/en/4/motion/mapp_6d/leitfaden/getting_started_mapp_6d/widget_verwenden_und_traffic_manager_verlinken.html)

Read `savedAssemblyWidgetReview` for the widget links, placement and registered assembly and manager paths. A conflict or unresolved reference produces `saved_assembly_widget_mismatch`. Carry the selected widget ID into the RUC and browser checks to verify the generated and running HMI.

### Check the Traffic Manager display option

With br-studio 0.103.0 or later, add `"requireTrafficDetails": true` when the selected widget should display additional Traffic Manager information. The review reads the saved `showAdditionalTrafficManagerInfo` property first. If that property is omitted, it reads the Boolean default from the registered project's `mapp6D` widget metadata. Read `savedAssemblyWidgetReview.trafficDetails` for the value and its source.

Disabled details produce `saved_assembly_traffic_details_disabled`. Missing or unsupported evidence produces `saved_assembly_traffic_details_unverified`. Confirm the rendered traffic information on the deployed browser page with a known Traffic Manager state.

## Verify the default page placement of Assembly6D

With br-studio 0.39.0 or later, add `"startPageWidgetId": "Overview_PlanarDisplay"` to the `ruc_review` request arguments. Use the exact `ContentId_WidgetId` of the Assembly6D widget expected on the default page. The review follows the selected CPU's registered mapp View server configuration and visualization to the saved start page, layout, and area with a direct content assignment.

The report at `rucReview.startPageWidget` identifies the saved files and the matching compiled server configuration, visualization, generated client JSON, and content HTML. The review checks the same content URL in the client map, the single DOM element with the selected ID and Assembly6D class, and the saved and rendered assembly and manager links. This workflow covers the direct AS4 v2 start-page assignment. Continue with the [browser and bundle check](arsim-browser-smoke.md) for runtime evidence.

A build planned with `launchPadWidgetId` automatically checks its pinned widget and requires the saved and compiled links to identify the assembly and Traffic Manager of the reviewed route. Read `rucReview.startPageWidget.launchPadManager` for that manager ID. If you also supply `startPageWidgetId`, use the same widget ID as the build plan. [Plan the widget check](native-build.md#check-the-default-assembly6d-widget)

### Verify the generated Traffic Manager display option

With br-studio 0.104.0 or later, add `"requireTrafficDetails": true` to the `ruc_review` request. Use `startPageWidgetId` to select one widget when several exist. The check reads the saved Traffic Manager detail setting and the literal Boolean option in the generated widget's `brease.setOptions` object. Read `rucReview.startPageWidget.trafficDetails` for both values, their paths and the comparison state.

A compiled `false` produces `ruc_traffic_details_disabled`. An absent option or a value outside the Boolean format produces `ruc_traffic_details_unverified`. Retain the RUC with the verified source read set and confirm the displayed information in the browser when the intended Traffic Manager is running.

For a build planned with `requireTrafficDetails` in br-studio 0.125.0 or later, this review runs automatically for the pinned startup widget. The saved setting and compiled Boolean must match the build evidence. A missing, changed or unsupported value fails the review. [Pin traffic details before building](native-build.md#check-the-default-assembly6d-widget)

## Evidence in the result

| Check | Evidence |
| --- | --- |
| Receipt and source | The plan hash recomputed from `plan.json` matches `job.json`. The job records a successful AS4 ARsim build. The supplied saved tree matches the manifest of staged inputs. |
| Archive | The current ZIP's size, SHA-256, and member count match the job receipt. The reviewer reads selected members directly, using their ZIP CRCs. |
| ACOPOS 6D | Readable XML in the expected `FilesToTransfer/Data0/*.br` modules preserves module identities and assembly–layout and manager–list references. The comparison includes station and waypoint types and the multiplicity of each directed edge. Each compiled endpoint is resolved within its own manager. |
| Pinned motion payloads | For a job built with `verifyMotionPayloads`, the review checks all six SG4/IA32 binary hashes against the plan and the retained job. [Motion payload pins](native-build.md#verify-the-motion-payloads-in-the-ruc) |
| LaunchPad route | For a [build with LaunchPad evidence](native-build.md#bind-the-reviewed-launchpad-export-to-the-build), the review rehashes the job's retained `launchpad/` files and checks the selected compiled manager against the reviewed cycle. Read `rucReview.launchPadRoute` for the result, including `files.exportReview` when the build retained the export review response. |
| LaunchPad segment grid | With `verifyLaunchPadLayout`, the compiled layout must preserve the reviewed layout identity, master grid position and occupied offsets. Read `rucReview.launchPadRoute.layout` for the comparison. [Pinned segment grid](native-build.md#pin-the-imported-segment-grid) |
| LaunchPad object positions | With `verifyLaunchPadPositions`, each compiled station and waypoint must preserve its saved Absolute X and Y in metres. Read `rucReview.launchPadRoute.positions` for the planned and compiled values and moved objects. [Pinned traffic positions](native-build.md#pin-the-reviewed-traffic-positions) |
| LaunchPad Traffic Manager rules | With `verifyLaunchPadRules`, the selected compiled manager's linked lists must preserve the reviewed group names, types and typed roles. Read `rucReview.launchPadRoute.rules` for the planned and compiled rule lists. [Pinned traffic rules](native-build.md#pin-the-reviewed-traffic-rules) |
| LaunchPad station recovery | With `verifyLaunchPadRecovery`, the compiled stations must preserve the declared recovery mode, eligibility flag and indexed Absolute X and Y points. Read `rucReview.launchPadRoute.recovery` for both sets of declarations and the changed stations. [Pinned station recovery](native-build.md#pin-the-reviewed-station-recovery) |
| LaunchPad in-plane limits | With `verifyLaunchPadMotionLimits`, the compiled assembly must preserve both explicit saved limits. Read `rucReview.launchPadRoute.motionLimits` for the raw LaunchPad exit values and the saved-to-compiled comparisons. [Pinned motion limits](native-build.md#pin-the-explicit-in-plane-motion-limits) |
| LaunchPad assembly I/O | With `launchPadReadAxes`, the linked compiled assembly must preserve the typed Input and Output references and the explicit saved read flags. Read `rucReview.launchPadRoute.assemblyIo` for both sets of values. [Pinned assembly I/O](native-build.md#pin-the-assembly-io-and-read-axes) |
| Generated motion globals | For a job built with `verifyMotionSymbols`, retain the generated declaration files at their receipt-relative paths. The review checks their names, types, source lines and file hashes against the saved configuration and job. Read `rucReview.motionSymbols` for the result. [Generated motion globals](native-build.md#verify-the-generated-assembly-and-traffic-manager-globals) |
| Traffic rules | The linked exclusivity groups preserve their names and typed member, entry and exit references. [Traffic rule review](traffic-rule-review.md) |
| mapp View | The expected AS4 content's rendered `brease.setOptions` JSON identifies the widget class, `mpLink` and `mpLinkTrafficManager`. The corresponding Assembly6D script path is present in the archive. |

Read `result.rucReview` for the compiled references, graph and rendered links. A changed archive, missing member, wrong typed endpoint, duplicate edge or changed widget link produces an issue. A recognized module with an unreadable payload can produce a partial result. The JSON retains the diagnosed scope and the elements it could read.

The comparison starts from the supported modules and widgets declared in the saved configuration. For projects with multiple visualizations, use the matching saved build scope when interpreting missing content. The review covers the observed AS4 RUC layout and embedded XML and HTML forms. Assembly geometry, recipe behavior, web-server operation and controller behavior need separate evidence. Builder warnings are reported from the original job alongside the package review status. Use [assembly I/O review](assembly-io-review.md) for compiled I/O references and read-axis flags. Use [ARsim smoke](arsim-smoke.md) for HTTP evidence on a local runtime.
