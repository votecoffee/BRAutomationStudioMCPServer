---
name: br-automation-studio
description: Inspect saved B&R Automation Studio projects with br-studio and verify ACOPOS 6D simulation, Traffic Manager and PLC-hosted mapp View. Use for AS6 native build and ARsim diagnosis, AS4 reviewed RUC workflows, LaunchPad readback, Assembly6D widgets, and OPC UA or browser evidence.
---

# B&R Automation Studio

Identify the saved `.apj`, configuration, CPU and Automation Studio version. Start with the [workflow catalog](references/workflow-index.md) for topic and symptom lookup.

## Choose the workflow

| Job | Entry point |
| --- | --- |
| Inspect a saved project, package selections, 6D assembly, Traffic Manager graph or widget links | Use `project_inspect` with the corresponding Physical and Logical trees. [Saved-project inspection](references/project-inspection.md) |
| Build and verify AS6 ACOPOS 6D simulation with a PLC-hosted HMI | Use AS6 native build tools and PVI 6. Check the saved CPU simulation flag and package the Windows IATR addon before staging. Follow the [AS6 runbook](references/as6-acopos6d-arsim.md). For vendor documentation access, see the [Agentic Bridge guide](references/as6-agentic-bridge.md). |
| Build and verify a reviewed AS4 PC simulation | Use the [AS4 native build](references/native-build.md) and the scoped ARsim, browser and OPC UA workflows in the catalog. |
| Review LaunchPad route, geometry, recovery or a saved PLC trace | Choose the relevant procedure from the [workflow catalog](references/workflow-index.md#launchpad-traffic-manager-and-geometry) or the [cycle evidence section](references/workflow-index.md#inspection-station-and-cycle-evidence). |

## Work from the selected evidence

Use `br-studio` on PATH or the checkout's `.local/venv/Scripts/br-studio.exe` if installed there. Use `br-studio operations` and `br-studio operation-help <operation>` to check the selected entry point and schema.

For the verified AS6 3.9 workflow, run [as6_mappview_source_check](references/as6-acopos6d-arsim.md#check-saved-source) on the saved simulation configuration before building. For its mapp View RUC, run the [read-only package check](references/as6-acopos6d-arsim.md#build-and-check-the-package) before staging with `OfflineCommissioning`. For label and route checks, use the SVG conventions emitted by the selected mapp 6D release.

Keep customer source, retained archives and session receipts in the project folder or the checkout's ignored `.local/`. Report the selected configuration, source identity and level of evidence for each check. Update the relevant procedure and catalog when a verified failure changes how the next run should be done.
