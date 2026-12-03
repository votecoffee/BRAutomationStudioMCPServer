# Check the AS4 ACOPOS 6D complete simulation prerequisites

Use `simulation_preflight` with a saved project, an explicitly selected AS4 installation, and the intended mapp 6D family. The report combines [installer and library catalog checks](build-preflight.md) with the simulator and native export inputs for the motion rehearsal.

| Reviewed mapp 6D family | Minimum selector covered by this check | Matching B&R simulator release | Windows Installer product version | Reference segment firmware and application data |
| --- | --- | --- | --- | --- |
| 2.4 | 2.4.1 | 117.20.43 | 1.20.43 | 24-8A / 24-01 |
| 2.7 | 2.7 | 117.25.53 | 1.25.53 | 24-9F / 24-01 |

Choose the family from the expected project and hardware version set. The 2.4 row covers the earlier connection rehearsal with the reviewed 2.4.1 package. Use the 2.7 row for a project designed for 2.7 Traffic Manager behavior. [B&R AS4 system requirements](https://help.br-automation.com/#/en/4/motion/mapp_6d/allgemeines/systemvoraussetzung.html) · [2.4.1 release information](https://www.br-automation.com/en/downloads/software/automation-studio/tp-upgrades/v49-tp-upgrade-mapp6d-24110-revinfo/) · [B&R simulator catalog](https://www.br-automation.com/en-gb/downloads/mechatronic-systems/acopos-6d/planar-motor-simulation-tool/)

The simulator catalog lists both `117.27.14` and `117.25.53` as of 2026-11-24. Select `117.25.53` for the reviewed AS4 2.7 row. AS4 Help also pairs 2.8 with `117.25.53` and specifies segment firmware `24-92` for that row. Use the technology package family and full compatibility row to choose the companion releases. [B&R simulator catalog](https://www.br-automation.com/en-gb/downloads/mechatronic-systems/acopos-6d/planar-motor-simulation-tool/) · [AS4 compatibility table](https://help.br-automation.com/#/en/4/motion/mapp_6d/allgemeines/systemvoraussetzung.html)

## Check the workstation before creating the project

Use the [AS4 package media workflow](as4-package-media.md) to identify and review a staged installer before adding it to the workstation.

Use `simulation_environment` with the intended AS4 installation and target family. It inventories the installed mapp 6D, mapp Motion and mapp View selectors. It verifies a manifest for the intended mapp 6D family, an installed mapp Motion candidate at the documented minimum or later, and a mapp View candidate. It also checks the AS build marker and exact Windows Installer registration. Pass the simulator ZIP to compare its bytes with the reviewed media.

```json
{
  "schemaVersion": 1,
  "workspace": "planar-simulation",
  "operation": "simulation_environment",
  "arguments": {
    "studioRoot": "C:/Program Files/BRAutomation4/AS412",
    "targetMapp6D": "2.7",
    "simulatorZip": "C:/Media/PlanarMotorSimulatorV117.25.53.zip"
  }
}
```

The workstation result covers catalog and installer metadata. Once the project exists, use `simulation_preflight` to check the exact saved package choices, selected CPU, Runtime, libraries and export.

## Check a proposed package selection

With br-studio 0.87.0 or later, add all three selector fields to a `simulation_environment` request. Use the selector strings from `catalogSelectors`. The following example shows the additional fields for a 2.4 connection rehearsal. Choose the corresponding family in `targetMapp6D`.

```json
{
  "mapp6DSelector": "2.4.1",
  "mappMotionSelector": "5.29.1",
  "mappViewSelector": "5.24.5"
}
```

Read `simulationEnvironment.packageSelection`. Each proposed selector needs a verified entry from the selected installation. An unavailable exact selector blocks the selection even when the catalog has another release. The report includes the package build, manifest path and evaluated dependency and lockout rules from all three proposed packages. For example, a mapp View manifest can exclude a proposed mapp Motion selector.

The check compares manifest bounds with the installed Automation Studio version and the proposed package selectors. A rule from a verified manifest can still identify a conflict with a proposed selector that is missing from the installation. `deferred` marks rules for Automation Runtime or other selections that need project context. After saving the project, use `simulation_preflight` to verify the actual selectors and selected CPU's Runtime.

## Match the installed catalog to the staged review

With br-studio 0.135.0 or later, add `manifestReport` to the `simulation_environment` request and point it to a completed `simulation_manifest_review` JSON response. The path is relative to the request directory. Br-studio uses the reviewed selectors when the request omits the three explicit selector fields. [Review package media](as4-package-media.md#compare-the-three-manifests-before-installation)

Read `simulationEnvironment.packageSelection.stagedManifestReview` for the receipt SHA-256, reviewed and observed Studio builds, selectors, package builds and manifest hashes. A different selector, build or manifest SHA-256 blocks the package selection. A missing, incomplete or wrong-family review also blocks it.

Save both JSON responses for the handoff. When `packageSelection.state` is `inputs_present`, carry the workstation response into the saved project. With br-studio 0.136.0 or later, the matched workstation report also carries the staged proposal's `reviewedRuntimeVersion` for the saved-project check. [Carry the workstation package review into the saved project](#carry-the-workstation-package-review-into-the-saved-project)

With br-studio 0.137.0 or later, add `runtimeRoot` alongside `manifestReport` to verify the reviewed release's `SG4/Config.xml` under the shared Runtime catalog. Use the directory containing release folders such as `J0493`. The workstation report records the relative manifest path and SHA-256 in `stagedManifestReview.runtimeCatalog`. A missing or unreadable configuration blocks the requested check.

## Verify the 2.7 companion ZIPs

With br-studio 0.48.0 or later, either simulation operation accepts these optional paths alongside `simulatorZip`.

| Argument | Reviewed ZIP |
| --- | --- |
| `controllerFirmwareZip` | `117-025-053.zip`, containing the ACOPOS 6D controller image. [B&R controller firmware](https://www.br-automation.com/en/downloads/mechatronic-systems/acopos-6d/acopos-6d-controller-firmware/) |
| `segmentFirmwareZip` | `FlywayUpdateTool_v1_2_7_FW249F_AD2401.zip`. Its reviewed installer lists several images, including `stator_update_FW249F_AD2401.pmiflwu` for the 2.7 row. [B&R Flyway downloads](https://www.br-automation.com/de-at/downloads/mechatronische-systeme/acopos-6d/acopos-6d-segment-firmware-update-tool-24-92-24-01/) |
| `maintenanceToolZip` | `PMTool117.26.01.zip`. [B&R PMTool downloads](https://www.br-automation.com/en-in/downloads/mechatronic-systems/acopos-6d/pmtool/) |

Read `companionMedia` under the selected operation's result. The `matched` state means the archive's SHA-256 agrees with the reviewed bytes for that role and family. A mismatched ZIP blocks a requested comparison. If a known ZIP is placed in the wrong role, the diagnostic identifies the observed release, including controller firmware supplied as the simulator. An optional companion archive requested for the 2.4 family is reported as unverified.

The archive comparison covers saved media. Windows Installer registration, the actual technology package, the native export, and the installed controller and segment versions have their own evidence.

## Run the preflight

Use `br-studio operation-help simulation_preflight` to discover the contract. Set `configuration` and `cpu` when the saved project offers more than one selection. Give the operation the native `.x6d` exported for the route when available. Include the B&R simulator ZIP to compare it with the reviewed release bytes. Omitting the export lets the report identify the missing artifact alongside any catalog or installation gaps.

```json
{
  "schemaVersion": 1,
  "workspace": "planar-simulation",
  "operation": "simulation_preflight",
  "arguments": {
    "project": "C:/Projects/Example/Example.apj",
    "studioRoot": "C:/Program Files/BRAutomation4/AS412",
    "configuration": "ARsim",
    "cpu": "PC",
    "targetMapp6D": "2.7",
    "simulatorZip": "C:/Media/PlanarMotorSimulatorV117.25.53.zip",
    "launchPadExport": "C:/Projects/Example/Route.x6d"
  }
}
```

Run `br-studio run --request <simulation-preflight.json>`. Add `--format markdown` for the readable report.

## Carry the workstation package review into the saved project

With br-studio 0.89.0 or later, save the JSON response from `simulation_environment` after its three-package `packageSelection.state` reaches `inputs_present`. Set `environmentReport` in the saved project's `simulation_preflight` request to that JSON file. The workstation report may still flag a separate installation or media prerequisite.

The tool compares the reviewed Automation Studio version and all three exact selectors, internal build versions and manifest SHA-256 values with the selected catalog and saved project. Read `simulationPreflight.environmentReview` for the receipt hash and the compared values. An unavailable comparison or changed selector, Studio build, or manifest blocks the preflight. A different catalog root can match when it provides the same reviewed versions and manifest bytes.

When the workstation report retains `reviewedRuntimeVersion`, br-studio 0.136.0 or later also requires the selected CPU to use that exact Runtime release. Read the reviewed and observed Runtime versions in `environmentReview`. When the report has a verified Runtime catalog, the saved-project preflight and the native build planner also compare the selected CPU's manifest path and SHA-256. A relocated catalog can match by file identity. A saved selection can satisfy the package ranges and still differ from the reviewed release. Check the simulator registration, native export and libraries in the same preflight. Use the same receipt to [pin the workstation review in the native build](native-build.md#keep-the-workstation-package-review-with-the-build).

## Verify the installed companion builds

With br-studio 0.88.0 or later, the saved-project preflight applies the same package version checks as the workstation review. For mapp Motion, both the saved selector and the installed `TP.cfg` internal build must meet **5.26**. For mapp View, the saved selector and installed build must both be numeric. An eligible selector with an unsuitable internal build blocks the simulation preflight.

Check `preflight.technologyPackages` for the exact saved selectors, internal builds and manifest paths. The corresponding diagnostic identifies the selected package and the observed values. Correct the package installation or saved selection, then rerun the preflight for the intended CPU.

## Inspect the LaunchPad export structure

With br-studio 0.49.0 or later, set `inspectLaunchPadExport` to true alongside `launchPadExport`. Read `simulationPreflight.launchPadExport.structure` for the XML root, group counts and available IDs and names. The check uses the same bytes identified by the export hash. It recognizes the unqualified top-level `Segments` group and inventories `Stations`, `Waypoints`, `Gates`, `Branches` and `ExclusiveGroups` when present.

The reference is the installed AS4 mapp 6D 2.2 importer. An export outside the observed XML structure produces an `unverified` result with a diagnostic and retains the file identity. Use [the standalone export comparison](launchpad-route-review.md#compare-the-export-before-import) to compare a saved cycle with the export. Use the selected Automation Studio importer for format acceptance and the [LaunchPad route review](launchpad-route-review.md) for the saved and compiled Traffic Manager mappings. [B&R LaunchPad export workflow](https://www.br-automation.com/en/products/software/acopos-6d-launchpad/)

## Carry the reviewed LaunchPad inputs into the build

With br-studio 0.138.0 or later, pass the completed `launchpad_export_review` JSON response as `launchPadExportReport` in `simulation_preflight`. Supply the reviewed `.x6d` as `launchPadExport`. The preflight checks its SHA-256 and records the reviewed save, decoded readback, export and report hashes in `simulationPreflight.launchPadExportReview`. [Compare the export before import](launchpad-route-review.md#compare-the-export-before-import)

Pass the saved-project response as `simulationPreflightReport` to the build commands along with the original three LaunchPad inputs. The build plan rechecks their hashes after comparing the route against the saved manager. Identical copies can be used from a different directory. Keep the standalone export report with the preflight response so the comparison remains traceable. [Use the saved-project simulation preflight](native-build.md#keep-the-saved-project-simulation-preflight-with-the-build)

## Verify the MpTraffic definition before building

Set `arguments.verifyMpTrafficEnum` to true with br-studio 0.34.0 or later when the project contains its registered MpTraffic library. The comparison reads the project .apj, the selected CPU's library references and the saved library descriptor. It compares the detection enum names and integer values with the exact mapp 6D and MpTraffic versions selected from the installed catalog. It also compares the saved and installed IA32 library binaries by SHA-256.

Use `simulationPreflight.mpTrafficDefinition` for the result, both event maps, paths and hashes. A mismatch or unavailable definition blocks the requested verification. Formatting changes in `MpTraffic.typ` can have different hashes with the same event map. The comparison describes the saved selector even when the requested simulation family still has other prerequisites missing. Set the same option in [native build planning and execution](native-build.md#verify-mptraffic-in-the-plan-and-ruc) to retain the verified files through compilation. Review and decode the captured events with [project-bound event decoding](cycle-scan-capture.md#decode-events-from-the-saved-project-and-ruc).

## Read the result

- Check the project's saved selector against the intended family and the installed `TP.cfg`. The report shows each target-family selector and internal build. It checks the exact saved selector, the documented AS, Runtime and mapp Motion minimums, the mapp View selection, and the selected `McAcp6D` and `MpTraffic` library descriptors. Review each package's own Runtime dependency or lockout in Installation evidence. [Package Runtime requirements](build-preflight.md#check-package-runtime-requirements)
- Review the simulator ZIP and Windows Installer results separately. The ZIP SHA-256 identifies an exact previously reviewed release. The installer query checks the known product code and version registered for the current Windows user. The Planar Motor maintenance tool serves a different role. [Windows Installer product state](https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msiqueryproductstatew) · [Windows Installer product metadata](https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msigetproductinfow)
- The native export result records the selected file's size and SHA-256. Geometry, station mappings, recipes and compatibility need the native import and subsequent readback. The report's `inputs_present` state covers the reviewed prerequisites. A run can also report `blocked` or `review_required`. Keep any warnings with the receipt.
- Run the matched simulation separately to establish the TCP connection, observe a shuttle through the route, and check the station handshake. [B&R complete simulation procedure](https://help.br-automation.com/#/en/4/motion/mapp_6d/leitfaden/getting_started_mapp_6d/vollstandige_simulation.html)
