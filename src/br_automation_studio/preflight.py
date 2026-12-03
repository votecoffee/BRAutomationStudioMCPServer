
"""Compare saved AS4 selections with explicitly selected installation catalogs."""

from collections import defaultdict
from pathlib import Path
import re

from .assembly_mode import review_physical_assembly
from .controller_io import review_controller_map
from .hardware_timing import review_powerlink
from .inspection import inspect_saved
from .motion_declarations import review_motion_declarations
from .project import SavedFiles, children, tag
from .windows_version import product_version

PACKAGE_ROOT = Path("AS/TechnologyPackages")
HARDWARE_ROOT = Path("AS/Hardware/Modules")
STUDIO_VERSION = re.compile(r"AS(4(?:\.\d+){2,3})", re.IGNORECASE)
CATALOG_VERSION = re.compile(r"(?:\d+(?:\.\d+){1,3}|n\.d)")
RUNTIME_VERSION = re.compile(r"([A-Z])(\d{1,2})\.(\d{2})", re.IGNORECASE)


def properties(node):
    return {item.get("ID"): item.get("Value") for item in children(node, "Property")}


def numeric_version(value):
    if not value or not re.fullmatch(r"\d{1,6}(?:\.\d{1,6}){0,3}", value):
        return None
    parts = tuple(map(int, value.split(".")))
    return parts + (0,) * (4 - len(parts))


def runtime_order(version):
    match = RUNTIME_VERSION.fullmatch(version or "")
    if match:
        grade, major, minor = match.groups()
        return int(major), int(minor), grade.upper()
    return None


def within(value, lower, upper, *, version_key=numeric_version):
    actual = version_key(value)
    floor = version_key(lower)
    ceiling = version_key(upper)
    if actual is None or (lower and floor is None) or (upper and ceiling is None):
        return None
    if floor is not None and ceiling is not None and floor > ceiling:
        return None
    return (floor is None or actual >= floor) and (ceiling is None or actual <= ceiling)


def check_range(source, path, name, value, lower, upper, *, lockout=False, version_key=numeric_version):
    valid = within(value, lower, upper, version_key=version_key)
    limits = f"{lower or 'any'} to {upper or 'any'}"
    if valid is None or (not lower and not upper):
        source.issue("warning", "unverified_version_range", path, f"Could not evaluate {name} {value!r} against {limits}")
        return "unverified"
    if valid == lockout:
        code = "package_lockout" if lockout else "version_out_of_range"
        message = f"{name} {value} matches lockout" if lockout else f"{name} {value} falls outside required range"
        source.issue("error", code, path, f"{message} {limits}")
        return "mismatched"
    return "matched"


def engine(source, saved_studio=None):
    candidates = [Path("bin/BR.AS.Build.exe")]
    candidates.extend(item.relative_to(source.root) / "BR.AS.Build.exe"
                      for item in sorted(source.root.glob("bin-*")) if item.is_dir())
    tools = []
    for path in candidates:
        if not (source.root / path).is_file():
            continue
        if source.digest(path) is None:
            continue
        marker = path.with_name("BR.AS.BuildBase.dll")
        version = None
        if (source.root / marker).is_file() and source.digest(marker) is not None:
            version = product_version(source.root / marker)
        match = STUDIO_VERSION.fullmatch(version or "")
        tools.append({"path": path.as_posix(), "versionEvidence": marker.as_posix() if version else None,
                      "productVersion": version, "studioVersion": match[1] if match else None})

    if not tools:
        source.issue("error", "builder_not_found", Path("."), "BR.AS.Build.exe was not found in the selected installation")
        return tools, None

    versions = {tool["studioVersion"] for tool in tools}
    if len(versions) != 1 or None in versions:
        source.issue("warning", "unverified_studio_version", Path("."), "AS4 build base version is unknown or inconsistent across binaries")
        return tools, None

    installed, = versions
    if saved_studio is not None:
        working = numeric_version(saved_studio.get("WorkingVersion") or saved_studio.get("FileVersion")
                                  or saved_studio.get("Version"))
        if working is None or working[:2] != numeric_version(installed)[:2]:
            source.issue("warning", "studio_working_version", Path("."), f"Project working version differs from installed AS {installed} or is absent")
    return tools, installed


def runtime_catalog_manifest(version):
    key = runtime_order(version)
    if key is None:
        return None
    major, minor, grade = key
    return Path(f"{grade}{major:02}{minor:02}/SG4/Config.xml")


def runtime(source, version, selected_cpu):
    result = {"version": version, "manifest": None}
    if not selected_cpu:
        return result
    path = runtime_catalog_manifest(version)
    if path is None:
        source.issue("warning", "unverified_runtime", Path("."), f"Runtime {version!r} has no supported AS4 catalog key")
        return result
    node, _ = source.xml(path, "Configuration")
    if node is not None:
        result["manifest"] = path.as_posix()
    return result


def cpu_catalog(source, module_id, selected_cpu):
    if not selected_cpu:
        return []
    directory = source.member(HARDWARE_ROOT / "_", module_id)
    if directory is None:
        return []
    configs = sorted(path / f"{module_id}.hwx" for path in (source.root / directory).glob("*")
                     if (path / f"{module_id}.hwx").is_file())
    entries = []
    for path in configs:
        relative = path.relative_to(source.root)
        node, _ = source.xml(relative, "Module")
        if node is not None:
            entries.append({"path": relative.as_posix(), "version": node.get("Version")})
    if not configs:
        source.issue("error", "cpu_catalog_missing", directory, f"No hardware catalog entries for {module_id!r}")
    return entries


def controller_hardware(saved, studio, configuration, module_type):
    result = {"state": "unverified", "expectedType": module_type, "hardware": None, "modules": []}
    if configuration is None:
        return result

    hardware_path = Path("Physical", configuration, "Hardware.hw")
    result["hardware"] = hardware_path.as_posix()
    hardware, _ = saved.xml(hardware_path, "Hardware")
    if hardware is None:
        return result

    modules = [node for node in hardware.iter() if tag(node) == "Module" and node.get("Type") == module_type]
    if not modules:
        saved.issue("error", "controller_type_missing", hardware_path,
                    f"The saved configuration has no hardware module of type {module_type!r}")
        return result

    catalog = studio.member(HARDWARE_ROOT / "_", module_type)
    if catalog is None:
        return result

    for module in modules:
        name, version = module.get("Name"), module.get("Version")
        entry = {"name": name, "type": module_type, "savedVersion": version, "catalog": None,
                 "catalogVersion": None, "state": "unverified"}
        result["modules"].append(entry)
        if not name or numeric_version(version) is None:
            saved.issue("error", "controller_hardware_unverified", hardware_path,
                        f"Controller {name!r} needs a saved name and numeric hardware revision")
            continue

        path = catalog / version / f"{module_type}.hwx"
        entry["catalog"] = path.as_posix()
        before = len(studio.diagnostics)
        definition, _ = studio.xml(path, "Module", optional=True)
        if definition is None:
            if len(studio.diagnostics) == before:
                studio.issue("error", "controller_catalog_missing", path,
                             f"Install the catalog definition for {module_type} revision {version}")
            continue
        entry["catalogVersion"] = definition.get("Version")
        if entry["catalogVersion"] != version:
            entry["state"] = "mismatched"
            studio.issue("error", "controller_catalog_revision_mismatch", path,
                         f"Catalog revision {entry['catalogVersion']!r} differs from the saved revision {version}")
        else:
            entry["state"] = "matched"
    if all(entry["state"] == "matched" for entry in result["modules"]):
        result["state"] = "matched"
    elif any(entry["state"] == "mismatched" for entry in result["modules"]):
        result["state"] = "mismatched"
    return result


def selected_package(source, selection):
    name, version = selection["name"], selection["version"]
    directory = source.member(PACKAGE_ROOT / "_", name)
    if directory is None:
        return None
    if not isinstance(version, str) or CATALOG_VERSION.fullmatch(version) is None:
        source.issue("warning", "unverified_package_selection", directory, f"Unsupported selector for {name}: {version!r}")
        return None

    candidates = sorted(item.name for item in (source.root / directory).glob("*") if item.is_dir())
    manifest = directory / version / "ApplicationSettings/TP.cfg"
    entry = {"name": name, "version": version, "internalVersion": None, "catalogDirectories": candidates,
             "manifest": manifest.as_posix(), "components": [], "constraints": []}
    if version not in candidates:
        source.issue("error", "package_version_missing", manifest,
                     f"{name} {version} is absent from the selected catalog. Catalog directories: {', '.join(candidates) or 'none'}")
        return entry, None, manifest
    package = technology_package_element(source, manifest)
    if package is None:
        return entry, None, manifest
    header = properties(package)
    if header.get("InternalName") != name or header.get("Version") != version:
        source.issue("error", "package_identity_mismatch", manifest, f"Manifest does not identify {name} {version}")
        return entry, None, manifest
    entry["internalVersion"] = header.get("InternalVersion")
    entry["constraints"] = package_constraints(package)
    return entry, package, manifest


def technology_package_element(source, manifest):
    node, _ = source.xml(manifest, "Configuration")
    if node is None:
        return None
    elements = [item for item in children(node, "Element") if item.get("Type") == "TechnologyPackage"]
    if len(elements) != 1:
        source.issue("error", "invalid_package_manifest", manifest, "Expected one TechnologyPackage element")
        return None
    return elements[0]


def package_constraints(package):
    return [{**properties(group), "id": group.get("ID")} for group in children(package, "Group")
            if (group.get("ID") or "").startswith(("Dependency", "Lockout"))]


def module_payloads(source, directory, name):
    candidates = sorted(folder / f"{name}.br" for folder in (source.root / directory).glob("*/*")
                        if (folder / f"{name}.br").is_file())
    paths = [item.relative_to(source.root) for item in candidates]
    return [item.as_posix() for item in paths if source.resolve(item) is not None]


def package_components(source, directory, manifest, selection, package, providers):
    components = []
    ranges = {}
    transfer = {}
    for group in children(package, "Group"):
        if group.get("ID") == "SubVersions":
            ranges.update((item.get("ID"), properties(item)) for item in children(group, "Group"))
        elif group.get("ID") == "Transfer":
            transfer.update(properties(group))

    for name, info in ranges.items():
        if info.get("IsMandatory") == "true" and name not in selection:
            source.issue("warning", "implicit_component_version", manifest, f"No explicit version selected for mandatory {name}")
    for name, version in selection.items():
        entry = {"name": name, "version": version, "source": None}
        components.append(entry)
        info = ranges.get(name, {})
        subtype = info.get("Type")
        if subtype in {"Library", "Module"} and CATALOG_VERSION.fullmatch(version or ""):
            member = source.member(manifest, name)
            if member is None:
                continue
            check_range(source, manifest, name, version, info.get("FromVersion"), info.get("ToVersion"))
            if subtype == "Library":
                descriptor = directory / "Library" / member.name / f"V{version}" / "binary.lby"
                if add_library(source, descriptor, name, providers, version):
                    entry["source"] = descriptor.as_posix()
            else:
                payload = directory / "Modules" / member.name / f"V{version}"
                binaries = module_payloads(source, payload, member.name)
                if binaries:
                    entry["source"] = payload.as_posix()
                    entry["payloadCandidates"] = binaries
                else:
                    source.issue("error", "component_payload_missing", payload, f"No module payload for {name} {version}")
        else:
            # Transfer components such as mvLoader can be listed without a selectable
            # version in TP.cfg. The directory alone cannot verify the saved version.
            if transfer.get(f"Module_{name}") == name and source.member(manifest, name) is not None:
                entry["payloadCandidates"] = module_payloads(source, directory / "Transfer/Modules", name)
            source.issue("warning", "unverified_component", manifest, f"No supported versioned manifest entry for {name} {version}")
    return components


def add_library(source, path, name, providers, expected=None):
    node, _ = source.xml(path, "Library")
    if node is None:
        return False
    version = node.get("Version")
    if not version or (expected and version != expected):
        source.issue("error", "library_version_mismatch", path,
                     f"{name} descriptor version {version!r} does not match the selection {expected!r}")
        return False
    providers[name].append((source, path, version, node))
    return True


def configured_libraries(source, report, providers):
    configuration = report["selectedConfiguration"]
    cpu = report["selectedCpu"]
    if not configuration or not cpu:
        return
    path = Path("Physical", configuration, cpu, "Cpu.sw")
    node, _ = source.xml(path, "SwConfiguration", optional=True)
    if node is None:
        return
    for group in children(node, "Libraries"):
        for entry in children(group, "LibraryObject"):
            name = entry.get("Name")
            reference = (entry.get("Source") or "").split(".")
            if len(reference) < 2 or reference[-1] != "lby" or reference[-2] != name:
                source.issue("warning", "unverified_cpu_library", path, f"Unsupported saved library source for {name!r}")
                continue
            folder = Path("Logical")
            for part in reference[:-1]:
                folder = source.member(folder / "_", part)
                if folder is None:
                    break
            if folder is not None:
                add_library(source, folder / "binary.lby", name, providers)


def check_library_dependencies(providers):
    results = []
    for name, entries in providers.items():
        for source, path, version, node in entries:
            for group in children(node, "Dependencies"):
                for dependency in children(group, "Dependency"):
                    target = dependency.get("ObjectName")
                    lower = dependency.get("FromVersion")
                    upper = dependency.get("ToVersion")
                    candidates = providers.get(target, [])
                    versions = sorted({entry[2] for entry in candidates})
                    results.append({"library": name, "libraryVersion": version, "requires": target,
                                    "fromVersion": lower, "toVersion": upper, "selectedVersions": versions})
                    if not versions:
                        source.issue("error", "dependency_not_selected", path,
                                     f"{name} requires {target}, with no provider in the saved selections checked")
                    elif len(versions) != 1:
                        source.issue("warning", "ambiguous_dependency", path, f"{target} has several selected versions: {', '.join(versions)}")
                    elif lower or upper:
                        check_range(source, path, target, versions[0], lower, upper)
    return results


def build_preflight(path, studio_root, runtime_root=None, configuration=None, cpu=None, *,
                    verify_motion_declarations=False, include_layout=False, geometry_manager=None, recovery_managers=(),
                    include_motion=False, include_io=False, expected_controller_type=None, controller_io_assembly=None,
                    controller_io_task_class=None, controller_powerlink_connector=None,
                    controller_powerlink_assembly=None, physical_assembly=None, mapp_view_ethernet_connector=None,
                    include_layout_device=False):
    if controller_io_assembly is not None and expected_controller_type is None:
        raise ValueError("The controller I/O review needs an expected controller type")
    if controller_io_task_class is not None and controller_io_assembly is None:
        raise ValueError("The controller I/O task class check needs an assembly")
    if controller_powerlink_connector is not None and expected_controller_type is None:
        raise ValueError("The controller POWERLINK review needs an expected controller type")
    if controller_powerlink_assembly is not None and controller_powerlink_connector is None:
        raise ValueError("The assembly address review needs a POWERLINK connector")
    saved = SavedFiles(path.parent)
    report = inspect_saved(saved, Path(path.name), configuration, cpu,
                           include_layout=include_layout, geometry_manager=geometry_manager,
                           recovery_managers=recovery_managers, include_motion=include_motion,
                           include_io=include_io or controller_io_assembly is not None,
                           include_layout_device=include_layout_device)
    studio = SavedFiles(studio_root)
    runtimes = SavedFiles(runtime_root if runtime_root is not None else studio.root.parent / "AS/System")

    builders, studio_version = engine(studio, report["automationStudio"])
    runtime_check = runtime(runtimes, report["cpu"].get("runtimeVersion"), report["selectedCpu"])
    hardware = cpu_catalog(studio, report["cpu"].get("moduleId"), report["selectedCpu"])
    selections = {row["name"]: row["version"] for row in report["technologyPackages"]}
    providers = defaultdict(list)
    packages = []
    for row in report["technologyPackages"]:
        inspected = selected_package(studio, row)
        if inspected is None:
            continue
        entry, package, manifest = inspected
        packages.append(entry)
        if package is None:
            continue
        directory = manifest.parent.parent
        entry["components"] = package_components(studio, directory, manifest, row["subversions"], package, providers)
        for constraint in entry["constraints"]:
            target = constraint.get("VersionType")
            lower, upper = constraint.get("FromVersion"), constraint.get("ToVersion")
            lockout = constraint["id"].startswith("Lockout")
            if target == "AutomationRuntime":
                selected_version = runtime_check["version"]
                constraint["selectedVersion"] = selected_version
                constraint["state"] = (
                    check_range(studio, manifest, target, selected_version, lower, upper,
                                lockout=lockout, version_key=runtime_order)
                    if report["selectedCpu"] else "unverified"
                )
            else:
                selected_version = studio_version if target == "AutomationStudio" else selections.get(target)
                if selected_version:
                    check_range(studio, manifest, target, selected_version, lower, upper, lockout=lockout)
    configured_libraries(saved, report, providers)
    dependencies = check_library_dependencies(providers)
    if verify_motion_declarations:
        report["motionDeclarations"] = review_motion_declarations(saved, studio, report, packages)
    controller = (controller_hardware(saved, studio, report["selectedConfiguration"], expected_controller_type)
                  if expected_controller_type is not None else None)
    if controller_io_assembly is not None:
        report["controllerIoReview"] = review_controller_map(saved, studio, report, controller, controller_io_assembly,
                                                             controller_io_task_class)
    if controller_powerlink_connector is not None:
        report["controllerPowerlinkReview"] = review_powerlink(saved, studio, report, controller, hardware,
                                                               controller_powerlink_connector,
                                                               controller_powerlink_assembly)
    if physical_assembly is not None:
        def runtime_supports(lower, upper):
            return within(runtime_check["version"], lower, upper, version_key=runtime_order) is True

        report["physicalAssemblyReview"] = review_physical_assembly(saved, studio, report, hardware,
                                                                   physical_assembly, runtime_supports)
    if mapp_view_ethernet_connector is not None:
        from .mapp_view_endpoint import review_mapp_view_endpoint

        report["mappViewEndpointReview"] = review_mapp_view_endpoint(saved, studio, report, hardware,
                                                                   mapp_view_ethernet_connector)
    report["snapshot"] = saved.snapshot()
    report["evidence"] = "saved_files_and_installation_metadata"
    report["preflight"] = {
        "buildTools": builders, "studioRoot": str(studio.root), "studioSnapshot": studio.snapshot(),
        "runtimeRoot": str(runtimes.root), "runtimeSnapshot": runtimes.snapshot(), "runtime": runtime_check,
        "cpuCatalog": hardware, "technologyPackages": packages, "libraryDependencies": dependencies,
        **({"controllerHardware": controller} if controller is not None else {}),
    }
    for scope, reader in (("project", saved), ("studio", studio), ("runtime", runtimes)):
        for issue in reader.diagnostics:
            issue["scope"] = scope
    report["diagnostics"] = saved.diagnostics + studio.diagnostics + runtimes.diagnostics
    return report
