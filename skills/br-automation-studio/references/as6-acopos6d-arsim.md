# AS6 ACOPOS 6D simulation and PLC-hosted mapp View

Use this workflow for a saved Automation Studio 6 simulation configuration with ACOPOS 6D, a Planar Motor Simulator, and a PLC-hosted mapp View page. For B&R Help access and tool selection, start with the [AS6 Agentic Bridge guide](as6-agentic-bridge.md). For a saved-project check, use [project_inspect](project-inspection.md) with the actual configuration and CPU.

- [Prepare the saved copy](#prepare-the-saved-copy)
- [Check saved source](#check-saved-source)
- [Build and check the package](#build-and-check-the-package)
- [Stage and verify one runtime](#stage-and-verify-one-runtime)
- [Verify independent virtual shuttle routes](#verify-independent-virtual-shuttle-routes)
- [Display live puck positions in Paper](#display-live-puck-positions-in-paper)
- [Leave the verified page running](#leave-the-verified-page-running)
- [Diagnose build and runtime symptoms](#diagnose-build-and-runtime-symptoms)
- [Retain the evidence](#retain-the-evidence)

## Prepare the saved copy

Record the selected configuration, CPU and controller catalog revisions, installed package builds, and simulator version. The verified reference used AS **6.9.0.172**, Runtime **6.9.3**, mapp Motion **6.9.2.106**, mapp 6D and MpTraffic **3.9**, mapp View **6.9.0**, OPC UA C/S **6.8.0.31**, PVI **6.9.0.92**, and Planar Motor Simulator **117.27.14**. Check the compatibility row for the versions in the current project. [B&R complete simulation](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/vollstandige_simulation.html) · [B&R compatibility table](https://help.br-automation.com/#/en/6/motion/mapp_6d/allgemeines/_systemvoraussetzung.html)

| Area | Save and check before building |
| --- | --- |
| CPU and assembly | Use a disposable copy. In the selected CPU's `Hardware.hw` save `<Parameter ID="Simulation" Value="1" />`. For complete ACOPOS 6D simulation, match the 6D controller's POWERLINK interface and node to the assembly configuration. In the verified X20 fixture they were `IF3` and node `20`. |
| PLC heartbeat | Select the OPC UA C/S package explicitly in the `.apj`. Register its `.uacfg` and `.uadcfg` and map the intended counter in the `.uad`. Match the HMI `.uaserver` port to the PLC OPC UA listener. Grant the test identity only the reads it needs and bind the numeric output one way. The verified namespace was `http://br-automation.com/OpcUa/PLC/PV/`. |
| Traffic Manager | Register the manager, object list and mapping list under the selected CPU. Keep compiled module basenames within ten characters. Give stations and waypoints IEC-safe names because the build generates global declarations from them. Inspect the typed endpoints and links with `project_inspect`. |
| Assembly6D widget | Use the installed widget library matching the selected mapp 6D package. Link `mpLink` and `mpLinkTrafficManager` to the selected assembly and manager. The 3.9 widget schema requires `<Properties><productLabel /></Properties>` for an empty product-label collection. Enable `showAdditionalTrafficManagerInfo` for labels. Give `6DData` an existing target path and add it to the mapp View Server file device whitelist. |

Keep the connection, heartbeat and Traffic Manager checks independently observable. A passive `MC_BR_AsmReadInfo_Acp6D` and `MpTrafficMonitor` are enough to verify assembly validity and object counts for the display workflow. [B&R widget library](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/widget_bibliothek_in_mapp_view_einfugen.html) · [B&R widget links](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/widget_verwenden_und_traffic_manager_verlinken.html)

## Check saved source

Run `br-studio operation-help as6_mappview_source_check` to verify that the installed CLI has the operation. Use the saved `.apj`, configuration and CPU in a request.

```json
{
  "schemaVersion": 1,
  "workspace": "as6-simulation",
  "operation": "as6_mappview_source_check",
  "arguments": {
    "project": "HmiProbe/HmiProbe.apj",
    "configuration": "ARsim",
    "cpu": "X20CP1684"
  }
}
```

Run `br-studio run --request <request>`, or add `--format markdown`. The report reuses saved-project inspection and records the exact read-set SHA-256. For AS6 with mapp 6D 3.9 and mapp View 6, it checks the selected CPU's `Simulation` flag, the verified traffic-module basename limit, the reserved object name `EXIT`, and the Assembly6D `Properties/productLabel` collection in registered logical content. It also checks the selected CPU's registered mapp View server config and, for linked Assembly6D content, the saved `6DData` device and server whitelist. The report flags the known OPC UA C/S 6.0.0 startup pairing and missing explicit provider selection for review.

An `issues` result identifies source errors. A `partial` result identifies warnings or a version outside the verified scope. Review `result.as6SourceCheck`, `diagnostics` and the selected CPU before running the native build. Record native validation, package checks and runtime readback with their own receipts.

## Build and check the package

Use separate short paths for the saved project copy, temporary files and build output. Record the exact `BR.AS.Build.exe` binary, arguments, exit code and native summary. Run the package check after the build has completed. Substitute the actual paths and configuration in the example.

```powershell
& $builder $projectCopy -c $configuration -t $temporary -o $binaries -simulation -buildRUCPackage -buildMode Build
python .\skills\br-automation-studio\scripts\check_as6_mappview_ruc.py $ruc --runtime 6.9.3
```

The package check reads the archive and returns JSON with its SHA-256, ARsim metadata and mapp View members. It requires `AR000`, `AR Simulation`, the Windows `IATRRunner.dll` and the packaged web entry. An archive containing `libIATRRunner.so` fails the check. This is the pre-staging check for AS6 packages with mapp View. [B&R command-line build](https://help.br-automation.com/#/en/6/programming/build_commandline.html) · [B&R RUC generation](https://help.br-automation.com/#/en/6/automationruntime/enhancedtransfer/handling/export_ruc/export_ruc_commandline.html)

## Stage and verify one runtime

1. Stage the checked RUC with PVI 6 `OfflineCommissioning` using target `ARSim` and `Start=0`. Use a fresh destination and an ASCII `.pil` file. Require a successful PVI result and the staged `ar000loader.exe`. [PVI staging command](as6-agentic-bridge.md#stage-the-ruc-with-pvi-6)
2. Start the isolated runtime. Verify that the selected loopback listeners belong to that instance. Let the cold-start and configuration restart settle before evaluating the page. If startup times out, record the last boot stage and listeners and read the system log when the owned ANSL endpoint is available.
3. Use PVI to record PLC status, two increasing heartbeat samples, and assembly `Valid` and `ErrorID`. Export `$motion`. Confirm an established simulator connection and the matching event. The reference run recorded **1081672481**, `Valid=TRUE` and `ErrorID=0`. [Runtime and motion log commands](as6-agentic-bridge.md#verify-the-runtime-and-motion-log)
4. Check HTTP 200 and an advancing heartbeat in the browser. Read the named OPC UA node in the same runtime and record the session's `UserAccessLevel`. Repeat the browser observation after leaving and reopening the page. For the Assembly6D display, capture both `/FileDevice:6DData/<name>.svg` responses and verify the visible overlay in each document. Compare the visible route with the passive manager status and station and waypoint counts.

For mapp 6D 3.9, identify directed lines by `path_<source>_to_<destination>` and labels by their `component-id` within the selected Traffic Manager overlay. Check the full object identity alongside the label text. In the verified fixture the IDs retained `EntrySta`, `InspectWp` and `ExitSta` while the browser displayed `Entr`, `Insp` and `Exit`. [B&R blank-widget troubleshooting](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/faq.html)

## Verify independent virtual shuttle routes

Use one station table for the saved Traffic Manager objects and mappings and for the PLC's Core Motion dispatch. Give each station exactly one successor in its own route. For a closed route with two virtual shuttles, reserve the destination and allow one in-flight move per route. Keep the origin occupied until the move completes, then advance the puck's station and release the origin. Retain the first error or aborted command for diagnosis.

Virtual shuttles created with `MC_BR_VirtualShCreate_Acp6D` start at the origin. Copy the returned shuttle reference into storage for that puck before resetting the create block, then use that same reference for movement and position readback. Assign each puck a starting station before admitting cyclic moves. They are software points and have collision detection disabled. [B&R virtual shuttle behavior](https://help.br-automation.com/#/en/6/motion/mapp_6d/bibliotheken/mcacp6d/function_block/mc_br_virtualshcreate_acp6d/fb_virutalshcreate_functiondescription.html)

For this AS6 fixture, require `DiagCpuIsARsim()` and an explicit local start before issuing commands. In a linked simulated assembly that starts in ErrorStop, capture the state and logger first. When the test explicitly opts into recovery, issue one `MC_BR_AsmReset_Acp6D` and check for Disabled before calling `MC_BR_AsmPowerOn_Acp6D`. Require both `mcACP6D_READY` and `mcACP6D_STATE_OPERATION` before commanding virtual moves. These are separate from the connection and reference checks. The three-route example reached both states after the reset and enable sequence. [B&R reset behavior](https://help.br-automation.com/#/en/6/motion/mapp_6d/bibliotheken/mcacp6d/function_block/mc_br_asmreset_acp6d/fb_mc_br_asmreset_acp6d_functiondescription.html) · [B&R assembly power-on](https://help.br-automation.com/#/en/6/motion/mapp_6d/bibliotheken/mcacp6d/function_block/mc_br_asmpoweron_acp6d/fb_assemblypoweron_functiondescription.html)

Compare the live `MC_BR_ShReadInfo_Acp6D` position trace with the station graph. Verify each stable shuttle ID visits all its own stations in order, the reserved station is vacant, and independent routes move concurrently. Check visible station labels and directed links separately. When Core Motion issues the commands, a rendered Traffic Manager graph and an active monitor establish configuration and display, while addressed position samples establish movement. [B&R absolute in-plane moves](https://help.br-automation.com/#/en/6/motion/mapp_6d/bibliotheken/mcacp6d/function_block/mc_br_moveinplane_acp6d/fb_moveinplane.html)

An explicit PLC rehearsal mode can exercise the same dispatcher with positions calculated in the task. Identify the position source in the PLC-hosted page, runtime receipt and replay. Bind station, target, position and completed moves one way to read-only OPC UA status values. Keep start and recovery commands outside the browser status map. On the reopened page, check each visible row and confirm that all five move counts continue advancing. The three-route fixture verified two pucks on each of two three-station paths and one puck on a four-station path, with position samples from the native Core Motion case and a separate PLC rehearsal.

## Display live puck positions in Paper

Use the saved station table to draw the paths and station labels. Assign a stable SVG ID to each puck. Project the addressed position readback into the drawing's coordinate system using the same scale and reversed screen Y axis. Publish one completed transform array from the PLC task and bind it one way to Paper `transform`. Use marker visibility to separate the parking sequence from routed movement. The Assembly6D graph and the addressed PLC reads remain independent verification points. [B&R Paper concept](https://help.br-automation.com/#/en/6/visualization/mappview/widgets/drawing/paper/konzept.html)

For mapp View 6.9.0, keep inline `svgContent` on one line. XML character references for line feeds can become literal line breaks in the generated JavaScript string even when the native build reports zero errors. Run `as6_mappview_source_check` on the registered content, then parse the compiled widget options before staging. Check visible marker identities and changing positions after reopening, along with the source's station, target and move counters. Paper uses a separate target entitlement. [B&R Paper licensing](https://www.br-automation.com/en-in/products/accessories/technology-guard/1tgmppaper20-01/)

## Leave the verified page running

The five-puck example verifier supports `--serve` for an interactive viewing session. Start it with the retained checked RUC, a new staging directory, and a new evidence directory. Select the intended motion or rehearsal mode explicitly. Wait for `serving` in the runtime receipt, then open the loopback URL on the Windows workstation. The supervisor verifies that the listeners belong to the ARsim instance it launched.

Create `stop.request` inside that session's evidence directory to close it. Confirm `stopped` and the empty Windows job in the receipt. Keep the evidence directory and leave the runtime directory in place while the page is in use.

## Diagnose build and runtime symptoms

| Symptom or search term | First check | Evidence to confirm |
| --- | --- | --- |
| `9306` or `maximum possible length of "10"` | Shorten the generated module basename and update its package registration. | Native compiler no longer reports the module-name error and the right module is in the RUC. |
| `1126` or `Expecting 'END_VAR' before 'EXIT'` | Review the station and waypoint names that generated `TrafficElements.var`. Rename the reserved IEC name and update its mapping references. | Expected declarations and typed endpoints resolve before the native build passes. |
| `XSD validation failed`, `Properties` or `productLabel` | Use the schema shipped with the selected widget library. Add its required empty collection when the 3.9 widget has no product labels. | Native content validation passes and the desired widget is in the compiled page. |
| `XSD validation failed`, `duplicate key sequence` or `uniqueZindex` | Assign each widget in the affected mapp View content a unique `zIndex`. Preserve the intended front-to-back order. | The native mapp View content-validation step passes. |
| `as6_paper_inline_svg_line_break` or empty Paper and Assembly6D layers on a mapp View 6.9.0 page | Inspect the decoded inline `svgContent` and the packaged page script. Use compact inline SVG or a registered `svgFilePath`. | The compiled options parse and the browser renders the expected layers. |
| `5077` or `role ... is not defined` | Reconcile the role, `UaDvConfig.uadcfg` default view and intended identity. | The map compiles and direct OPC UA reads report the expected session access. |
| Service mode, `UaCoalPrv`, `5158`, `9650` or `uaPrvModelChangeCommit` | Compare the project selector and the packaged OPC UA provider with the intended Runtime. The failing reference build selected OPC UA C/S 6.0.0. | The matching provider is packaged and the new run reaches cyclic readback. |
| `AR000` with `libIATRRunner.so` or no mapp View HTTP listener | Run the package check first. If the payload is correct, check whether the same instance has finished the configuration restart and opened ANSL, OPC UA and HTTP. | The archive has the Windows addon, and the owned HTTP listener returns the expected page. |
| `1081672481` followed by `-1065795583`, or `CommunicationReady` with `mcACP6D_ERRORSTOP` | Check the assembly state after startup settles, export `$motion`, and read `MC_BR_AsmGetErrCode_Acp6D` for the controller's component errors. The connection event and an active Traffic Manager do not establish motion readiness. | Record the assembly state, component errors and addressed move feedback from the same run. |
| `-1065801966` on the first virtual move | Check that the create output was copied before resetting its block and that the move and read functions reference the retained shuttle. | The addressed read returns a valid stable virtual shuttle ID. |
| `-1065803776` with a valid shuttle ID | Check the assembly and controller states before issuing motion. Use the opt-in recovery procedure only in the isolated ARsim example. | Ready and Operation in the same runtime, followed by accepted moves and changing shuttle positions. |
| HMI serves, widget loads, labels or lines appear missing | Check the `6DData` declaration and whitelist, both SVG responses, and the label and line format emitted by the installed mapp 6D version. | Visible labels and directed lines match the selected manager in both browser documents. |

## Retain the evidence

Keep the saved source or a read-set hash, package selections, native log, RUC digest and package check together. In the runtime receipt record owned listeners, PVI and motion log readbacks, served asset hashes, browser observations and direct OPC UA access. Mark the scope of the result as saved-file inspection, build, package check, simulation, or hardware acceptance. The verified AS6 example used a passive synthetic route in ARsim.
