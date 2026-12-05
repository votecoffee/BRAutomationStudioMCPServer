"""Check the AS6 ARsim metadata and mapp View payload before offline staging."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from br_automation_studio.project import ProjectXml, SavedFiles
from br_automation_studio.ruc_review import Archive, VIEW

METADATA = "ProjectInformation.xml"
IATR = "FilesToTransfer/Addons/IATR"
WINDOWS_ADDON = f"{IATR}/IATRRunner.dll"
CONTROLLER_ADDON = f"{IATR}/libIATRRunner.so"
WEB_ENTRY = f"{VIEW}/index.html"


def inspect_package(package, expected_runtime, report):
    source = SavedFiles(package.parent)
    report["diagnostics"] = source.diagnostics
    with package.open("rb") as stream:
        report["sha256"] = file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with ZipFile(stream) as bundle:
            archive = Archive(bundle, source)
            if metadata := archive.member(METADATA):
                xml = ET.fromstring(archive.read(metadata), parser=ET.XMLParser(target=ProjectXml()))
                report.update(
                    cpuType=xml.findtext("CPUType"),
                    runtimeType=xml.findtext("RuntimeType"),
                    runtimeVersion=xml.findtext("ARVersion"),
                    orderNumber=xml.findtext("OrderNumber"),
                )
                if (report["cpuType"], report["runtimeType"]) != ("AR000", "AR Simulation"):
                    source.issue("error", "not_arsim",
                                 Path(METADATA), "Expected CPUType AR000 and RuntimeType AR Simulation.")
                version = report["runtimeVersion"] or ""
                if not version.startswith("6.") or (expected_runtime and version != expected_runtime):
                    expected = expected_runtime or "6.x"
                    source.issue("error", "runtime_version_mismatch", Path(METADATA),
                                 f"Expected Automation Runtime {expected}. Found {version or 'no version'}.")
            if archive.members.get(CONTROLLER_ADDON.casefold()):
                source.issue("error", "controller_iatr_payload", Path(CONTROLLER_ADDON),
                             "Controller addon packaged for ARsim. Set the saved CPU Simulation parameter "
                             "to 1 in Hardware.hw and rebuild the simulation RUC.")
            if addon := archive.member(WINDOWS_ADDON):
                with bundle.open(addon) as binary:
                    if binary.read(2) != b"MZ":
                        source.issue("error", "invalid_windows_iatr_payload", Path(WINDOWS_ADDON),
                                     "The addon lacks a Windows executable header.")
                report["mappViewAddon"] = addon.filename
            if entry := archive.member(WEB_ENTRY):
                if not entry.file_size:
                    source.issue("error", "empty_mappview_entry", Path(WEB_ENTRY),
                                 "The packaged mapp View entry file is empty.")
                report["mappViewEntry"] = entry.filename


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="Path to a completed AS6 RUCPackage.zip")
    parser.add_argument("--runtime", help="Expected Automation Runtime version, for example 6.9.3")
    args = parser.parse_args()
    report = {"package": str(args.package), "evidence": "as6_ruc_archive", "diagnostics": []}
    try:
        inspect_package(args.package, args.runtime, report)
    except (ET.ParseError, BadZipFile, OSError, RuntimeError, ValueError) as error:
        report["diagnostics"].append({"severity": "error", "code": "unreadable_ruc", "message": str(error)})
    report["status"] = "failed" if report["diagnostics"] else "passed"
    print(json.dumps(report, indent=2))
    return int(report["status"] == "failed")


if __name__ == "__main__":
    sys.exit(main())
