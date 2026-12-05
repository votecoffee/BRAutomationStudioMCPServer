# Automation Studio 6.9 Agentic Bridge

B&R lists Automation Studio **6.9.0.172** and documents the B&R MCP integration in **AS Code 6.9**. Use the MCP server for B&R Help and examples. Run native engineering commands on the Windows workstation with the matching Automation Studio installation. [AS6 download](https://www.br-automation.com/en-gb/downloads/software/automation-studio/automation-studio-6/automation-studio-v6/) · [AS Code AI assistance](https://help.br-automation.com/#/en/6/ascode/introduction/ai_assistance/ai_assistance.html)

For a new AS6 ACOPOS 6D simulation, start with the [AS6 simulation and mapp View runbook](as6-acopos6d-arsim.md). The [diagnostic index](as6-acopos6d-arsim.md#diagnose-build-and-runtime-symptoms) links symptoms to the saved configuration and evidence to check.

## Choose the interface for the job

| Interface | Use it for | Evidence to retain |
| --- | --- | --- |
| B&R MCP server in AS Code | Look up version requirements, IEC library declarations, mapp View configuration and vendor examples. AS Code configures access to a hosted endpoint. | Returned source links and the applicable Help or library version. [B&R setup](https://help.br-automation.com/#/en/6/ascode/introduction/ai_assistance/bnr_mcp_server.html) · [B&R endpoint announcement](https://community.br-automation.com/t/11705) |
| `BR.AS.Build.exe` | Compile an explicit saved AS6 configuration and optionally generate a RUC for offline review. | Exact Studio build, project/configuration/CPU, source snapshot, exit code, diagnostics and RUC hash. [B&R command-line build](https://help.br-automation.com/#/en/6/programming/build_commandline.html) |
| `as-cli`, when available | Inspect the native project model, list configurations, and evaluate structured diagnostics and simulation support. B&R Denmark's public skill describes a per-project daemon. Access to the linked executable and its presence in the 6.9 installer remain unverified here. | Installed CLI version, discovered help, selected project, JSON output, daemon identity and any files changed. [B&R Denmark AS CLI skill](https://github.com/BRDK-Public/awesome-brdk/blob/main/copilot/skills/as-cli/SKILL.md) |
| Local project and runtime probes | Review LaunchPad routes and widget bindings, then verify one ARsim run against the compiled artifact. Start from the existing AS4 inspection workflows and qualify the AS6 file formats and runtime behavior using a saved fixture. | Input hashes, native build receipt, ARsim and simulator observations, HMI results and direct readback. [Standalone toolset architecture](../../../docs/ARCHITECTURE.md) |

## Connect B&R Help to Codex

Follow the [B&R MCP setup quickstart](bnr-mcp-setup.md) for AS Code 6.9, the Codex configuration and a first mapp 6D lookup. B&R's June announcement uses the earlier command name **AS Code: Copy AI Companion MCP Config**. [B&R announcement](https://community.br-automation.com/t/11705)

B&R's original announcement documented JWT access in **AS Code 6.7** through **Settings → Extensions → AS Copilot → Ascode-access-token**. The 6.7 and 6.9 setup instructions refer to AS Code, the extension that supplies the token. Record the Automation Studio desktop build separately when qualifying the native compiler. [B&R 6.7 launch discussion](https://community.br-automation.com/t/11707)

Use generic B&R questions with the hosted endpoint because the client sends tool arguments to that service. Codex can register the hosted HTTP server and a local stdio server under separate `mcp_servers` entries in `~/.codex/config.toml`. For a local Python server on Windows, use the absolute path to its virtual environment's Python interpreter. [B&R service data handling](https://community.br-automation.com/t/11705/17) · [Codex MCP configuration](https://developers.openai.com/codex/mcp)

A first lookup can ask for the AS6 mapp 6D **3.9** compatibility table and the source link for complete simulation. On December 4, 2026, the authenticated Codex connection listed nine tools and retrieved Complete simulation. A compatibility search returned mapp 6D 3.8 excerpts. Open the live Help table and check the row for the selected package before choosing a simulator version. [B&R AS6 compatibility table](https://help.br-automation.com/#/en/6/motion/mapp_6d/allgemeines/_systemvoraussetzung.html)

## Community MCP options

Use the hosted B&R server for a Help lookup and the existing standalone workflows for offline engineering. Qualify the native AS6 builder on a saved fixture first. These alternatives offer additional integrations to evaluate after that baseline.

| Server | Documented capabilities and qualification points |
| --- | --- |
| AndrewMusser `br-automation-mcp` | The upstream instructions document Studio 4.9 and 4.12 with PVI 4. Review the build invocation, process exit status and ARsim creation on a disposable AS6 project before relying on it with 6.9. The build wrapper has a fixed 60-second subprocess deadline. Codex's `startup_timeout_ms` applies to the MCP startup handshake. `opcua_read_write` exposes both operations in one tool, so enabling it by name grants access to both. [Pinned README](https://github.com/AndrewMusser/br-automation-mcp/blob/3837a5ace2fe6911b477f40f14c2a0e6479bc038/README.md) · [Pinned implementation](https://github.com/AndrewMusser/br-automation-mcp/blob/3837a5ace2fe6911b477f40f14c2a0e6479bc038/server.py) · [Codex config reference](https://developers.openai.com/codex/config-reference) |
| B&R Automation PVI MCP by controlguy-ys | Upstream documents AS4 and AS6 builds, PVI access, transfers and trending. The build tool accepts `BuildAndTransfer`, and automatic connection can take a PLC address from the saved hardware configuration. For a simulator qualification, use a project copy with an explicit simulator target and verify the requested build mode. [Pinned README](https://github.com/controlguy-ys/br-automation-pvi-mcp-server/blob/a533f9c33cb8929e32d76265e0ab4dc4377b1012/README.md) · [Build tool](https://github.com/controlguy-ys/br-automation-pvi-mcp-server/blob/a533f9c33cb8929e32d76265e0ab4dc4377b1012/src/tools/build.ts) · [Target resolution](https://github.com/controlguy-ys/br-automation-pvi-mcp-server/blob/a533f9c33cb8929e32d76265e0ab4dc4377b1012/src/utils/config.ts#L155-L179) |
| `as-help-mcp` | Index local Automation Studio Help for version-specific lookups. Upstream documents parallel AS4 and AS6 instances and native, `uv` and Docker setup options. [Pinned README](https://github.com/br-automation-community/as-help-mcp/blob/36a45fe3d128652566027707e234ae982bef2e6d/README.md) |
| `br-community-mcp` | Search public B&R Community posts and retrieve the original topics. Use alongside version-matched Help when investigating field reports. [Pinned README](https://github.com/br-automation-community/br-community-mcp/blob/c44853d3917f59d58d65dc101a51ff42a7207464/README.md) |

## First local AS6 run

1. Record the installed Studio, AS Code, Runtime, builder and available CLI versions. Capture the selected mapp 6D, Motion and View package builds and compare their installed manifests. For a running Planar Motor Simulator **117.27.14**, B&R lists **mapp 6D 3.9** as the AS6 pairing. [B&R AS6 compatibility table](https://help.br-automation.com/#/en/6/motion/mapp_6d/allgemeines/_systemvoraussetzung.html)
2. Use a disposable AS6 project copy with explicit CPU and simulation configuration. If `as-cli` is available, inspect its installed command help, then compare `project status`, `config list` and `hardware list` with the saved files. Check whether opening the copy starts a daemon or changes any files. Use `BR.AS.Build.exe` directly if the CLI is unavailable. [B&R Denmark CLI reference](https://github.com/BRDK-Public/awesome-brdk/blob/main/copilot/skills/as-cli/SKILL.md)
3. Build for ARsim and retain the compiler log and RUC before starting the runtime. Use a short private output path for mapp View builds. Record the native build and runtime results even when the HMI or simulator cannot start. [B&R command-line RUC generation](https://help.br-automation.com/#/en/6/automationruntime/enhancedtransfer/handling/export_ruc/export_ruc_commandline.html)
4. Check the Planar Motor Simulator connection in the AR Logger. In the same runtime session, verify a named read-only PLC value and its PLC-hosted mapp View display. Then check the Assembly6D links to the assembly and Traffic Manager. A running simulator process, a successful build and an HTTP response each establish a different part of the test.

### Stage the RUC with PVI 6

Use `OfflineCommissioning` with the `ARSim` target and `Start=0` to create a runtime in a new offline directory. Save the following instruction as an ASCII `.pil` file, substituting the absolute package path and the new destination directory. Pass the instruction file and a log path to PVI 6 `PVITransfer.exe` using `-silent -<instruction-file> -<log-file>`. Verify the exit code, the success marker in the log and the staged `ar000loader.exe`. [B&R PVI 6 command example](https://community.br-automation.com/t/automation-studio-api/3777/9)

```text
OfflineCommissioning "C:\ArSimProbe\RUCPackage.zip", "ARSim", "DestinationDirectory='C:\ArSimProbe\runtime'", "Start=0"
```

On Automation Studio **6.9.0.172**, the bundled OPC UA sample selected Runtime 6.0.0 and initially returned error 9225. Selecting installed Runtime **6.3.0** in a disposable copy produced a RUC with zero build errors and six security findings for the sample. PVI **6.9.0.92** staged the runtime successfully with `OfflineCommissioning`. The AS4 `CreateARsimStructure` instruction returned an unknown-command error in PVI 6.9.

### Verify the runtime and motion log

After starting the compiled loopback ARsim instance, use PVI 6 to read its status, confirm the loaded modules, and export the motion logger. The example uses the observed ANSL port. Use the verified port for your fixture and replace the filenames with paths in the current run directory.

```text
Connection "/IF=TcpIp", "/IP=127.0.0.1 /PT=11169", "WT=6"
PLCStatus
ModuleList "C:\ArSimProbe\modules.txt"
Logger "Named", "$motion", ".csv", "C:\ArSimProbe\motion.csv"
```

On a headless AS6 probe, PVI confirmed that Runtime 6.3.0 loaded `McAcp6D` and `McAcp6DSys` and executed a cyclic task. The motion logger showed that assembly initialization stopped at the configured POWERLINK interface. For mapp 6D events, use the text from the installed package's `Texts/mapp6DMcAcp6D.tmx` for the captured EventID alongside the logger's Help field. Check for a connection event after assembly initialization and record the simulator connection independently of the PVI readback. [B&R Complete simulation](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/vollstandige_simulation.html)

### Verify complete ACOPOS 6D simulation

For the tested AS6 setup, build a saved configuration that includes a catalog-matched ACOPOS 6D controller on the X20 CPU's POWERLINK interface. Set the assembly's interface and node number to match. Build with `-simulation` and verify that the RUC identifies its target as `AR000` with runtime type `AR Simulation` before staging it. Select the intended OPC UA C/S package explicitly and include the matching `.uacfg` template in the CPU's Connectivity configuration. This selection matters when several versions are installed. [B&R adding the ACOPOS 6D controller](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/40_adding_acopos_6d_controller.html) · [B&R OPC UA configuration](https://help.br-automation.com/#/en/6/communication/opcua/configuration/configuration_as.html)

A loopback test with **Runtime 6.9.3**, **OPC UA C/S 6.8.0.31**, **mapp 6D 3.9.0.47**, and **Planar Motor Simulator 117.27.14** returned motion event **1081672481**, an established simulator TCP session, and `MC_BR_AsmReadInfo_Acp6D` outputs `Valid=TRUE` and `ErrorID=0`. Record those observations against the same RUC. [B&R Complete simulation](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/vollstandige_simulation.html) · [B&R compatibility table](https://help.br-automation.com/#/en/6/motion/mapp_6d/allgemeines/_systemvoraussetzung.html)

### Build the PLC-hosted heartbeat page

Start from a disposable copy of the proven ARsim project. Select `mappView Version="6.9.0"` with the existing Runtime 6.9.3 and OPC UA C/S 6.8.0 package selections. Configure mapp View for PLC deployment. Register the logical page, layout and content and the physical visualization, binding and server configuration through their respective package files. [B&R mapp View configuration](https://help.br-automation.com/#/en/6/visualization/mappview/guides/gettingstarted/mappviewconfig.html)

1. Map one task-local counter in `Connectivity/OpcUaCs/OpcUaCsMap.uad`. The AS6 sample uses a file-version 10 map with `Module`, `Task` and `Variable` elements. Register the user role in Access & Security and give it Browse and Read in `UaDvConfig.uadcfg`. Configure the selected OPC UA server connection and the intended identity. Error **5077** during map compilation means the compiler could not resolve a referenced role. Check the default view role definitions and the user role system together. [B&R OPC UA configuration](https://help.br-automation.com/#/en/6/communication/opcua/configuration/configuration_as.html) · [B&R mapp View roles and rights](https://help.br-automation.com/#/en/6/visualization/mappview/engineering/variablesanddata/opcua_variables/roleandrights.html)
2. Bind the numeric output one way from `::Pulse:Count`. The AS6 mapp View ARsim template uses the default namespace `http://br-automation.com/OpcUa/PLC/PV/`. Match the configured OPC UA endpoint to the server's port. Use unique loopback HTTP and OPC UA ports for the fixture and verify listener ownership before connecting.
3. Build the RUC with AS6, then stage with PVI 6. In one runtime session check PLC RUN and rising PVI reads first. Open the PLC-served HMI, confirm the displayed number advances, and repeat after leaving and reopening the page. Export the motion logger and check assembly information in the same run. Review the compile summary and browser observations alongside the RUC hash.

Before staging, inspect the RUC's `FilesToTransfer/Addons/IATR/` members. On Automation Studio 6.9.0.172, one X20 build using the command-line `-simulation` flag packaged the Windows `AR000` runtime and the controller's `libIATRRunner.so` together. The Windows ARsim mapp View addon uses `IATRRunner.dll`. PVI 6 accepted the mixed package and ARsim opened its ANSL and OPC UA listeners while the mapp View HTTP listener remained absent. Use the addon members alongside the RUC metadata when diagnosing this failure. [B&R command-line build](https://help.br-automation.com/#/en/6/programming/build_commandline.html)

Setting `<Parameter ID="Simulation" Value="1" />` on the CPU in the saved `Hardware.hw` and rebuilding with `-simulation` selected the Windows addon. The corrected package returned HTTP 200 from ARsim, and the `NumericOutput` advanced on the first page load and after reopening it. Direct OPC UA reads also advanced. The anonymous test session reported `UserAccessLevel=1` (CurrentRead), and the node reported `AccessLevel=3`. The motion logger recorded **1081672481** and the assembly readback returned `Valid=TRUE` and `ErrorID=0` during the same run.

### Add the Assembly6D and Traffic Manager display

Start with the proven loopback heartbeat project. Copy the matching mapp 6D widget library from its Object Catalog template into the logical mapp View Widgets package. Keep the widget assets matched to the installed mapp 6D version. Add an `Assembly6D` widget with `mpLink="mapp6D::<assembly>"`, `mpLinkTrafficManager="mapp6D::<manager>"`, and `showAdditionalTrafficManagerInfo="true"` to show the labels. The 3.9 widget schema requires a nested `<Properties><productLabel /></Properties>` element. An empty collection is valid when the page uses no product labels. [B&R widget library](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/widget_bibliothek_in_mapp_view_einfugen.html) · [B&R widget links](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/widget_verwenden_und_traffic_manager_verlinken.html)

1. Reference the assembly, typed object list, and mapping list from the Traffic Manager in the selected CPU's mapp 6D package. Keep each compiled module basename to at most ten characters. AS6 error **9306** identifies a longer name. Use IEC-safe names for stations and waypoints because Automation Studio generates IEC declarations from those names. A station called `EXIT` triggered error **1126** in `TrafficElements.var`.
2. Use a valid existing target path for the `6DData` file device and allow it in the mapp View Server file device whitelist. The expected browser requests are `/FileDevice:6DData/<assembly>.svg` and `/FileDevice:6DData/<manager>.svg`. Both originate from the loaded widget. [B&R layout display FAQ](https://help.br-automation.com/#/en/6/motion/mapp_6d/leitfaden/getting_started_mapp_6d/faq.html)
3. Read `MpTrafficMonitor.Active`, `Error`, `StatusID`, and the station and waypoint counts against the same running RUC. Verify that the browser shows the matching labels and directed mapping lines. Retain both served SVGs and the runtime receipt with the source and RUC hashes. This test uses passive status reads and static traffic geometry.

The 3.9 Traffic Manager SVG identifies a one-way route line with `g.link.shuttle-path-arrow[id="path_<source>_to_<destination>"]`. It associates label text with the station or waypoint by `component-id`. Check the full object identity and the displayed text separately. The fixture SVG rendered the object names as `Entr`, `Insp`, and `Exit` while retaining the full names in the associated IDs.

On AS6 **6.9.0.172** with Runtime **6.9.3**, mapp 6D **3.9.0.47**, and mapp View **6.9.0**, the browser showed both directed lines and all three object labels on the first load and after reopening. Both SVG requests returned HTTP 200. The same run reported an active Traffic Manager with status 0, two stations and one waypoint, and motion connection event **1081672481**. Cold starts varied across attempts. Verify that ARsim has completed startup and that the expected HTTP and OPC UA listeners are owned by the test instance before evaluating the page.

Use the native AS6 commands as a candidate backend for the standalone toolset. Confirm their diagnostics and retained artifacts on a known-good AS6 fixture before changing the current AS4 build or RUC paths. Keep the domain checks in the shared operation layer so the CLI and any future adapter can reuse them.
