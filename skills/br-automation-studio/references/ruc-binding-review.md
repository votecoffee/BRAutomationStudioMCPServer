# Review a compiled mapp View value binding

Use `ruc_binding_review` on a saved AS4 project and its [retained RUC build](native-build.md). The operation reads the files and archive offline. It verifies the intended PLC source, enabled OPC UA exposure, the selected visualization's active binding, and the rendered widget ID in the package.

## Select the binding

Use a one-way value binding from the default local B&R OPC UA connection to a widget in the selected visualization. The supported format uses the V1 URI `urn:B&R/pv/` and a scalar numeric or String `::Task:Variable` identifier. Select the visualization ID from the saved `.vis` and the content and widget IDs from the `.content`. Supply the expected PLC identifier from the design or review baseline. This lets the tool catch a saved and compiled pair that both use an unintended variable.

Use `br-studio operation-help ruc_binding_review` for the request schema.

```json
{
  "schemaVersion": 1,
  "workspace": "loopback-hmi",
  "operation": "ruc_binding_review",
  "arguments": {
    "project": "C:/Projects/Example/Example.apj",
    "jobDirectory": "C:/BuildJobs/example-arsim-001",
    "visualizationId": "CounterPanel",
    "contentId": "Overview",
    "widgetId": "CountValue",
    "stringIdentifier": "::Pulse:Count"
  }
}
```

Run `br-studio run --request <binding-request.json>`. Add `--format markdown` for the readable report.

## Check the saved binding before build

With br-studio 0.100.0 or later, run `saved_binding_review` against the saved AS4 project. Use the same four binding identifiers shown above and select the saved `configuration` and `cpu` when needed. This request uses the project files directly. Add `requireDefaultVisualization` to verify that the selected visualization is the saved mapp View default. [B&R OPC UA variable referencing](https://help.br-automation.com/#/en/4/visualization/mappview/engineering/cv_variables_data/cv_opcua_variables/cv_opcua_referencing.html)

Read `savedBindingReview.saved` for the visualization, active one-way binding, widget, enabled default-view task variable and its registered IEC declaration. The review also compares the explicit local `.uaserver` port with the CPU's saved `ActivateOpcUa` and `OpcUaPort` settings. A disabled server or conflicting saved port produces `saved_binding_endpoint_mismatch`. Omitted or ambiguous CPU endpoint settings leave a partial result and retain the saved binding evidence. [B&R OPC UA server configuration](https://help.br-automation.com/#/en/4/visualization/mappview/engineering/lv_organization/configurationview/cv_opcuaserver_config.html)

With br-studio 0.101.0 or later, set `requireStartPage` to `true` to check the default visualization and verify that the selected content is directly assigned to an area on its saved start page. Read `savedBindingReview.startPagePlacement` for the page, layout, area and paths. A binding can still have a valid PLC source when its content opens on a different page. An unresolved direct assignment produces `saved_binding_start_page_mismatch`. [B&R saved page XML](https://help.br-automation.com/#/en/4/visualization/mappview/engineering/lv_page/lv_page_xml.html)

After build, use `ruc_binding_review` to confirm the generated node's type and read access. The saved trace establishes the browser binding direction and source. Verify effective OPC UA access and changing values during the runtime check.

With br-studio 0.127.0 or later, supply the four binding identifiers in both build requests to pin the startup heartbeat. Planning requires the saved start page and a directly declared IEC integer. The build and general `ruc_review` check the compiled binding, type and access automatically. Use `ruc_binding_review` for additional status bindings in the same RUC. [Pin the startup heartbeat binding](native-build.md#pin-the-startup-heartbeat-binding)

## Verify the saved IEC type

With br-studio 0.47.0 or later, set `verifyIecType` to `true` in the request arguments. The check follows the task in the selected `Cpu.sw` through the registered Logical packages to its `IEC.prg` and local `.var` files. Read `bindingReview.saved.iecDeclaration` for the task class, program, IEC type, source line, file hash and expected OPC UA type. The saved declarations join the pinned source read set.

The review supports directly declared, built-in numeric scalars and `STRING`. A `DINT` declaration expects `i=6` (Int32), `UDINT` expects `i=7` (UInt32), and `STRING` or `STRING[n]` expects `i=12` (String). A missing or ambiguous declaration or a different compiled type fails this check. [PLCopen IEC to OPC UA type mapping](https://reference.opcfoundation.org/specs/OPC-30000/9.2)

The same argument works on `arsim_hmi_smoke` and `arsim_status_smoke`. The status workflow verifies the heartbeat and every configured status declaration before launching ARsim. The direct OPC UA checks then compare the observed runtime integer types with the compiled node map.

## Read the result

| Step | Required evidence |
| --- | --- |
| Build and source identity | The successful build joins to the saved source manifest and the RUC size, entry count and SHA-256. Each parsed saved file joins back to a pinned digest. |
| Saved binding | The CPU declares the selected visualization and its referenced binding set. The selected content and widget are declared, the active value binding has one source and one target, and the task scalar is enabled in the OPC UA `.uad`. |
| Compiled binding and widget | The packaged visualization points to its generated binding file. That file contains one active one-way binding from the expected OPC UA identifier to the selected widget's DOM ID. The generated HTML declares the corresponding widget type. |
| Connection and exposure | The packaged `Data0/OpcUaSrv.br` matches the saved default local connection and namespace. The generated `.uar.gz` corresponding to the saved map contains the task scalar with a supported numeric or String type and compiled `AccessLevel="0x01"`. |

A complete result includes `ruc_binding_readback` and `bindingReview.state` of `matched`. The result shows the source paths and RUC member names. Use the diagnostic path and the last checked phase to locate mismatches. The check covers one selected widget value in this AS4 layout. Aliased servers, array or structure members, unsupported node-map layouts and other binding modes require separate review.

Use [direct OPC UA readback](arsim-opcua-smoke.md) to observe runtime access for the anonymous session and [headless browser smoke](arsim-browser-smoke.md) to check rendering and updating values on the running HMI. The static report does not determine effective role access, whether the target is visible on the start page, or how the browser session behaves.
