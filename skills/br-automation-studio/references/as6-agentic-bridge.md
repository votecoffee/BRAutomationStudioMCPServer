# Automation Studio 6.9 Agentic Bridge

B&R lists Automation Studio **6.9.0.172** and documents the B&R MCP integration in **AS Code 6.9**. Use the MCP server for B&R Help and examples. Run native engineering commands on the Windows workstation with the matching Automation Studio installation. [AS6 download](https://www.br-automation.com/en-gb/downloads/software/automation-studio/automation-studio-6/automation-studio-v6/) · [AS Code AI assistance](https://help.br-automation.com/#/en/6/ascode/introduction/ai_assistance/ai_assistance.html)

## Choose the interface for the job

| Interface | Use it for | Evidence to retain |
| --- | --- | --- |
| B&R MCP server in AS Code | Look up version requirements, IEC library declarations, mapp View configuration and vendor examples. AS Code configures access to a hosted endpoint. | Returned source links and the applicable Help or library version. [B&R setup](https://help.br-automation.com/#/en/6/ascode/introduction/ai_assistance/bnr_mcp_server.html) · [B&R endpoint announcement](https://community.br-automation.com/t/11705) |
| `BR.AS.Build.exe` | Compile an explicit saved AS6 configuration and optionally generate a RUC for offline review. | Exact Studio build, project/configuration/CPU, source snapshot, exit code, diagnostics and RUC hash. [B&R command-line build](https://help.br-automation.com/#/en/6/programming/build_commandline.html) |
| `as-cli`, when available | Inspect the native project model, list configurations, and evaluate structured diagnostics and simulation support. B&R Denmark's public skill describes a per-project daemon. Access to the linked executable and its presence in the 6.9 installer remain unverified here. | Installed CLI version, discovered help, selected project, JSON output, daemon identity and any files changed. [B&R Denmark AS CLI skill](https://github.com/BRDK-Public/awesome-brdk/blob/main/copilot/skills/as-cli/SKILL.md) |
| Local project and runtime probes | Review LaunchPad routes and widget bindings, then verify one ARsim run against the compiled artifact. Start from the existing AS4 inspection workflows and qualify the AS6 file formats and runtime behavior using a saved fixture. | Input hashes, native build receipt, ARsim and simulator observations, HMI results and direct readback. [Standalone toolset architecture](../../../docs/ARCHITECTURE.md) |

## Connect B&R Help to Codex

In AS Code 6.9, open the Command Palette, run **AS Code: Copy B&R MCP Server Config**, and choose **Generic JSON**. The generated configuration supplies the endpoint and bearer token. Use the URL supplied by the installed extension. B&R's June announcement uses the earlier command name **AS Code: Copy AI Companion MCP Config**. [AS Code Help](https://help.br-automation.com/#/en/6/ascode/introduction/ai_assistance/bnr_mcp_server.html) · [B&R announcement](https://community.br-automation.com/t/11705)

The example uses the published endpoint and an environment variable available to the Codex process. Keep the token in a local secret source. Use generic B&R questions with the hosted endpoint because the client sends tool arguments to that service. [B&R service data handling](https://community.br-automation.com/t/11705/17) · [Codex MCP configuration](https://developers.openai.com/codex/mcp)

```toml
[mcp_servers.bnr_as_code]
url = "https://app-prod-bnr-as-copilot-api.azurewebsites.net/mcp/"
bearer_token_env_var = "BNR_AS_CODE_MCP_TOKEN"
```

After connecting, inspect the actual tool names and input schemas. A first lookup can ask for the AS6 mapp 6D **3.9** compatibility table and the source link for complete simulation. Compare the answer with B&R Help. The documented endpoint returned HTTP 401 to an unauthenticated request on December 4, 2026. An authenticated tool listing and lookup remain to be verified.

## First local AS6 run

1. Record the installed Studio, AS Code, Runtime, builder and available CLI versions. Capture the selected mapp 6D, Motion and View package builds and compare their installed manifests. For a running Planar Motor Simulator **117.27.14**, B&R lists **mapp 6D 3.9** as the AS6 pairing. [B&R AS6 compatibility table](https://help.br-automation.com/#/en/6/motion/mapp_6d/allgemeines/_systemvoraussetzung.html)
2. Use a disposable AS6 project copy with explicit CPU and simulation configuration. If `as-cli` is available, inspect its installed command help, then compare `project status`, `config list` and `hardware list` with the saved files. Check whether opening the copy starts a daemon or changes any files. Use `BR.AS.Build.exe` directly if the CLI is unavailable. [B&R Denmark CLI reference](https://github.com/BRDK-Public/awesome-brdk/blob/main/copilot/skills/as-cli/SKILL.md)
3. Build for ARsim and retain the compiler log and RUC before starting the runtime. Use a short private output path for mapp View builds. Record the native build and runtime results even when the HMI or simulator cannot start. [B&R command-line RUC generation](https://help.br-automation.com/#/en/6/automationruntime/enhancedtransfer/handling/export_ruc/export_ruc_commandline.html)
4. Check the Planar Motor Simulator connection in the AR Logger. In the same runtime session, verify a named read-only PLC value and its PLC-hosted mapp View display. Then check the Assembly6D links to the assembly and Traffic Manager. A running simulator process, a successful build and an HTTP response each establish a different part of the test.

Use the native AS6 commands as a candidate backend for the standalone toolset. Confirm their diagnostics and retained artifacts on a known-good AS6 fixture before changing the current AS4 build or RUC paths. Keep the domain checks in the shared operation layer so the CLI and any future adapter can reuse them.
