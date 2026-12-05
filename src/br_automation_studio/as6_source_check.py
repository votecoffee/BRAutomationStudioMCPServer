"""Check verified AS6 mapp View regressions in a saved simulation configuration."""

from pathlib import Path
import re

from .file_device import DEVICE_NAME, read_saved_layout_device
from .hardware_timing import parameter_values, selected_cpu_module
from .inspection import inspect_saved
from .links import ASSEMBLY_WIDGET, XSI_TYPE, fields, unique_property
from .preflight import numeric_version
from .project import SavedFiles, children, package_files, tag

TRAFFIC_TYPES = {"trafficmanager", "trafficobjectlist", "trafficmappinglist"}
CONTENT_NS = "{http://www.br-automation.com/iat2015/contentDefinition/v2}"
PAPER_WIDGET = "widgets.brease.Paper"
DEVICE_PROPERTY = re.compile(r"FileDeviceName\[[1-9][0-9]*\]")


def package_version(report, name):
    versions = [package["version"] for package in report["technologyPackages"] if package["name"] == name]
    return numeric_version(versions[0]) if len(versions) == 1 else None


def check_hardware(source, report, checks, needs_layout):
    configuration, cpu = report["selectedConfiguration"], report["selectedCpu"]
    path = Path("Physical", configuration, "Hardware.hw")
    checks["hardware"] = path.as_posix()
    hardware, _ = source.xml(path, "Hardware")
    if hardware is None:
        return
    module = selected_cpu_module(hardware, cpu, report["cpu"].get("moduleId"))
    if module is None:
        source.issue("error", "as6_cpu_hardware_unverified", path,
                     f"Expected one hardware module matching the selected CPU {cpu!r} and its ModuleId.")
        return
    values = parameter_values(module, "Simulation")
    checks["simulationValues"] = values
    if values != ["1"]:
        source.issue("error", "as6_cpu_simulation_flag", path,
                     f"Save one Simulation parameter with value 1 on CPU {cpu!r}. Found {values!r}.")
    if needs_layout:
        device = read_saved_layout_device(source, configuration, cpu)
        checks["layoutDevice"] = device
        if device["state"] != "present":
            condition = device.get("reason", "The selected CPU has no 6DData file device.")
            source.issue("error", "as6_layout_device", path, condition)


def check_server(source, cpu_path, checks, needs_layout):
    paths = package_files(source, cpu_path, "Cpu", {"mappviewcfg"})
    if len(paths) != 1:
        source.issue("error", "as6_mappview_server_config", cpu_path,
                     f"Expected one registered mapp View server configuration. Found {len(paths)}.")
        return
    path, = paths
    checks["serverConfig"] = path.as_posix()
    config, _ = source.xml(path, "Configuration")
    if config is None:
        return
    elements = [node for node in children(config, "Element") if node.get("Type") == "MAPPVIEWCFG"]
    servers = [node for element in elements for node in children(element, "Group")
               if node.get("ID") == "Server"]
    if len(elements) != 1 or len(servers) != 1:
        source.issue("error", "as6_mappview_server_config", path,
                     "Expected one MAPPVIEWCFG element and one Server group.")
        return
    if needs_layout:
        allowlists = [node for node in children(servers[0], "Group") if node.get("ID") == "FileDeviceWhitelist"]
        matches = [prop for section in allowlists for prop in children(section, "Property")
                   if DEVICE_PROPERTY.fullmatch(prop.get("ID", "")) and prop.get("Value") == DEVICE_NAME]
        checks["layoutDeviceWhitelisted"] = len(allowlists) == len(matches) == 1
        if not checks["layoutDeviceWhitelisted"]:
            source.issue("error", "as6_layout_device_whitelist", path,
                         "Register 6DData once in the mapp View Server file-device whitelist.")


def check_traffic(source, modules):
    files = {Path(row["path"]): row["type"] for row in modules if row["type"] in TRAFFIC_TYPES}
    for path, kind in files.items():
        if len(path.stem) > 10:
            source.issue("error", "as6_traffic_module_name", path,
                         f"Traffic module basename {path.stem!r} exceeds ten characters (builder 9306).")
        if kind != "trafficobjectlist":
            continue
        config, _ = source.xml(path, "Configuration")
        for element in children(config, "Element"):
            if element.get("Type") != kind:
                continue
            for obj in fields(element, "TrafficObject", "Selector"):
                name = unique_property(obj, "Name")
                if name and name.strip().casefold() == "exit":
                    source.issue("error", "as6_traffic_reserved_name", path,
                                 f"Traffic object {name!r} uses the reserved IEC keyword EXIT (builder 1126).")


def check_widget_schema(source, paths, *, check_paper):
    for path in sorted(set(paths)):
        content, _ = source.xml(path, "Content")
        if content is None:
            continue
        for widget in content.iter():
            if tag(widget) != "Widget":
                continue
            widget_type = widget.get(XSI_TYPE)
            if widget_type == PAPER_WIDGET and check_paper:
                svg_content = widget.get("svgContent", "")
                if "\n" in svg_content or "\r" in svg_content:
                    source.issue("error", "as6_paper_inline_svg_line_break", path,
                                 f"Paper widget {widget.get('id')!r} has a line break in inline svgContent. "
                                 "mapp View 6.9.0 can write it into an invalid JavaScript string literal. "
                                 "Save the inline SVG on one line or use svgFilePath.")
            if widget_type != ASSEMBLY_WIDGET:
                continue
            properties = widget.findall(f"{CONTENT_NS}Properties")
            if (widget.tag != f"{CONTENT_NS}Widget" or len(properties) != 1
                    or len(properties[0].findall(f"{CONTENT_NS}productLabel")) != 1):
                source.issue("error", "as6_widget_product_label", path,
                             f"Assembly6D widget {widget.get('id')!r} needs one Properties/productLabel "
                             "collection for the 3.9 widget schema.")


def check_as6_mappview_source(path, configuration=None, cpu=None):
    path = Path(path)
    source = SavedFiles(path.parent)
    project = Path(path.name)
    report = inspect_saved(source, project, configuration, cpu)
    checks = {"applied": False}
    report["as6SourceCheck"] = checks
    if not report["selectedCpu"]:
        return report

    studio = report["automationStudio"]
    version = numeric_version(studio.get("WorkingVersion") or studio.get("Version"))
    motion = package_version(report, "mapp6D")
    view = package_version(report, "mappView")
    if not (version and version[0] == 6 and motion and motion[:2] == (3, 9) and view and view[0] == 6):
        source.issue("warning", "as6_source_version_scope", project,
                     "These source checks expect AS6, mapp 6D 3.9 and mapp View 6.")
        return report

    checks["applied"] = True
    opcua = package_version(report, "OpcUaCs")
    if opcua is None:
        source.issue("warning", "as6_opcua_package_unpinned", project,
                     "Select the OPC UA C/S package explicitly for the verified local OPC UA workflow.")
    elif report["cpu"].get("runtimeVersion") == "6.9.3" and opcua == (6, 0, 0, 0):
        source.issue("warning", "as6_opcua_provider_pair", project,
                     "OPC UA C/S 6.0.0 with Runtime 6.9.3 failed startup in the reference simulation. "
                     "Review the installed provider selection.")

    cpu_path = Path("Physical", report["selectedConfiguration"], report["selectedCpu"], "Cpu.pkg")
    needs_layout = any(widget["assembly"] for widget in report["widgets"])
    check_hardware(source, report, checks, needs_layout)
    check_server(source, cpu_path, checks, needs_layout)
    check_traffic(source, report["motionModules"])
    contents = package_files(source, Path("Logical/Package.pkg"), "Package", {"content"})
    check_widget_schema(source, contents, check_paper=view[:3] == (6, 9, 0))
    report["snapshot"] = source.snapshot()
    return report
