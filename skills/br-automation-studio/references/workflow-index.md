# B&R engineering workflow catalog

Choose the workflow by the evidence you need. Keep the selected Automation Studio version, configuration and CPU in the request.

## Automation Studio, build and runtime

| Need | Workflow |
| --- | --- |
| Read the saved project, package selections, assembly, traffic graph or widget references | [Saved-project inspection](project-inspection.md) |
| Connect the official B&R knowledge MCP endpoint | [B&R MCP setup](bnr-mcp-setup.md) · [AS6 interface selection](as6-agentic-bridge.md) |
| Check the AS6 saved CPU, traffic names, Assembly6D collection and 6DData before compiling | [AS6 saved-source preflight](as6-acopos6d-arsim.md#check-saved-source) |
| Build and verify an AS6 ACOPOS 6D simulation with a PLC-hosted HMI | [AS6 engineering runbook](as6-acopos6d-arsim.md) · [AS6 diagnostic codes and symptoms](as6-acopos6d-arsim.md#diagnose-build-and-runtime-symptoms) |
| Select or validate AS4 installer media, Runtime, catalogs and simulator dependencies | [AS4 package media](as4-package-media.md) · [Build preflight](build-preflight.md) · [Complete simulation preflight](simulation-preflight.md) |
| Compile an AS4 simulation RUC or trace generated IEC links | [AS4 native build](native-build.md) · [Generated motion globals](native-build.md#verify-the-generated-assembly-and-traffic-manager-globals) |
| Read matched compiled motion objects or HMI bindings in an AS4 RUC | [RUC review](ruc-review.md) · [Binding review](ruc-binding-review.md) |
| Trace assembly I/O and read axes | [Assembly I/O review](assembly-io-review.md) |

## LaunchPad, Traffic Manager and geometry

| Need | Workflow |
| --- | --- |
| Compare the saved LaunchPad route and its typed edges with the selected manager | [Route review](launchpad-route-review.md) |
| Follow station legs, waits, recovery and motion values | [Station and recipe review](launchpad-station-review.md) · [Recovery](launchpad-recovery-review.md) · [Motion parameters](launchpad-motion-review.md) |
| Compare distances, segment grid and coordinate frame | [Geometry](launchpad-geometry-review.md) · [Segment layout](launchpad-layout-review.md) · [Coordinate frame](launchpad-frame-review.md) |
| Compare exclusivity groups and typed member, entry and exit references | [Traffic rules](traffic-rule-review.md) |
| Verify concurrent independent station loops with virtual shuttles | [AS6 virtual shuttle route procedure](as6-acopos6d-arsim.md#verify-independent-virtual-shuttle-routes) |

## PLC-hosted HMI, widget and OPC UA

| Need | Workflow |
| --- | --- |
| Check native widget library or package output | [Widget package review](widget-package-review.md) |
| Trace the 6DData device and compare served SVG geometry | [File-device review](layout-device-review.md) · [Generated SVG review](layout-svg-review.md) |
| Verify AS4 loopback HTTP, browser render or direct OPC UA | [HTTP smoke](arsim-smoke.md) · [Browser smoke](arsim-browser-smoke.md) · [Direct OPC UA smoke](arsim-opcua-smoke.md) |
| Tie compiled bindings, live browser and OPC UA reads together in AS4 ARsim | [Combined HMI smoke](arsim-hmi-smoke.md) |
| Verify held values after reopening, panel geometry and labels in the AS4 fixture | [Status reconnect](arsim-status-smoke.md) · [Panel layout rehearsal](arsim-panel-layout.md) |
| Verify AS6 3.9 SVG lines and label associations | [AS6 runtime and HMI checks](as6-acopos6d-arsim.md#stage-and-verify-one-runtime) |
| Verify live per-puck station, target, position and move counts after reopening mapp View | [AS6 route and status verification](as6-acopos6d-arsim.md#verify-independent-virtual-shuttle-routes) |
| Draw live markers from PLC position readback and diagnose empty Paper SVG on 6.9.0 | [Live puck map in Paper](as6-acopos6d-arsim.md#display-live-puck-positions-in-paper) |
| Keep the verified five-puck HMI open for interactive viewing | [Live ARsim session](as6-acopos6d-arsim.md#leave-the-verified-page-running) |
| Diagnose duplicate mapp View `zIndex` or missing widget collections | [AS6 content schema checks](as6-acopos6d-arsim.md#diagnose-build-and-runtime-symptoms) |

## Inspection station and cycle evidence

| Need | Workflow |
| --- | --- |
| Run the first one-shuttle inspection cycle with the AS4 HMI | [Inspection cycle rehearsal](inspection-cycle-rehearsal.md) |
| Publish or review a saved PLC scan capture | [PLC scan publisher](plc-scan-file-publisher.md) · [Cycle scan capture](cycle-scan-capture.md) |
| Verify release, departure and first arrival, or the return into the next hold | [Station trace](station-trace-review.md) · [Cycle trace](cycle-trace-review.md) |

When a verified failure changes a workflow, update the affected procedure and index the symptom, applicable version and proof location. Keep private source and session receipts with the project evidence.
