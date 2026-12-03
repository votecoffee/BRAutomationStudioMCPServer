
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import os
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

from br_automation_studio.cli import markdown
from br_automation_studio.native_build import execute_build, stage_inputs
from br_automation_studio.operations import InvalidRequest, execute
from br_automation_studio.project import SavedFiles
from br_automation_studio.ruc_review import bound_receipts

FIXTURE = Path(__file__).resolve().parent / "fixtures/Loop"
PACKAGES = Path("AS/TechnologyPackages")
SIX_D_MANIFEST = PACKAGES / "mapp6D/2.2.0/ApplicationSettings/TP.cfg"


def prop(name, value):
    return f'<Property ID="{name}" Value="{value}" />'


def group(name, **values):
    return f'<Group ID="{name}">' + "".join(prop(key, value) for key, value in values.items()) + "</Group>"


class BuildPreflightTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=os.environ.get("BR_STUDIO_TEST_SCRATCH"))
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "Loop"
        shutil.copytree(FIXTURE, self.project)
        self.studio = self.root / "Install/AS412"
        self.runtime = self.studio.parent / "AS/System"
        self.put(self.studio / "bin-en/BR.AS.Build.exe", "synthetic builder marker")
        self.put(self.studio / "bin-en/BR.AS.BuildBase.dll", "synthetic version resource marker")
        self.put(self.studio / "AS/Hardware/Modules/PC_any/1.1.1.0/PC_any.hwx", '<Module Version="1.1.1.0" />')
        self.put(self.runtime / "J0493/SG4/Config.xml", "<Configuration />")
        self.manifest("mapp6D", "2.2.0", "2.2.0.9", self.six_d_components(), "4.12")
        self.manifest("mappView", "5.24.5", "5.24.5.104",
                      '<Group ID="SubVersions">' + group("mvLoader", Type="Module", FromVersion="1.0.0") + "</Group>", "4.9")
        for package, component, version in (("mapp6D/2.2.0", "McAcp6DSys", "2.02.0"),
                                             ("mappView/5.24.5", "mvLoader", "1.0.0")):
            self.put(self.studio / PACKAGES / package / f"Modules/{component}/V{version}/SG4/IA32/{component}.br", "marker")
        for lib in ("McAcp6D", "MpTraffic"):
            descriptor = PACKAGES / f"mapp6D/2.2.0/Library/{lib}/V2.02.0/binary.lby"
            self.put(self.studio / descriptor, self.library("2.02.0", "McBase"))
        patch_version = patch("br_automation_studio.preflight.product_version", return_value="AS4.12.10.39")
        patch_version.start()
        self.addCleanup(patch_version.stop)

    @staticmethod
    def six_d_components():
        return '<Group ID="SubVersions">' + "".join(
            group(name, Type=kind, FromVersion="2.02.0", ToVersion="2.02.9", IsMandatory="true")
            for name, kind in (("McAcp6D", "Library"), ("MpTraffic", "Library"), ("McAcp6DSys", "Module"))
        ) + "</Group>"

    @staticmethod
    def put(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    @staticmethod
    def library(version, dependency=None):
        child = (f'<Dependencies><Dependency ObjectName="{dependency}" FromVersion="5.26.0" /></Dependencies>'
                 if dependency else "")
        return ('<?xml version="1.0" encoding="utf-8"?>\n<?AutomationStudio Version=3.0.0.0?>\n'
                f'<Library Version="{version}">{child}</Library>')

    def manifest(self, name, version, internal, extra, minimum):
        dependency = group("Dependency1", VersionType="AutomationStudio", FromVersion=minimum)
        content = ('<Configuration><Element Type="TechnologyPackage">'
                   + prop("InternalName", name) + prop("Version", version) + prop("InternalVersion", internal)
                   + dependency + extra + "</Element></Configuration>")
        self.put(self.studio / PACKAGES / name / version / "ApplicationSettings/TP.cfg", content)

    def local_core(self, version, register=True):
        self.put(self.project / "Logical/Libraries/McBase/binary.lby", self.library(version))
        if register:
            self.put(self.project / "Physical/ARsim/PC/Cpu.sw",
                     '<SwConfiguration><Libraries><LibraryObject Name="McBase" '
                     'Source="Libraries.McBase.lby" /></Libraries></SwConfiguration>')

    def inspect(self, **overrides):
        arguments = {"project": "Loop/Loop.apj", "studioRoot": "Install/AS412", **overrides}
        return execute({"schemaVersion": 1, "workspace": "preflight",
                        "operation": "build_preflight", "arguments": arguments}, self.root)

    def test_staged_manifest_review_checks_proposed_runtime_and_exports_library_bounds(self):
        traffic = group("MpTraffic", Type="Library", FromVersion="2.07.0", ToVersion="2.07.9")
        motion = group("DependencyMotion", VersionType="mappMotion", FromVersion="5.29.1")
        runtime = group("DependencyRuntime", VersionType="AutomationRuntime", FromVersion="J4.93")
        deferred = group("LockoutSafety", VersionType="mappSafety", ToVersion="5.00.0")
        self.manifest("mapp6D", "2.7.0", "2.7.0.1",
                      motion + runtime + deferred + '<Group ID="SubVersions">' + traffic + '</Group>', "4.12")
        self.manifest("mappMotion", "5.29.1", "5.29.1.2", "", "4.12")
        paths = {name: self.studio / PACKAGES / name / version / "ApplicationSettings/TP.cfg"
                 for name, version in (("mapp6D", "2.7.0"), ("mappMotion", "5.29.1"), ("mappView", "5.24.5"))}
        request = {"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_manifest_review",
                   "arguments": {"targetMapp6D": "2.7", "studioVersion": "4.12.10.39", "runtimeVersion": "J4.93",
                                 **{f"{key}Manifest": str(path) for key, path in paths.items()}}}

        response = execute(request, self.root)
        self.assertEqual(response["status"], "complete", response["result"]["diagnostics"])
        review = response["result"]["simulationManifestReview"]
        target = review["packages"]["mapp6D"]
        self.assertEqual(target["manifestSha256"], sha256(paths["mapp6D"].read_bytes()).hexdigest())
        self.assertEqual(target["libraryRanges"]["MpTraffic"]["ToVersion"], "2.07.9")
        rules = {row["id"]: row for row in review["constraints"]}
        self.assertEqual(rules["DependencyRuntime"]["selectedVersion"], "J4.93")
        self.assertEqual(rules["DependencyRuntime"]["state"], "matched")
        self.assertEqual(rules["LockoutSafety"]["state"], "deferred")
        self.assertIn("DependencyRuntime", markdown(response))

        request["arguments"]["runtimeVersion"] = "J4.92"
        response = execute(request, self.root)
        self.assertEqual(response["status"], "issues")
        self.assertEqual(response["result"]["diagnostics"][0]["code"], "version_out_of_range")

        request["arguments"].update(runtimeVersion="J4.93", targetMapp6D="2.4")
        response = execute(request, self.root)
        self.assertEqual(response["status"], "issues")
        self.assertEqual(response["result"]["diagnostics"][0]["code"], "simulation_manifest_version_mismatch")

    def test_matches_exact_installed_selection_and_registered_core_library(self):
        self.local_core("5.29.1")
        original = (self.project / "Loop.apj").read_bytes()
        response = self.inspect()
        result = response["result"]
        evidence = result["preflight"]
        self.assertEqual(response["status"], "complete", result["diagnostics"])
        self.assertEqual(evidence["buildTools"][0]["studioVersion"], "4.12.10.39")
        self.assertEqual(evidence["runtime"]["manifest"], "J0493/SG4/Config.xml")
        self.assertEqual(evidence["cpuCatalog"][0]["version"], "1.1.1.0")
        self.assertEqual(evidence["technologyPackages"][0]["internalVersion"], "2.2.0.9")
        self.assertEqual(len(evidence["libraryDependencies"]), 2)
        self.assertIn("Logical/Libraries/McBase/binary.lby", {row["path"] for row in result["snapshot"]["files"]})
        self.assertEqual((self.project / "Loop.apj").read_bytes(), original)

    def test_saved_runtime_is_checked_against_package_dependencies_and_lockouts(self):
        self.prepare_simulation()
        for name, lower, upper, state, code in (
            ("DependencyRuntime", "C4.90", "J4.93", "matched", None),
            ("DependencyRuntime", "K4.93", None, "mismatched", "version_out_of_range"),
            ("LockoutRuntime", None, "J4.93", "mismatched", "package_lockout"),
            ("LockoutRuntime", None, "I4.93", "matched", None),
            ("DependencyRuntime", "4.93", None, "unverified", "unverified_version_range"),
            ("DependencyRuntime", "K4.93", "I4.93", "unverified", "unverified_version_range"),
        ):
            with self.subTest(name=name, lower=lower, upper=upper):
                limits = {"VersionType": "AutomationRuntime"}
                if lower is not None:
                    limits["FromVersion"] = lower
                if upper is not None:
                    limits["ToVersion"] = upper
                self.manifest("mapp6D", "2.7.0", "2.7.0.10",
                              self.six_d_components().replace("2.02", "2.07") + group(name, **limits), "4.9")

                response = self.inspect()
                result = response["result"]
                self.assertEqual(result["preflight"]["runtime"]["manifest"], "J0493/SG4/Config.xml")
                package = result["preflight"]["technologyPackages"][0]
                self.assertEqual(package["constraints"][-1],
                                 {"id": name, **limits, "selectedVersion": "J4.93", "state": state})
                issues = result["diagnostics"]
                if code is None:
                    self.assertEqual(issues, [])
                else:
                    issue, = issues
                    self.assertEqual(issue["code"], code)
                    self.assertEqual(issue["path"], package["manifest"])
                self.assertIn(f"selected J4.93 · {state}", markdown(response))

                if state == "mismatched":
                    with patch("br_automation_studio.simulation_preflight.installed_product",
                               return_value={"stateCode": 5, "version": "1.25.53"}):
                        simulated = self.simulation()["result"]
                    self.assertEqual(simulated["simulationPreflight"]["state"], "blocked")
                    self.assertEqual(simulated["diagnostics"][0]["code"], code)
                    plan = self.native_request("build_plan")["result"]
                    self.assertIsNone(plan["buildPlan"])
                    self.assertEqual(plan["diagnostics"][0]["code"], code)

    def test_expected_controller_uses_the_saved_type_and_exact_catalog_revision(self):
        self.local_core("5.29.1")
        hardware = Path("Physical/ARsim/Hardware.hw")
        module_type = "8FLM11.0000.00I-2"
        folder = Path("AS/Hardware/Modules") / module_type
        exact = folder / "1.0.0.1" / f"{module_type}.hwx"
        other = folder / "1.0.0.2" / f"{module_type}.hwx"
        self.put(self.studio / other, '<Module Version="1.0.0.2" />')
        saved = ('<Hardware xmlns="http://br-automation.co.at/AS/Hardware">'
                 '<Module Name="PC" Type="PC_any" Version="1.1.1.0"><Connector Name="IF3">'
                 '<Module Name="PlanarController" Type="8FLM01.0000.00I-1" Version="1.0.0.1" />'
                 '</Connector></Module></Hardware>')
        self.put(self.project / hardware, saved)
        args = {"expectedControllerType": module_type}
        ordinary = self.inspect()["result"]
        self.assertNotIn("controllerHardware", ordinary["preflight"])
        self.assertNotIn(hardware.as_posix(), {row["path"] for row in ordinary["snapshot"]["files"]})

        wrong = self.inspect(**args)["result"]
        self.assertEqual(wrong["diagnostics"][0]["code"], "controller_type_missing")
        self.put(self.project / hardware, saved.replace("8FLM01.0000.00I-1", module_type))
        absent = self.inspect(**args)["result"]
        self.assertEqual(absent["diagnostics"][0]["code"], "controller_catalog_missing")
        self.assertEqual(absent["diagnostics"][0]["path"], exact.as_posix())

        self.put(self.studio / exact, '<Module Version="1.0.0.2" />')
        mismatch = self.inspect(**args)["result"]
        self.assertEqual(mismatch["preflight"]["controllerHardware"]["state"], "mismatched")
        self.assertEqual(mismatch["diagnostics"][0]["code"], "controller_catalog_revision_mismatch")

        self.put(self.studio / exact, '<Module xmlns="http://br-automation.co.at/AS/HardwareModule" Version="1.0.0.1" />')
        matched = self.inspect(**args)
        self.assertEqual(matched["status"], "complete", matched["result"]["diagnostics"])
        result = matched["result"]
        controller = result["preflight"]["controllerHardware"]
        self.assertEqual(controller["state"], "matched")
        self.assertEqual(controller["modules"], [
            {"name": "PlanarController", "type": module_type, "savedVersion": "1.0.0.1",
             "catalog": exact.as_posix(), "catalogVersion": "1.0.0.1", "state": "matched"},
        ])
        self.assertIn(hardware.as_posix(), {row["path"] for row in result["snapshot"]["files"]})
        self.assertIn(exact.as_posix(), {row["path"] for row in result["preflight"]["studioSnapshot"]["files"]})
        self.assertIn("Saved revision 1.0.0.1 · Catalog revision 1.0.0.1", markdown(matched))

    def test_saved_mapp_view_entry_traces_ethernet_listeners_and_registered_start_page(self):
        self.local_core("5.29.1")
        folder = self.project / "Physical/ARsim/PC"
        cpu = folder / "Cpu.pkg"
        cpu.write_bytes(cpu.read_bytes().replace(b'ModuleId="PC_any"', b'ModuleId="X20CP1684"').replace(
            b"</Objects>", b'<Object Type="File">Server.mappviewcfg</Object>'
            b'<Object Type="File">Panel.vis</Object></Objects>'))
        self.put(self.studio / "AS/Hardware/Modules/X20CP1684/1.5.0.0/X20CP1684.hwx",
                 '<Module Version="1.5.0.0"><Connectors>'
                 '<Connector Name="IF2"><Connections><Connection Name="Ethernet" /></Connections></Connector>'
                 '<Connector Name="IF3"><Connections><Connection Name="Ethernet" /><Connection Name="Powerlink" />'
                 '</Connections></Connector></Connectors></Module>')
        hardware = folder.parent / "Hardware.hw"
        target = ('<Hardware><Module Name="PC" Type="X20CP1684" Version="1.5.0.0"><Connector Name="IF2">'
                  '<Parameter ID="ActivateDevice" Value="1" /><Parameter ID="Mode" Value="Manual" />'
                  '<Parameter ID="InternetAddress" Value="192.0.2.24" /></Connector></Module></Hardware>')
        self.put(hardware, target)
        server_path = folder / "Server.mappviewcfg"
        server = ('<Configuration><Element Type="MAPPVIEWCFG"><Group ID="Server">'
                  '<Selector ID="WebServerProtocol" Value="3"><Property ID="WebServerPort" Value="81" />'
                  '<Property ID="WebServerPortSsl" Value="443" /><Property ID="SSLConfiguration" Value="PanelTLS" />'
                  '</Selector></Group><Group ID="Client"><Property ID="defaultVisu" Value="CounterPanel" />'
                  '</Group></Element></Configuration>')
        self.put(server_path, server)
        vis = folder / "Panel.vis"
        visualization = ('<v:Visualization xmlns:v="http://www.br-automation.com/iat2015/visualizationDefinition/v2"'
                         ' id="CounterPanel"><StartPage pageRefId="Overview"/><Pages><Page refId="Overview"/>'
                         '</Pages></v:Visualization>')
        self.put(vis, visualization)
        logical = self.project / "Logical/Package.pkg"
        pkg = logical.read_bytes()
        logical.write_bytes(pkg.replace(b"</Objects>", b'<Object Type="File">Overview.page</Object></Objects>'))
        self.put(logical.with_name("Overview.page"),
                 '<p:Page xmlns:p="http://www.br-automation.com/iat2015/pageDefinition/v2" id="Overview" />')
        options = {"mappViewEthernetConnector": "IF2"}

        response = self.inspect(**options)
        self.assertEqual(response["status"], "complete", response["result"]["diagnostics"])
        endpoint = response["result"]["mappViewEndpointReview"]
        self.assertEqual(endpoint["state"], "matched")
        self.assertEqual(endpoint["address"], "192.0.2.24")
        self.assertEqual(endpoint["serverConfig"], "Physical/ARsim/PC/Server.mappviewcfg")
        self.assertEqual(endpoint["visualizationId"], "CounterPanel")
        self.assertEqual(endpoint["startPage"], "Logical/Overview.page")
        self.assertEqual(endpoint["sslConfiguration"], "PanelTLS")
        self.assertEqual([row["defaultUrl"] for row in endpoint["listeners"]],
                         ["http://192.0.2.24:81/index.html", "https://192.0.2.24:443/index.html"])
        self.assertEqual(endpoint["listeners"][0]["explicitVisualizationUrl"],
                         "http://192.0.2.24:81/index.html?visuId=CounterPanel")
        self.assertIn("Default visualization CounterPanel · Start page Overview", markdown(response))
        self.assertNotIn("mappViewEndpointReview", self.inspect()["result"])

        for changed in (target.replace("Manual", "DHCP Client"), target.replace("192.0.2.24", "127.0.0.1"),
                        target.replace('ID="ActivateDevice" Value="1"', 'ID="ActivateDevice" Value="0"')):
            self.put(hardware, changed)
            partial = self.inspect(**options)
            self.assertEqual(partial["status"], "partial")
            browser = partial["result"]["mappViewEndpointReview"]
            self.assertIsNone(browser["address"])
            self.assertEqual(browser["startPageId"], "Overview")
            self.assertTrue(all(row["defaultUrl"] is None for row in browser["listeners"]))
        self.put(hardware, target)
        powerlink = self.inspect(mappViewEthernetConnector="IF3")
        self.assertEqual(powerlink["status"], "partial")
        self.assertIsNone(powerlink["result"]["mappViewEndpointReview"]["address"])

        self.put(server_path, server.replace('ID="WebServerProtocol" Value="3"', 'ID="WebServerProtocol" Value="2"'))
        tls = self.inspect(**options)["result"]["mappViewEndpointReview"]
        self.assertEqual([row["scheme"] for row in tls["listeners"]], ["https"])
        self.put(server_path, server.replace('<Property ID="SSLConfiguration" Value="PanelTLS" />', ""))
        missing_ssl = self.inspect(**options)
        self.assertEqual(missing_ssl["status"], "partial")
        listeners = missing_ssl["result"]["mappViewEndpointReview"]["listeners"]
        self.assertEqual(listeners[0]["defaultUrl"], "http://192.0.2.24:81/index.html")
        self.assertIsNone(listeners[1]["defaultUrl"])

        for changed in (server.replace('Value="443"', 'Value="81"'),
                        server.replace('Value="CounterPanel"', 'Value="Unregistered"')):
            self.put(server_path, changed)
            partial = self.inspect(**options)
            self.assertEqual(partial["status"], "partial")
            self.assertTrue(all(row["defaultUrl"] is None
                                for row in partial["result"]["mappViewEndpointReview"]["listeners"]))
        self.put(server_path, server)
        logical.write_bytes(pkg)
        partial = self.inspect(**options)
        self.assertEqual(partial["status"], "partial")
        self.assertTrue(all(row["defaultUrl"] is None for row in partial["result"]["mappViewEndpointReview"]["listeners"]))

    def test_physical_assembly_review_checks_independent_simulation_settings(self):
        self.local_core("5.29.1")
        folder = self.project / "Physical/ARsim/PC"
        assembly = folder / "mapp6D/FixtureAssembly.assembly6d"
        sim_off = prop("Simulation6D", "SimOff")
        physical = assembly.read_text(encoding="utf-8").replace('<Group ID="Layout">', sim_off + '<Group ID="Layout">')
        self.put(assembly, physical)

        options = {"physicalAssembly": "FixtureAssembly"}
        simulated_cpu = self.inspect(**options)
        self.assertEqual(simulated_cpu["status"], "issues")
        self.assertEqual(simulated_cpu["result"]["physicalAssemblyReview"]["cpuSimulationSource"], "cpu_type")

        cpu = folder / "Cpu.pkg"
        cpu.write_bytes(cpu.read_bytes().replace(b'ModuleId="PC_any"', b'ModuleId="X20CP1684"'))
        hardware = folder.parent / "Hardware.hw"
        target = ('<Hardware xmlns="http://br-automation.co.at/AS/Hardware">'
                  '<Module Name="PC" Type="X20CP1684" Version="1.5.0.0" /></Hardware>')
        self.put(hardware, target)
        catalog = "AS/Hardware/Modules/X20CP1684/1.5.0.0/X20CP1684.hwx"
        simulation = "AS/Hardware/ArCfgGroupSimulation.xml"
        self.put(self.studio / catalog, '<Module Version="1.5.0.0"><Properties Target="SG4">'
                 '<Include File="ArCfgGroupSimulation" /></Properties></Module>')
        group = ('<Configuration xmlns="http://br-automation.co.at/AS/XmlPropertyGrid">'
                 '<Group ID="AR000" FromVersion="A4.04"><Parameter ID="Simulation" Value="0" />'
                 '</Group></Configuration>')
        self.put(self.studio / simulation, group)

        matching = self.inspect(**options)
        self.assertEqual(matching["status"], "complete", matching["result"]["diagnostics"])
        reviewed = matching["result"]["physicalAssemblyReview"]
        self.assertEqual(reviewed["state"], "matched")
        self.assertEqual(reviewed["assemblySimulation"], "SimOff")
        self.assertEqual(reviewed["cpuSimulation"], "0")
        self.assertEqual(reviewed["cpuSimulationSource"], "catalog_default")
        self.assertEqual(reviewed["cpuCatalog"], catalog)
        self.assertEqual(reviewed["cpuSimulationSourcePath"], simulation)
        self.assertIn(simulation, {row["path"] for row in matching["result"]["preflight"]["studioSnapshot"]["files"]})
        self.assertIn("CPU X20CP1684 · Simulation 0 · catalog_default", markdown(matching))
        self.assertNotIn("physicalAssemblyReview", self.inspect()["result"])

        cpu_on = '<Parameter ID="Simulation" Value="1" />'
        cpu_off = '<Parameter ID="Simulation" Value="0" />'
        for assembly_text, cpu_setting, status, expected_source in (
            (physical, cpu_on, "issues", "saved"),
            (physical, cpu_off, "complete", "saved"),
            (physical.replace(sim_off, prop("Simulation6D", "SimOn")), "", "issues", "catalog_default"),
            (physical.replace(sim_off, ""), "", "partial", "catalog_default"),
            (physical.replace(sim_off, sim_off + prop("Simulation6D", "SimOn")), "", "partial", "catalog_default"),
            (physical, cpu_off + cpu_on, "partial", "saved"),
        ):
            with self.subTest(assembly=assembly_text, cpu=cpu_setting):
                self.put(assembly, assembly_text)
                self.put(hardware, target.replace('Version="1.5.0.0" />', f'Version="1.5.0.0">{cpu_setting}</Module>'))
                response = self.inspect(**options)
                self.assertEqual(response["status"], status, response["result"]["diagnostics"])
                result = response["result"]["physicalAssemblyReview"]
                self.assertEqual(result["cpuSimulationSource"], expected_source)
                self.assertEqual(result["state"], {"complete": "matched", "partial": "unverified",
                                                  "issues": "mismatched"}[status])

        self.put(assembly, physical)
        self.put(hardware, target)
        self.put(self.studio / simulation, group.replace("A4.04", "A4.95"))
        unknown_default = self.inspect(**options)
        self.assertEqual(unknown_default["status"], "partial")
        self.assertIsNone(unknown_default["result"]["physicalAssemblyReview"]["cpuSimulation"])
        self.put(self.studio / simulation, group.replace('Value="0"', 'Value="1"'))
        enabled_default = self.inspect(**options)
        self.assertEqual(enabled_default["status"], "issues")
        self.assertEqual(enabled_default["result"]["diagnostics"][0]["scope"], "studio")
        self.assertEqual(enabled_default["result"]["physicalAssemblyReview"]["cpuSimulationSource"], "catalog_default")
        self.put(self.studio / simulation, group)
        self.put(hardware, target.replace('Version="1.5.0.0"', 'Version="1.5.0.1"'))
        missing_revision = self.inspect(**options)
        self.assertEqual(missing_revision["status"], "partial")
        self.assertIsNone(missing_revision["result"]["physicalAssemblyReview"]["cpuSimulation"])

    def test_powerlink_binds_the_direct_6d_controller_and_cpu_system_timer(self):
        self.local_core("5.29.1")
        model = "8FLM11.0000.00I-2"
        cpu_catalog = "AS/Hardware/Modules/PC_any/1.1.1.0/PC_any.hwx"
        device_catalog = f"AS/Hardware/Modules/{model}/1.0.0.1/{model}.hwx"
        for path, version, port in ((cpu_catalog, "1.1.1.0", "IF3"), (device_catalog, "1.0.0.1", "PLK1")):
            self.put(self.studio / path, f'<Module Version="{version}"><Connectors>'
                     f'<Connector Name="{port}"><Connections><Connection Name="Powerlink" />'
                     '</Connections></Connector></Connectors></Module>')

        hardware = self.project / "Physical/ARsim/Hardware.hw"
        cycle = '<Parameter ID="CycleTime" Value="1000" />'
        link = '<Connection Connector="PLK1" TargetModule="PC" TargetConnector="IF3" NodeNumber="16" />'
        target = ('<Hardware xmlns="http://br-automation.co.at/AS/Hardware">'
                  f'<Module Name="Planar" Type="{model}" Version="1.0.0.1">{link}</Module>'
                  '<Module Name="PC" Type="PC_any" Version="1.1.1.0">'
                  f'<Connector Name="IF3">{cycle}</Connector>'
                  '<Connector Name="IF6"><Parameter ID="CycleTime" Value="400" /></Connector>'
                  '<Parameter ID="TimerDeviceType" Value="EPLX2X" />'
                  '<Parameter ID="TimerDevice" Value="PC.IF3" /></Module></Hardware>')
        self.put(hardware, target)
        options = {"expectedControllerType": model, "controllerPowerlinkConnector": "IF3"}

        response = self.inspect(**options)
        self.assertEqual(response["status"], "complete", response["result"]["diagnostics"])
        self.assertEqual(response["result"]["controllerPowerlinkReview"],
                         {"state": "matched", "hardware": "Physical/ARsim/Hardware.hw", "connector": "IF3",
                          "controller": "Planar", "controllerPort": "PLK1", "cpuCatalog": cpu_catalog,
                          "timerType": "EPLX2X", "timerDevice": "PC.IF3", "cycleMicroseconds": 1000})
        self.assertIn("Timer EPLX2X · Device PC.IF3 · Cycle 1000 µs", markdown(response))
        self.assertNotIn("controllerPowerlinkReview", self.inspect(expectedControllerType=model)["result"])

        for changed, status, state in (
            (target.replace("PC.IF3", "PC.IF6"), "issues", "mismatched"),
            (target.replace("EPLX2X", "SWIOTIMER"), "issues", "mismatched"),
            (target.replace('TargetConnector="IF3"', 'TargetConnector="IF6"'), "issues", "mismatched"),
            (target.replace(cycle, cycle + '<Parameter ID="Operation" Value="EthOnly" />'), "issues", "mismatched"),
            (target.replace(cycle, cycle + '<Parameter ID="Mode" Value="CN" />'), "issues", "mismatched"),
            (target.replace(cycle, cycle + '<Parameter ID="ActivatePowerlink" Value="0" />'), "issues", "mismatched"),
            (target.replace(cycle, ""), "partial", "unverified"),
            (target.replace(cycle, cycle * 2), "partial", "unverified"),
            (target.replace(link, link.replace('TargetModule="PC"', 'TargetModule="Coupler"')), "partial", "unverified"),
            (target.replace('Version="1.1.1.0"', 'Version="1.2.0.0"'), "partial", "unverified"),
        ):
            with self.subTest(changed=changed):
                self.put(hardware, changed)
                reviewed = self.inspect(**options)
                self.assertEqual(reviewed["status"], status)
                self.assertEqual(reviewed["result"]["controllerPowerlinkReview"]["state"], state)
                code = "controller_powerlink_mismatch" if status == "issues" else "controller_powerlink_unverified"
                self.assertEqual([row["code"] for row in reviewed["result"]["diagnostics"]], [code])

        self.put(hardware, target)
        wrong_interface = self.inspect(**{**options, "controllerPowerlinkConnector": "IF6"})
        self.assertEqual(wrong_interface["status"], "issues")
        self.assertEqual(wrong_interface["result"]["controllerPowerlinkReview"]["state"], "mismatched")
        with self.assertRaisesRegex(InvalidRequest, "controllerPowerlinkConnector needs expectedControllerType"):
            self.inspect(controllerPowerlinkConnector="IF3")

        assembly = self.project / "Physical/ARsim/PC/mapp6D/FixtureAssembly.assembly6d"
        bare = assembly.read_text(encoding="utf-8")
        fieldbus = group("Fieldbus6D", IFName="IF3", NodeNumber="16")
        configured = bare.replace('<Group ID="Layout">', fieldbus + '<Group ID="Layout">')
        self.put(assembly, configured)
        args = {**options, "controllerPowerlinkAssembly": "FixtureAssembly"}
        response = self.inspect(**args)
        self.assertEqual(response["status"], "complete")
        self.assertEqual(response["result"]["controllerPowerlinkReview"]["assemblyAddress"],
                         {"state": "matched", "assembly": "FixtureAssembly", "assemblyInterface": "IF3",
                          "assemblyPath": "Physical/ARsim/PC/mapp6D/FixtureAssembly.assembly6d",
                          "assemblyNodeNumber": 16, "hardwareNodeNumber": 16})
        self.assertIn("Interface IF3 · Assembly node 16 · Hardware node 16", markdown(response))
        self.assertNotIn("assemblyAddress", self.inspect(**options)["result"]["controllerPowerlinkReview"])

        module_level = target.replace(' NodeNumber="16"', '').replace(
            f'Name="Planar" Type="{model}" Version="1.0.0.1"', f'Name="Planar" Type="{model}" Version="1.0.0.1" NodeNumber="16"')
        both_levels = module_level.replace(link.replace(' NodeNumber="16"', ''), link)
        for hardware_text, assembly_text, status in (
            (module_level, configured, "complete"),
            (both_levels, configured, "complete"),
            (both_levels.replace('NodeNumber="16" />', 'NodeNumber="17" />'), configured, "issues"),
            (target, configured.replace('ID="NodeNumber" Value="16"', 'ID="NodeNumber" Value="17"'), "issues"),
            (target, configured.replace('ID="IFName" Value="IF3"', 'ID="IFName" Value="IF6"'), "issues"),
            (target, configured.replace(prop("IFName", "IF3"), ""), "partial"),
            (target, configured.replace(fieldbus, fieldbus * 2), "partial"),
            (target, configured.replace(prop("NodeNumber", "16"), prop("NodeNumber", "240")), "partial"),
            (target.replace(' NodeNumber="16"', ''), configured, "partial"),
        ):
            with self.subTest(address_status=status, hardware=hardware_text, assembly=assembly_text):
                self.put(hardware, hardware_text)
                self.put(assembly, assembly_text)
                checked = self.inspect(**args)
                self.assertEqual(checked["status"], status, checked["result"]["diagnostics"])
                expected = {"complete": "matched", "issues": "mismatched", "partial": "unverified"}[status]
                powerlink = checked["result"]["controllerPowerlinkReview"]
                self.assertEqual(powerlink["state"], expected)
                self.assertEqual(powerlink["assemblyAddress"]["state"], expected)

        self.put(hardware, target.replace(f'<Connector Name="IF3">{cycle}</Connector>', ""))
        self.put(assembly, configured)
        partial = self.inspect(**args)
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["result"]["controllerPowerlinkReview"]["state"], "unverified")
        self.assertEqual(partial["result"]["controllerPowerlinkReview"]["assemblyAddress"]["state"], "matched")
        reference = self.inspect(**{**args, "controllerPowerlinkAssembly": "NotRegistered"})
        self.assertIn("controller_powerlink_address_unverified", [row["code"] for row in reference["result"]["diagnostics"]])
        with self.assertRaisesRegex(InvalidRequest, "controllerPowerlinkAssembly needs controllerPowerlinkConnector"):
            self.inspect(expectedControllerType=model, controllerPowerlinkAssembly="FixtureAssembly")

    def test_controller_map_requires_each_word_for_the_assembly_and_saved_device(self):
        self.local_core("5.29.1")
        module_type = "8FLM11.0000.00I-2"
        hardware = self.project / "Physical/ARsim/Hardware.hw"
        duration = '<Parameter ID="Cyclic1Duration" Value="1000" />'
        tolerance = '<Parameter ID="Cyclic1Tolerance" Value="0" />'
        target = ('<Hardware xmlns="http://br-automation.co.at/AS/Hardware">'
                  '<Module Name="OtherCPU" Type="PC_any"><Parameter ID="Cyclic1Duration" Value="10000" /></Module>'
                  f'<Module Name="PC" Type="PC_any">{duration}{tolerance}<Connector Name="IF3">'
                  f'<Module Name="PlanarController" Type="{module_type}" Version="1.0.0.1" /></Connector>'
                  '</Module></Hardware>')
        self.put(hardware, target)
        map_path = self.project / "Physical/ARsim/PC/IoMap.iom"
        cpu = map_path.with_name("Cpu.pkg")
        cpu.write_bytes(cpu.read_bytes().replace(b"</Objects>", b'<Object Type="File">IoMap.iom</Object></Objects>'))
        assembly = map_path.parent / "mapp6D/FixtureAssembly.assembly6d"
        assembly.write_bytes(assembly.read_bytes().replace(
            b'<Group ID="Layout">',
            b'<Group ID="IOMapp"><Property ID="Input" Value="gInput"/>'
            b'<Property ID="Output" Value="gOutput"/></Group><Group ID="Layout">'))
        package = self.project / "Logical/Package.pkg"
        package.write_bytes(package.read_bytes().replace(
            b"</Objects>", b'<Object Type="File">Global.var</Object></Objects>', 1))
        self.put(package.with_name("Global.var"),
                 "VAR\ngInput : Mc6DControllerFBIOType;\ngOutput : Mc6DControllerFBIOType;\nEND_VAR\n")
        hwx = self.studio / f"AS/Hardware/Modules/{module_type}/1.0.0.1/{module_type}.hwx"
        channels, rows = [], []
        for role, direction, obj, access, suffix in (("Input", "IN", "2007", "IW", ""),
                                                      ("Output", "OUT", "2008", "QW", "Out")):
            for index in range(200):
                channel = f"EPL_FB_{direction}_{index}_I{obj}_S{index + 1:02X}{suffix}"
                channels.append(f'<Channel ID="{channel}">'
                                f'<Parameter ID="Address" Value="{index * 2:#x}" />'
                                f'<Parameter ID="Direction" Value="{direction}" />'
                                '<Parameter ID="Type" Value="UINT" /></Channel>')
                rows.append(f'Cyclic#1.::g{role}.Array[{index}] AT %{access}."PlanarController".{channel};')
        catalog = '<Module Version="1.0.0.1"><Channels Target="SG4">' + "".join(channels) + "</Channels></Module>"
        self.put(hwx, catalog)
        iom = "VAR_CONFIG\n(* " + rows[0] + " *)\n" + "\n".join(rows) + "\nEND_VAR\n"
        self.put(map_path, iom)
        args = {"expectedControllerType": module_type, "controllerIoAssembly": "FixtureAssembly"}
        response = self.inspect(**args)
        self.assertEqual(response["status"], "complete", response["result"]["diagnostics"])
        verified = response["result"]["controllerIoReview"]
        self.assertEqual(verified["state"], "matched")
        self.assertEqual(verified["taskClasses"], [1])
        self.assertEqual({role: value["matchedRows"] for role, value in verified["directions"].items()},
                         {"Input": 200, "Output": 200})
        self.assertIn("gOutput · 200 matched", markdown(response))
        self.assertNotIn("taskTiming", verified)

        timed_args = {**args, "controllerIoTaskClass": 1}
        timed = self.inspect(**timed_args)
        self.assertEqual(timed["status"], "complete", timed["result"]["diagnostics"])
        timing = timed["result"]["controllerIoReview"]
        self.assertEqual(timing["state"], "matched")
        self.assertEqual(timing["expectedTaskClass"], 1)
        self.assertEqual(timing["taskTiming"], {"state": "saved", "hardware": "Physical/ARsim/Hardware.hw",
                                                "durationMicroseconds": 1000, "toleranceMicroseconds": 0})
        self.assertIn("Cyclic#1 timing · saved · Duration 1000 µs · Tolerance 0 µs", markdown(timed))

        for qualifier, classes, unqualified in (("Cyclic#2.", [1, 2], 0), ("", [1], 1)):
            with self.subTest(qualifier=qualifier):
                self.put(map_path, iom.replace(rows[-1], rows[-1].replace("Cyclic#1.", qualifier)))
                self.assertEqual(self.inspect(**args)["status"], "complete")
                wrong_task = self.inspect(**timed_args)
                self.assertEqual(wrong_task["status"], "issues")
                summary = wrong_task["result"]["controllerIoReview"]
                self.assertEqual(summary["state"], "mismatched")
                self.assertEqual(summary["taskClasses"], classes)
                self.assertEqual(summary["unqualifiedRows"], unqualified)
                self.assertEqual([row["code"] for row in wrong_task["result"]["diagnostics"]],
                                 ["controller_io_task_class_mismatch"])
        self.put(map_path, iom)

        for replacement in ("", duration * 2, duration.replace("1000", "-1"),
                            duration.replace("1000", "4294967296")):
            with self.subTest(timing_override=replacement):
                self.put(hardware, target.replace(duration, replacement))
                review = self.inspect(**timed_args)["result"]
                self.assertEqual(review["controllerIoReview"]["state"], "matched")
                self.assertEqual(review["controllerIoReview"]["taskTiming"],
                                 {"state": "unverified", "hardware": "Physical/ARsim/Hardware.hw",
                                  "durationMicroseconds": None, "toleranceMicroseconds": 0})
                self.assertEqual([(row["severity"], row["code"]) for row in review["diagnostics"]],
                                 [("warning", "controller_io_timing_unverified")])
        self.put(hardware, target)

        with self.assertRaisesRegex(InvalidRequest, "controllerIoTaskClass needs controllerIoAssembly"):
            self.inspect(expectedControllerType=module_type, controllerIoTaskClass=1)
        for task_class in (0, 9, True, "1"):
            with self.subTest(invalid_class=task_class), self.assertRaisesRegex(InvalidRequest, "integer between 1 and 8"):
                self.inspect(**args, controllerIoTaskClass=task_class)

        for changed, count, missing in (
            (iom.replace(rows[-1], rows[-1].replace("%QW", "%IW")), 1, 1),
            (iom.replace(rows[-1], rows[-1].replace("PlanarController", "WrongDevice")), 1, 1),
            (iom.replace(rows[-1], rows[-2]), 1, 1),
            (iom.replace(rows[-1], ""), 0, 1),
        ):
            with self.subTest(invalid=count, same_length=len(changed) == len(iom)):
                self.put(map_path, changed)
                mismatch = self.inspect(**args)["result"]["controllerIoReview"]
                self.assertEqual(mismatch["state"], "mismatched")
                self.assertEqual(len(mismatch["invalidRows"]), count)
                self.assertEqual(len(mismatch["directions"]["Output"]["missingIndices"]), missing)

        self.put(map_path, iom)
        self.put(hwx, catalog.replace('Value="0x2"', 'Value="0x6"', 1))
        catalog_issue = self.inspect(**args)["result"]["diagnostics"]
        self.assertEqual([issue["code"] for issue in catalog_issue], ["controller_io_catalog_unverified"])

    def test_missing_exact_version_identifies_other_catalog_versions(self):
        apj = self.project / "Loop.apj"
        apj.write_bytes(apj.read_bytes().replace(b'mapp6D Version="2.2.0"', b'mapp6D Version="2.4.1"'))
        response = self.inspect()
        self.assertEqual(response["status"], "issues")
        result = response["result"]
        package = result["preflight"]["technologyPackages"][0]
        self.assertEqual(package["catalogDirectories"], ["2.2.0"])
        self.assertIsNone(package["internalVersion"])
        self.assertIn("package_version_missing", {item["code"] for item in result["diagnostics"]})

    def test_unregistered_library_does_not_satisfy_dependency(self):
        self.local_core("5.29.1", register=False)
        issues = self.inspect()["result"]["diagnostics"]
        self.assertEqual(sum(item["code"] == "dependency_not_selected" for item in issues), 2)

    def test_old_core_and_package_lockout_are_reported(self):
        self.local_core("5.25.10")
        lockout = group("Lockout1", VersionType="mappView", ToVersion="5.24.5")
        self.manifest("mapp6D", "2.2.0", "2.2.0.9", self.six_d_components() + lockout, "4.9.2")
        issues = self.inspect()["result"]["diagnostics"]
        codes = [item["code"] for item in issues]
        self.assertEqual(codes.count("version_out_of_range"), 2)
        self.assertIn("package_lockout", codes)

    def test_runtime_root_override_reports_absent_runtime_manifest(self):
        self.local_core("5.29.1")
        result = self.inspect(runtimeRoot="DifferentRuntimeCatalog")["result"]
        self.assertIsNone(result["preflight"]["runtime"]["manifest"])
        issues = [item for item in result["diagnostics"] if item["scope"] == "runtime"]
        self.assertEqual(issues[0]["path"], "J0493/SG4/Config.xml")
        self.assertEqual(issues[0]["code"], "missing_file")

    def test_present_manifest_must_identify_the_selected_version(self):
        self.local_core("5.29.1")
        path = self.studio / SIX_D_MANIFEST
        path.write_bytes(path.read_bytes().replace(b'ID="Version" Value="2.2.0"', b'ID="Version" Value="2.4.1"'))
        result = self.inspect()["result"]
        self.assertIn("package_identity_mismatch", {item["code"] for item in result["diagnostics"]})

    def test_transfer_payload_presence_does_not_prove_a_version(self):
        self.local_core("5.29.1")
        transfer = group("Transfer", Module_mvLoader="mvLoader")
        self.manifest("mappView", "5.24.5", "5.24.5.104", transfer, "4.9")
        payload = PACKAGES / "mappView/5.24.5/Transfer/Modules/SG4/IA32/mvLoader.br"
        self.put(self.studio / payload, "marker")
        response = self.inspect()
        self.assertEqual(response["status"], "partial")
        view = response["result"]["preflight"]["technologyPackages"][1]
        self.assertEqual(view["components"][0]["payloadCandidates"], [payload.as_posix()])
        self.assertIsNone(view["components"][0]["source"])

    def native_request(self, operation, **overrides):
        arguments = {"project": "Loop/Loop.apj", "studioRoot": "Install/AS412", **overrides}
        return execute({"schemaVersion": 1, "workspace": "native",
                        "operation": operation, "arguments": arguments}, self.root)

    def test_native_plan_binds_non_xml_source_and_rejects_reuse(self):
        self.local_core("5.29.1")
        extra = self.project / "Logical/Code.st"
        self.put(extra, "x := 1;")
        old = self.native_request("build_plan")["result"]["buildPlan"]
        self.put(extra, "x := 2;")
        with patch("br_automation_studio.native_build.run_build") as worker:
            response = self.native_request("build_execute", planSha256=old["sha256"], jobDirectory="job1")
            worker.assert_not_called()
        self.assertEqual(response["status"], "issues")
        self.assertIn("build_plan_changed", [item["code"] for item in response["result"]["diagnostics"]])
        self.assertFalse((self.root / "job1").exists())

    def test_native_layout_device_pins_saved_target_and_requires_compiled_mapping(self):
        self.local_core("5.29.1")
        hardware = self.project / "Physical/ARsim/Hardware.hw"
        original = b'<Hardware><Module Name="PC"></Module></Hardware>'
        device = (b'<Group ID="FileDevice1"/><Parameter ID="FileDeviceName1" Value="6DData"/>'
                  b'<Parameter ID="FileDevicePath1" Value="USER_PATH"/>')
        valid = original.replace(b"</Module>", device + b"</Module>", 1)
        options = {"verifyLayoutDevice": True}
        for configured in (original, valid.replace(b"USER_PATH", b"OTHER_PATH")):
            hardware.write_bytes(configured)
            blocked = self.native_request("build_plan", **options)["result"]
            self.assertIsNone(blocked["buildPlan"])
            self.assertEqual(blocked["diagnostics"][-1]["code"], "layout_device_unverified")
        hardware.write_bytes(valid)
        planned = self.native_request("build_plan", **options)
        plan = planned["result"]["buildPlan"]
        self.assertEqual(plan["manifest"]["layoutDevice"],
                         {"state": "present", "path": "Physical/ARsim/Hardware.hw", "slot": "1", "target": "USER_PATH"})
        self.assertIn("Pinned 6DData slot 1", markdown(planned))

        with patch("br_automation_studio.native_build.run_build") as worker:
            omitted = self.native_request("build_execute", planSha256=plan["sha256"], jobDirectory="omitted")
            worker.assert_not_called()
        self.assertEqual(omitted["result"]["diagnostics"][-1]["code"], "build_plan_changed")

        def native_worker(args, project, dispatch, log, timeout):
            dispatch(42)
            ruc = Path(args[args.index("-o") + 1]) / "ARsim/PC/RUCPackage/RUCPackage.zip"
            ruc.parent.mkdir(parents=True)
            with ZipFile(ruc, "w") as archive:
                archive.writestr("FilesToTransfer/Data0/Test.br", b"modeled package")
                if device_param is not None:
                    tree = (f'<?xml version="1.0"?><tree><n ID="DEVICES"><n ID="6DData">'
                            f'<d ID="DeviceParam">{device_param}</d><d ID="DDriverName">ExampleDriver</d>'
                            f'</n></n></tree>')
                    archive.writestr("FilesToTransfer/Data0/$$sysconf.br", tree.encode())
            log.write(b"Build: 0 error(s), 0 warning(s)\r\n")
            return 0, False, "empty"

        with patch("br_automation_studio.native_build.run_build", side_effect=native_worker):
            for device_param, job_name in ((None, "missing"), ("/DEVICE=OTHER_PATH", "changed"),
                                           ("/DEVICE=USER_PATH", "matched")):
                with self.subTest(device=device_param):
                    receipt = self.native_request("build_execute", **options, planSha256=plan["sha256"],
                                                  jobDirectory=job_name)["result"]
                    job = receipt["nativeBuild"]
                    if job_name == "matched":
                        self.assertEqual(job["status"], "succeeded")
                        self.assertEqual(job["package"]["layoutDevice"]["compiled"]["deviceParameter"], device_param)
                    else:
                        self.assertEqual(job["status"], "artifact_failed")
                        self.assertEqual(receipt["diagnostics"][-1]["code"], "ruc_verification_failed")

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": -1, "version": None})
    def test_native_build_pins_and_retains_workstation_report(self, msi):
        self.prepare_simulation()
        request = {
            "schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
            "arguments": {"studioRoot": "Install/AS412", "targetMapp6D": "2.7", "mapp6DSelector": "2.7.0",
                          "mappMotionSelector": "5.29.1", "mappViewSelector": "5.24.5"},
        }
        receipt = self.root / "workstation.json"
        self.put(receipt, json.dumps(execute(request, self.root)))
        original = receipt.read_bytes()
        options = {"environmentReport": receipt.name}
        planned = self.native_request("build_plan", **options)
        self.assertEqual(planned["status"], "complete", planned["result"]["diagnostics"])
        self.assertIn("### Workstation package review", markdown(planned))
        plan = planned["result"]["buildPlan"]
        review = plan["manifest"]["environmentReview"]
        self.assertEqual(review["state"], "matched")
        self.assertEqual(review["receipt"]["sha256"], sha256(original).hexdigest())

        with patch("br_automation_studio.native_build.run_build") as worker:
            omitted = self.native_request("build_execute", planSha256=plan["sha256"], jobDirectory="omitted")
            receipt.write_bytes(original + b"\n")
            changed = self.native_request("build_execute", **options, planSha256=plan["sha256"], jobDirectory="changed")
            worker.assert_not_called()
        for response in (omitted, changed):
            self.assertEqual(response["result"]["diagnostics"][-1]["code"], "build_plan_changed")
        self.assertFalse((self.root / "omitted").exists())
        self.assertFalse((self.root / "changed").exists())
        receipt.write_bytes(original)

        def stage_and_change(manifest, destination):
            stage_inputs(manifest, destination)
            receipt.write_bytes(original + b"\n")

        with (patch("br_automation_studio.native_build.stage_inputs", side_effect=stage_and_change),
              patch("br_automation_studio.native_build.run_build") as worker):
            late = self.native_request("build_execute", **options, planSha256=plan["sha256"],
                                       jobDirectory="after-stage")["result"]
            worker.assert_not_called()
        self.assertEqual(late["nativeBuild"]["status"], "not_dispatched")
        self.assertIn("workstation package report changed before dispatch", late["diagnostics"][-1]["message"])
        receipt.write_bytes(original)

        job_dir = self.root / "retained"

        def modeled_builder(args, project, dispatch, log, timeout):
            self.assertEqual((job_dir / "simulation-environment.json").read_bytes(), original)
            dispatch(42)
            ruc = Path(args[args.index("-o") + 1]) / "ARsim/PC/RUCPackage/RUCPackage.zip"
            ruc.parent.mkdir(parents=True)
            with ZipFile(ruc, "w") as archive:
                archive.writestr("FilesToTransfer/Data0/Test.br", "modeled package payload")
            log.write(b"Build: 0 error(s), 0 warning(s)\r\n")
            return 0, False, "empty"

        with patch("br_automation_studio.native_build.run_build", side_effect=modeled_builder) as worker:
            completed = self.native_request("build_execute", **options, planSha256=plan["sha256"],
                                            jobDirectory=job_dir.name)
            worker.assert_called_once()
        self.assertEqual(completed["result"]["nativeBuild"]["status"], "succeeded")
        receipt.write_bytes(original + b"\n")
        _, job, _, _ = bound_receipts(SavedFiles(job_dir))
        self.assertEqual(job["environmentReport"]["sha256"], sha256(original).hexdigest())
        (job_dir / "simulation-environment.json").write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "retained workstation package report does not match"):
            bound_receipts(SavedFiles(job_dir))

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_build_checks_the_save_and_readback_from_the_export_review(self, msi):
        self.prepare_simulation()
        export, raw, route = self.launchpad_route()
        request = {"schemaVersion": 1, "workspace": "preflight", "operation": "launchpad_export_review",
                   "arguments": {key: route[key] for key in ("launchPadProject", "launchPadReadback", "launchPadExport")}}
        reviewed = execute(request, self.root)
        self.assertEqual(reviewed["status"], "complete")
        export_receipt = self.root / "export-review.json"
        self.put(export_receipt, json.dumps(reviewed))
        workstation = execute({"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
                               "arguments": {"studioRoot": "Install/AS412", "targetMapp6D": "2.7",
                                             "mapp6DSelector": "2.7.0", "mappMotionSelector": "5.29.1",
                                             "mappViewSelector": "5.24.5"}}, self.root)
        self.put(self.root / "workstation.json", json.dumps(workstation))
        args = {"environmentReport": "workstation.json", "launchPadExport": export.name,
                "launchPadExportReport": export_receipt.name}

        preflight = self.simulation(**args)
        self.assertEqual(preflight["status"], "complete", preflight["result"]["diagnostics"])
        self.assertIn("LaunchPad export review matched", markdown(preflight))
        self.put(self.root / "preflight.json", json.dumps(preflight))
        options = route | {"environmentReport": "workstation.json", "simulationPreflightReport": "preflight.json"}
        plan = self.native_request("build_plan", **options)["result"]["buildPlan"]
        summary = plan["manifest"]["simulationPreflightReview"]
        export_review_bytes = export_receipt.read_bytes()
        self.assertEqual(summary["launchPadExportReportSha256"], sha256(export_review_bytes).hexdigest())
        retained = options | {"launchPadExportReport": export_receipt.name}
        pinned = self.native_request("build_plan", **retained)
        plan = pinned["result"]["buildPlan"]
        self.assertEqual(plan["manifest"]["launchPadRoute"]["files"]["exportReview"]["sha256"],
                         summary["launchPadExportReportSha256"])

        export_receipt.write_bytes(export_review_bytes + b"\n")
        changed_report = self.native_request("build_plan", **retained)["result"]
        self.assertIsNone(changed_report["buildPlan"])
        self.assertIn("receipt differs from", changed_report["diagnostics"][-1]["message"])
        export_receipt.write_bytes(export_review_bytes)

        def stage_and_change(manifest, destination):
            stage_inputs(manifest, destination)
            export_receipt.write_bytes(export_review_bytes + b"\n")

        with (patch("br_automation_studio.native_build.stage_inputs", side_effect=stage_and_change),
              patch("br_automation_studio.native_build.run_build") as worker):
            late = self.native_request("build_execute", **retained, planSha256=plan["sha256"],
                                       jobDirectory="changed-export-review")["result"]
            worker.assert_not_called()
        self.assertEqual(late["nativeBuild"]["status"], "not_dispatched")
        self.assertIn("launchpad/export-review.json", late["diagnostics"][-1]["message"])
        export_receipt.write_bytes(export_review_bytes)

        export.write_bytes(raw + b"\n")
        wrong_export = self.simulation(**args)
        self.assertEqual(wrong_export["status"], "issues")
        self.assertEqual(wrong_export["result"]["diagnostics"][-1]["code"], "launchpad_export_report_mismatch")
        export.write_bytes(raw)

        readback = self.root / route["launchPadReadback"]
        readback.write_bytes(readback.read_bytes() + b"\n")
        self.assertEqual(execute(request, self.root)["status"], "complete")
        changed = self.native_request("build_plan", **options)["result"]
        self.assertIsNone(changed["buildPlan"])
        self.assertIn("(readback)", changed["diagnostics"][-1]["message"])

        lpj = self.root / route["launchPadProject"]
        lpj.write_bytes(lpj.read_bytes() + b"alternate")
        updated = json.loads(readback.read_bytes())
        updated["source"]["sha256"] = sha256(lpj.read_bytes()).hexdigest()
        self.put(readback, json.dumps(updated))
        self.assertEqual(execute(request, self.root)["status"], "complete")
        changed = self.native_request("build_plan", **options)["result"]
        self.assertIsNone(changed["buildPlan"])
        self.assertIn("(project, readback)", changed["diagnostics"][-1]["message"])

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_build_requires_the_same_saved_project_simulation_preflight(self, msi):
        self.prepare_simulation()
        export, raw, route = self.launchpad_route()
        workstation = self.root / "workstation.json"
        request = {
            "schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
            "arguments": {"studioRoot": "Install/AS412", "targetMapp6D": "2.7", "mapp6DSelector": "2.7.0",
                          "mappMotionSelector": "5.29.1", "mappViewSelector": "5.24.5"},
        }
        self.put(workstation, json.dumps(execute(request, self.root)))
        environment = {"environmentReport": workstation.name}
        saved = self.simulation(**environment, launchPadExport=export.name)
        self.assertIn(saved["status"], {"complete", "partial"}, saved["result"]["diagnostics"])
        receipt = self.root / "reviewed-preflight.json"
        self.put(receipt, json.dumps(saved))
        original = receipt.read_bytes()
        options = route | environment | {"simulationPreflightReport": receipt.name}
        planned = self.native_request("build_plan", **options)
        plan = planned["result"]["buildPlan"]
        self.assertIsNotNone(plan, planned["result"]["diagnostics"])
        reviewed = plan["manifest"]["simulationPreflightReview"]
        self.assertEqual(reviewed["receipt"]["sha256"], sha256(original).hexdigest())
        self.assertEqual(reviewed["exportSha256"], sha256(raw).hexdigest())
        self.assertIn("### Saved-project simulation preflight", markdown(planned))
        execute_options = options | {"planSha256": plan["sha256"], "jobDirectory": "bound-job"}

        with patch("br_automation_studio.native_build.run_build") as worker:
            export.write_bytes(raw + b"<!-- Native export changed -->")
            changed_export = self.native_request("build_execute", **execute_options)["result"]
            self.assertIsNone(changed_export["buildPlan"])
            self.assertIn("The native LaunchPad export differs", changed_export["diagnostics"][-1]["message"])
            export.write_bytes(raw)

            apj = self.project / "Loop.apj"
            project = apj.read_bytes()
            apj.write_bytes(project + b"\n")
            changed_source = self.native_request("build_execute", **execute_options)["result"]
            self.assertIsNone(changed_source["buildPlan"])
            self.assertIn("A source file reviewed", changed_source["diagnostics"][-1]["message"])
            apj.write_bytes(project)

            workstation_original = workstation.read_bytes()
            workstation.write_bytes(workstation_original + b"\n")
            changed_workstation = self.native_request("build_execute", **execute_options)["result"]
            self.assertIsNone(changed_workstation["buildPlan"])
            self.assertIn("workstation package report differs", changed_workstation["diagnostics"][-1]["message"])
            workstation.write_bytes(workstation_original)

            with patch("br_automation_studio.simulation_preflight.installed_product",
                       return_value={"stateCode": -1, "version": None}):
                blocked = self.simulation(**environment, launchPadExport=export.name)
            self.put(receipt, json.dumps(blocked))
            rejected = self.native_request("build_execute", **execute_options)["result"]
            self.assertIsNone(rejected["buildPlan"])
            self.assertEqual(rejected["diagnostics"][-1]["code"], "simulation_preflight_report_unverified")
            self.assertIn("'blocked'", rejected["diagnostics"][-1]["message"])
            receipt.write_bytes(original + b"\n")
            changed_receipt = self.native_request("build_execute", **execute_options)["result"]
            self.assertEqual(changed_receipt["diagnostics"][-1]["code"], "build_plan_changed")
            receipt.write_bytes(original)
            worker.assert_not_called()
            self.assertFalse((self.root / execute_options["jobDirectory"]).exists())

        def stage_and_change(manifest, destination):
            stage_inputs(manifest, destination)
            receipt.write_bytes(original + b"\n")

        with (patch("br_automation_studio.native_build.stage_inputs", side_effect=stage_and_change),
              patch("br_automation_studio.native_build.run_build") as worker):
            late = self.native_request("build_execute", **(execute_options | {"jobDirectory": "late"}))["result"]
            worker.assert_not_called()
        self.assertEqual(late["nativeBuild"]["status"], "not_dispatched")
        self.assertIn("saved-project simulation preflight changed", late["diagnostics"][-1]["message"])
        receipt.write_bytes(original)

        job_dir = self.root / execute_options["jobDirectory"]
        retained = job_dir / "simulation-preflight.json"

        def modeled_builder(args, project, dispatch, log, timeout):
            self.assertEqual(retained.read_bytes(), original)
            dispatch(42)
            ruc = Path(args[args.index("-o") + 1]) / "ARsim/PC/RUCPackage/RUCPackage.zip"
            ruc.parent.mkdir(parents=True)
            with ZipFile(ruc, "w") as archive:
                archive.writestr("FilesToTransfer/Data0/Test.br", "modeled package payload")
            log.write(b"Build: 0 error(s), 0 warning(s)\r\n")
            return 0, False, "empty"

        with patch("br_automation_studio.native_build.run_build", side_effect=modeled_builder) as worker:
            completed = self.native_request("build_execute", **execute_options)["result"]
            worker.assert_called_once()
        self.assertEqual(completed["nativeBuild"]["status"], "succeeded")
        _, job, _, _ = bound_receipts(SavedFiles(job_dir))
        self.assertEqual(job["simulationPreflightReport"]["sha256"], reviewed["receipt"]["sha256"])
        retained.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "retained saved-project simulation preflight does not match"):
            bound_receipts(SavedFiles(job_dir))

    def test_native_result_retains_warning_and_ruc(self):
        self.local_core("5.29.1")
        self.put(self.project / "BuildOnly/old.txt", "previous output")
        plan = self.native_request("build_plan")["result"]["buildPlan"]

        def worker(args, project, dispatch, log, timeout):
            self.assertNotEqual(project, self.project)
            self.assertFalse((project / "BuildOnly/old.txt").exists())
            self.assertIn("-simulation", args)
            self.assertIn("-buildRUCPackage", args)
            self.assertEqual(timeout, 12)
            dispatch(42)
            file = Path(args[args.index("-o") + 1]) / "ARsim/PC/RUCPackage/RUCPackage.zip"
            file.parent.mkdir(parents=True)
            with ZipFile(file, "w") as archive:
                archive.writestr("FilesToTransfer/Data0/Test.br", "native package placeholder")
            log.write(b"Build: 0 error(s), 1 warning(s)\r\n")
            return 1, False, "empty"

        with patch("br_automation_studio.native_build.run_build", side_effect=worker) as launch:
            response = self.native_request("build_execute", planSha256=plan["sha256"],
                                           jobDirectory="job1", timeoutSeconds=12)
            repeated = self.native_request("build_execute", planSha256=plan["sha256"], jobDirectory="job1")
            self.assertEqual(repeated["status"], "issues")
            launch.assert_called_once()
        self.assertEqual(response["status"], "partial")
        result = response["result"]["nativeBuild"]
        self.assertEqual(result["status"], "succeeded")
        self.assertTrue(result["package"]["verifiedZip"])
        self.assertEqual(json.loads((self.root / "job1/job.json").read_bytes()), result)
        self.assertEqual((self.project / "BuildOnly/old.txt").read_text(encoding="utf-8"), "previous output")

    def test_generated_motion_symbols_are_pinned_and_verified_after_native_build(self):
        self.local_core("5.29.1")
        plan = self.native_request("build_plan", verifyMotionSymbols=True)["result"]["buildPlan"]
        expected = plan["manifest"]["motionSymbols"]
        self.assertEqual(expected["Mc6DElements.var"], [{"name": "FixtureAssembly", "type": "Mc6DAssemblyType"}])
        self.assertEqual(expected["TrafficElements.var"], [
            {"name": "DemoTraffic", "type": "MpTrafficManagerType"},
            {"name": "Load", "type": "MpTrafficStationType"},
            {"name": "Transit", "type": "MpTrafficWaypointType"},
            {"name": "Inspect", "type": "MpTrafficStationType"},
        ])

        def worker(args, project, dispatch, log, timeout):
            dispatch(42)
            ruc = Path(args[args.index("-o") + 1]) / "ARsim/PC/RUCPackage/RUCPackage.zip"
            ruc.parent.mkdir(parents=True)
            with ZipFile(ruc, "w") as archive:
                archive.writestr("FilesToTransfer/Data0/Test.br", "synthetic build")
            generated = Path(args[args.index("-t") + 1]) / "Includes/AS_TempDecl/ARsim/GlobalComponents"
            for filename, rows in expected.items():
                lines = ["VAR"]
                for row in rows:
                    lines.append(f"    {row['name']} : {{REDUND_UNREPLICABLE}} {row['type']}; (* trace *)")
                content = "\n".join(lines + ["END_VAR", ""])
                if project.parent.name == "mistyped":
                    content = content.replace("Transit : {REDUND_UNREPLICABLE} MpTrafficWaypointType;",
                                              "Transit : {REDUND_UNREPLICABLE} MpTrafficStationType;")
                self.put(generated / filename, content)
            log.write(b"Build: 0 error(s), 0 warning(s)\r\n")
            return 0, False, "empty"

        with patch("br_automation_studio.native_build.run_build", side_effect=worker) as native:
            omitted = self.native_request("build_execute", planSha256=plan["sha256"], jobDirectory="omitted")
            self.assertEqual(omitted["result"]["diagnostics"][-1]["code"], "build_plan_changed")
            native.assert_not_called()
            result = self.native_request("build_execute", planSha256=plan["sha256"], verifyMotionSymbols=True,
                                         jobDirectory="recognized")
            bad = self.native_request("build_execute", planSha256=plan["sha256"], verifyMotionSymbols=True,
                                      jobDirectory="mistyped")["result"]
        job = result["result"]["nativeBuild"]
        self.assertEqual(job["status"], "succeeded")
        self.assertEqual(job, json.loads((self.root / "recognized/job.json").read_bytes()))
        assembly, traffic = job["motionSymbols"]
        self.assertEqual(sha256((self.root / "recognized" / assembly["path"]).read_bytes()).hexdigest(),
                         assembly["sha256"])
        self.assertEqual(traffic["declarations"][2], {"name": "Transit", "type": "MpTrafficWaypointType", "line": 4})
        self.assertIn("| Transit | MpTrafficWaypointType | 4 |", markdown(result))
        self.assertEqual(bad["nativeBuild"]["status"], "artifact_failed")
        self.assertEqual(bad["diagnostics"][-1]["code"], "motion_symbols_unverified")

    def launchpad_route(self):
        lpj = self.root / "Source.lpj"
        lpj.write_bytes(b"synthetic LaunchPad save")
        readback = {
            "schemaVersion": 1, "codec": {"name": "zipson", "version": "0.2.12"},
            "source": {"fileName": lpj.name, "sha256": sha256(lpj.read_bytes()).hexdigest()},
            "decoded": {"launchpad_version": "1.4", "segments": [
                            {"id": "master", "type": "S3-AS", "w": 240, "h": 240, "x": 0, "y": 0, "master": True},
                            {"id": "next", "type": "S3-AS", "w": 240, "h": 240, "x": 240, "y": 0, "master": False},
                        ],
                        "workstations": [{"id": "a", "name": "OriginalLoad"}, {"id": "c", "name": "Inspect"}],
                        "gates": [{"id": "b", "name": "Transit"}], "recipe_nodes": [
                            {"recipe_id": "a", "id": "a", "type_name": "workstation", "targets": ["b"]},
                            {"recipe_id": "b", "id": "b", "type_name": "gate", "targets": ["c"]},
                            {"recipe_id": "c", "id": "c", "type_name": "workstation", "targets": ["end"]},
                            {"recipe_id": "end", "id": "a", "type_name": "workstation", "targets": [],
                             "name": "recipe_loop_merge_node"},
                        ]},
        }
        self.put(self.root / "Readback.json", json.dumps(readback))
        self.put(self.root / "Rename.json", '{"OriginalLoad":"Load"}')
        export = self.root / "Modeled.x6d"
        raw = b"""<Model>
          <Group ID="Segments"><Group ID="A"/><Group ID="B"/></Group>
          <Group ID="Stations">
            <Group ID="a"><Property ID="Name" Value="OriginalLoad"/>
              <Group ID="NextGates"><Property Value="b"/></Group></Group>
            <Group ID="c"><Property ID="Name" Value="Inspect"/>
              <Group ID="NextStations"><Property Value="a"/></Group></Group>
          </Group>
          <Group ID="Gates"><Group ID="b"><Property ID="Name" Value="Transit"/>
            <Group ID="NextStations"><Property Value="c"/></Group></Group></Group>
        </Model>"""
        export.write_bytes(raw)
        arguments = {"launchPadProject": lpj.name, "launchPadReadback": "Readback.json",
                     "launchPadExport": export.name, "managerId": "DemoTraffic", "nameMap": "Rename.json"}
        return export, raw, arguments

    def test_launchpad_build_retains_verified_inputs_and_rejects_late_export_change(self):
        export, raw, arguments = self.launchpad_route()
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", launchPadProject=arguments["launchPadProject"])
        self.local_core("5.29.1")
        wrong = self.native_request("build_plan", **(arguments | {"managerId": "Other"}))["result"]
        self.assertIsNone(wrong["buildPlan"])
        self.assertEqual(wrong["diagnostics"][-1]["code"], "launchpad_build_route_unverified")
        plan = self.native_request("build_plan", **arguments)["result"]["buildPlan"]
        binding = plan["manifest"]["launchPadRoute"]
        self.assertEqual(binding["objects"][0]["importedName"], "Load")
        self.assertEqual(binding["files"]["export"]["sha256"], sha256(raw).hexdigest())
        self.assertNotIn("layout", binding)
        self.assertNotIn("positions", binding)
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", verifyLaunchPadLayout=True)
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", verifyLaunchPadPositions=True)
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", launchPadWidgetId="DemoOverview_LoopOverview")
        no_page = self.native_request("build_plan", **arguments, launchPadWidgetId="DemoOverview_LoopOverview")["result"]
        self.assertIsNone(no_page["buildPlan"])
        self.assertEqual(no_page["diagnostics"][-1]["code"], "launchpad_build_widget_unverified")
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", verifyLaunchPadRules=True)
        rules = self.native_request("build_plan", **arguments, verifyLaunchPadRules=True)["result"]["buildPlan"]
        self.assertEqual(rules["manifest"]["launchPadRoute"]["rules"], {"DemoRules": []})
        rule_file = self.project / "Physical/ARsim/PC/mapp6D/DemoRules.trafficrulelist"
        before = rule_file.read_bytes()
        unsupported = b'<Selector ID="TrafficRule[1]" Value="OtherRule"/>'
        rule_file.write_bytes(before.replace(b"</Element>", unsupported + b"</Element>"))
        unverified = self.native_request("build_plan", **arguments, verifyLaunchPadRules=True)["result"]
        self.assertIsNone(unverified["buildPlan"])
        self.assertEqual(unverified["diagnostics"][-1]["code"], "launchpad_build_rules_unverified")
        rule_file.write_bytes(before)
        no_positions = self.native_request("build_plan", **arguments, verifyLaunchPadPositions=True)["result"]
        self.assertIsNone(no_positions["buildPlan"])
        self.assertEqual(no_positions["diagnostics"][-1]["code"], "launchpad_build_positions_unverified")
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", verifyLaunchPadRecovery=True)
        no_recovery = self.native_request("build_plan", **arguments, verifyLaunchPadRecovery=True)["result"]
        self.assertIsNone(no_recovery["buildPlan"])
        self.assertEqual(no_recovery["diagnostics"][-1]["code"], "launchpad_build_recovery_unverified")
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", verifyLaunchPadMotionLimits=True)
        missing_limits = self.native_request("build_plan", **arguments, verifyLaunchPadMotionLimits=True)["result"]
        self.assertIsNone(missing_limits["buildPlan"])
        self.assertEqual(missing_limits["diagnostics"][-1]["code"], "launchpad_build_motion_limits_unverified")
        self.assertIn("InPlaneVelLim, InPlaneAccLim", missing_limits["diagnostics"][-1]["message"])
        with self.assertRaisesRegex(InvalidRequest, "Missing LaunchPad build inputs"):
            self.native_request("build_plan", launchPadReadAxes=["X", "Y"])
        with self.assertRaisesRegex(InvalidRequest, "distinct axis names"):
            self.native_request("build_plan", **arguments, launchPadReadAxes=["X", "X"])
        missing_axes = self.native_request("build_plan", **arguments, launchPadReadAxes=["X", "Y"])["result"]
        self.assertIsNone(missing_axes["buildPlan"])
        self.assertEqual(missing_axes["diagnostics"][-1]["code"], "launchpad_build_io_unverified")
        self.assertIn("Xaxis needs an explicit TRUE", missing_axes["diagnostics"][-1]["message"])

        layout_file = self.project / "Physical/ARsim/PC/mapp6D/FixtureLayout.layout6d"
        base_layout = layout_file.read_bytes()
        segments = b"""<Group ID="Segments">
          <Group ID="Segment[1]"><Property ID="TypeGrid240" Value="0"/>
            <Property ID="X" Value="0"/><Property ID="Y" Value="0"/><Property ID="IsMaster" Value="true"/></Group>
          <Group ID="Segment[2]"><Property ID="TypeGrid240" Value="0"/>
            <Property ID="X" Value="1"/><Property ID="Y" Value="0"/><Property ID="IsMaster" Value="false"/></Group>
        </Group>"""
        layout = base_layout.replace(b"</Element>", segments + b"</Element>")
        layout_file.write_bytes(layout)
        selected = self.native_request("build_plan", **arguments, verifyLaunchPadLayout=True)["result"]
        grid = selected["buildPlan"]["manifest"]["launchPadRoute"]["layout"]["grid"]
        self.assertEqual(grid["offsetsFromMasterMm"], [[0, 0], [240, 0]])
        layout_file.write_bytes(layout.replace(b'ID="X" Value="1"', b'ID="X" Value="2"'))
        wrong_grid = self.native_request("build_plan", **arguments, verifyLaunchPadLayout=True)["result"]
        self.assertIsNone(wrong_grid["buildPlan"])
        self.assertEqual(wrong_grid["diagnostics"][-1]["code"], "launchpad_build_layout_unverified")
        self.assertIsNotNone(self.native_request("build_plan", **arguments)["result"]["buildPlan"])
        layout_file.write_bytes(base_layout)

        def stage_and_change(manifest, destination):
            stage_inputs(manifest, destination)
            export.write_bytes(raw + b"<!-- changed after planning -->")

        with (patch("br_automation_studio.native_build.stage_inputs", side_effect=stage_and_change),
              patch("br_automation_studio.native_build.run_build") as native):
            late = self.native_request("build_execute", **arguments, planSha256=plan["sha256"],
                                       jobDirectory="changed")["result"]
            native.assert_not_called()
        self.assertEqual(late["nativeBuild"]["status"], "not_dispatched")
        self.assertIn("missing or changed at launchpad/export.x6d", late["diagnostics"][-1]["message"])

    def test_mptraffic_read_set_is_part_of_the_native_plan_identity(self):
        _, catalog, enum = self.prepare_mptraffic_definition()
        plan = self.native_request("build_plan", verifyMpTrafficEnum=True)["result"]["buildPlan"]
        evidence = plan["manifest"]["mpTrafficDefinition"]
        self.assertEqual(evidence["state"], "matched")
        self.assertEqual(evidence["installed"]["codes"]["2"], "mpTRAFFIC_SH_ARRIVAL")
        self.assertEqual(plan, self.native_request("build_plan", verifyMpTrafficEnum=True)["result"]["buildPlan"])

        with patch("br_automation_studio.native_build.run_build") as worker:
            omitted = self.native_request("build_execute", planSha256=plan["sha256"], jobDirectory="omitted")
            self.put(catalog / "MpTraffic.typ", enum + " (* edits the planned file but preserves the enum *)")
            changed = self.native_request("build_execute", verifyMpTrafficEnum=True, planSha256=plan["sha256"],
                                          jobDirectory="changed")
            worker.assert_not_called()
        for outcome in (omitted, changed):
            self.assertEqual(outcome["status"], "issues")
            self.assertEqual(outcome["result"]["diagnostics"][-1]["code"], "build_plan_changed")
        self.assertFalse((self.root / "omitted").exists())
        self.assertFalse((self.root / "changed").exists())

    def test_mptraffic_installed_files_are_rehashed_after_staging(self):
        _, catalog, enum = self.prepare_mptraffic_definition()
        plan = self.native_request("build_plan", verifyMpTrafficEnum=True)["result"]["buildPlan"]

        def stage_and_change(manifest, destination):
            stage_inputs(manifest, destination)
            self.put(catalog / "MpTraffic.typ", enum + " (* change after staging *)")

        with (patch("br_automation_studio.native_build.stage_inputs", side_effect=stage_and_change),
              patch("br_automation_studio.native_build.run_build") as worker):
            outcome = self.native_request("build_execute", verifyMpTrafficEnum=True, planSha256=plan["sha256"],
                                          jobDirectory="staged-change")
            worker.assert_not_called()
        result = outcome["result"]
        self.assertEqual(result["nativeBuild"]["status"], "not_dispatched")
        self.assertIn("Installation evidence changed before dispatch", result["diagnostics"][-1]["message"])
        self.assertTrue(result["diagnostics"][-1]["message"].endswith("MpTraffic.typ"))

    def test_mptraffic_pinned_build_requires_the_library_binary_in_its_ruc(self):
        saved, _, _ = self.prepare_mptraffic_definition()
        plan = self.native_request("build_plan", verifyMpTrafficEnum=True)["result"]["buildPlan"]
        original = (saved / "SG4/IA32/MpTraffic.br").read_bytes()

        for case, payload, status in (("matched", original, "succeeded"),
                                      ("wrong", b"other binary", "artifact_failed"),
                                      ("absent", None, "artifact_failed")):
            with self.subTest(case=case):
                def worker(args, cwd, dispatch, log, timeout):
                    dispatch(45)
                    artifact = Path(args[args.index("-o") + 1]) / "ARsim/PC/RUCPackage/RUCPackage.zip"
                    artifact.parent.mkdir(parents=True)
                    with ZipFile(artifact, "w") as archive:
                        archive.writestr("FilesToTransfer/Data0/Example.br", b"synthetic module")
                        if payload is not None:
                            archive.writestr("FilesToTransfer/Data0/MpTraffic.br", payload)
                    log.write(b"Build: 0 error(s), 0 warning(s)\n")
                    return 0, False, "empty"

                with patch("br_automation_studio.native_build.run_build", side_effect=worker):
                    response = self.native_request("build_execute", verifyMpTrafficEnum=True, planSha256=plan["sha256"],
                                                   jobDirectory=case)
                job = response["result"]["nativeBuild"]
                self.assertEqual(job["status"], status)
                if case == "matched":
                    self.assertEqual(job["package"]["mpTrafficPayload"]["sha256"], sha256(original).hexdigest())
                    self.assertIn("Packaged MpTraffic", markdown(response))
                else:
                    self.assertIsNone(job["package"])
                    self.assertEqual(response["result"]["diagnostics"][-1]["code"], "ruc_verification_failed")

    def motion_payload_fixture(self):
        logical = self.project / "Logical"
        package = logical / "Package.pkg"
        package.write_bytes(package.read_bytes().replace(
            b"</Objects>", b'<Object Type="Package">Libraries</Object>'
            b'<Object Type="File">McDriveLog.br</Object></Objects>'))
        self.put(logical / "Libraries/Package.pkg",
                 '<Package><Objects><Object Type="Library">McBase</Object>'
                 '<Object Type="Library">MpBase</Object></Objects></Package>')
        self.put(self.project / "Physical/ARsim/PC/Cpu.sw",
                 '<SwConfiguration><Libraries>'
                 '<LibraryObject Name="McBase" Source="Libraries.McBase.lby"/>'
                 '<LibraryObject Name="MpBase" Source="Libraries.MpBase.lby"/>'
                 '</Libraries><Binaries><BinaryObject Name="McDriveLog" Source="McDriveLog.br"/>'
                 '</Binaries></SwConfiguration>')
        for name, version in (("McBase", "5.29.1"), ("MpBase", "5.24.1")):
            self.put(logical / f"Libraries/{name}/binary.lby", self.library(version))
        catalog = self.studio / PACKAGES / "mapp6D/2.2.0"
        system = catalog / "Modules/McAcp6DSys/V2.02.0/SG4/IA32/McAcp6DSys.br"
        payloads = {
            **{name: catalog / f"Library/{name}/V2.02.0/SG4/IA32/{name}.br" for name in ("McAcp6D", "MpTraffic")},
            **{name: logical / f"Libraries/{name}/SG4/IA32/{name}.br" for name in ("McBase", "MpBase")},
            "McAcp6DSys": system, "McDriveLog": logical / "McDriveLog.br",
        }
        for name, path in payloads.items():
            self.put(path, f"synthetic payload for {name}")
        return payloads

    def test_project_and_catalog_motion_libraries_must_agree(self):
        sources = self.motion_payload_fixture()
        registry = self.project / "Logical/Libraries/Package.pkg"
        registry.write_bytes(registry.read_bytes().replace(
            b"</Objects>", b'<Object Type="Library">McAcp6D</Object></Objects>'))
        folder = registry.parent / "McAcp6D"
        self.put(folder / "binary.lby", self.library("2.02.0"))
        payload = folder / "SG4/IA32/McAcp6D.br"
        payload.parent.mkdir(parents=True)
        shutil.copyfile(sources["McAcp6D"], payload)
        response = self.native_request("build_plan", verifyMotionPayloads=True)
        motion = response["result"]["buildPlan"]["manifest"]["motionPayloads"]
        pin, = (pin for pin in motion["pins"] if pin["name"] == "McAcp6D")
        catalog_path = sources["McAcp6D"].relative_to(self.studio).as_posix()
        self.assertEqual(pin["matchingCatalogPath"], catalog_path)
        self.assertIn({"path": catalog_path, "sha256": pin["sha256"]}, motion["studioSnapshot"]["files"])
        self.put(payload, "a different library with the same descriptor version")
        rejected = self.native_request("build_plan", verifyMotionPayloads=True)["result"]
        self.assertIsNone(rejected["buildPlan"])
        self.assertEqual(rejected["diagnostics"][-1]["code"], "motion_payloads_unverified")
        self.assertIn("differ for McAcp6D", rejected["diagnostics"][-1]["message"])

    def declaration_fixture(self):
        paths = self.motion_payload_fixture()
        catalog = {name: paths[name].parents[2] for name in ("McAcp6D", "MpTraffic")}
        for name, folder in catalog.items():
            files = f'<Files><File>{name}.fun</File><File>{name}.typ</File><File>{name}.var</File><File/></Files>'
            self.put(folder / "binary.lby", self.library("2.02.0", "McBase").replace("<Dependencies>", files + "<Dependencies>"))
            for suffix in ("fun", "typ", "var"):
                self.put(folder / f"{name}.{suffix}", f"synthetic declaration {name}.{suffix}")
        registry = self.project / "Logical/Libraries/Package.pkg"
        registry.write_bytes(registry.read_bytes().replace(
            b"</Objects>", b'<Object Type="Library">McAcp6D</Object></Objects>'))
        saved = registry.parent / "McAcp6D"
        objects = ("<Objects>" + "".join(f'<Object Type="File">McAcp6D.{suffix}</Object>'
                                         for suffix in ("fun", "typ", "var")) + "</Objects>")
        self.put(saved / "binary.lby", self.library("2.02.0").replace("</Library>", objects + "</Library>"))
        for suffix in ("fun", "typ", "var"):
            shutil.copyfile(catalog["McAcp6D"] / f"McAcp6D.{suffix}", saved / f"McAcp6D.{suffix}")
        return saved, catalog

    def test_motion_declarations_verify_both_descriptor_forms_and_detect_drift(self):
        saved, _ = self.declaration_fixture()
        result = self.inspect(verifyMotionDeclarations=True)["result"]
        declarations = result["motionDeclarations"]
        self.assertEqual(declarations["state"], "verified")
        core, traffic = declarations["libraries"]
        self.assertEqual((core["state"], traffic["state"]), ("matched", "catalog_only"))
        self.assertEqual([item["state"] for item in core["files"]], ["matched"] * 3)

        self.put(saved / "McAcp6D.fun", "same library version, other function declaration")
        descriptor = saved / "binary.lby"
        descriptor.write_bytes(descriptor.read_bytes().replace(b'<Object Type="File">McAcp6D.var</Object>', b""))
        changed = self.native_request("build_plan", verifyMotionDeclarations=True)["result"]
        self.assertIsNone(changed["buildPlan"])
        core = changed["motionDeclarations"]["libraries"][0]
        self.assertEqual(core["state"], "issues")
        self.assertEqual({row["name"]: row["state"] for row in core["files"]},
                         {"mcacp6d.fun": "different_bytes", "mcacp6d.typ": "matched",
                          "mcacp6d.var": "different_membership"})

    def test_extracts_selected_function_block_pins_with_source_lines(self):
        saved, catalog = self.declaration_fixture()
        declaration = (
            "(* An example containing ' and an IEC comment (* nested *)\n"
            "FUNCTION_BLOCK Phantom\nEND_FUNCTION_BLOCK *)\n"
            "FUNCTION_BLOCK ExampleStatus\n"
            "VAR_INPUT\n"
            "    Enabled, Hold : BOOL;\n"
            "    Label : STRING[20] := 'text;(*literal*)';\n"
            "END_VAR\n"
            "VAR_IN_OUT\n"
            "    Target : REFERENCE TO DeviceType;\n"
            "END_VAR\n"
            "VAR_OUTPUT\n"
            "    Total : ARRAY [0..4] OF UINT;\n"
            "END_VAR\n"
            "VAR\n"
            "    Internal : DINT;\n"
            "END_VAR\n"
            "END_FUNCTION_BLOCK\n"
        )
        self.put(saved / "McAcp6D.fun", declaration)
        self.put(catalog["McAcp6D"] / "McAcp6D.fun", declaration)
        response = self.native_request("motion_interface_review", blocks=["examplestatus", "Phantom"])
        result = response["result"]["motionInterfaceReview"]
        example, phantom = result["blocks"]
        self.assertEqual(result["state"], "issues")
        self.assertEqual(example["name"], "ExampleStatus")
        self.assertEqual(example["line"], 4)
        self.assertEqual(example["source"]["origin"], "project")
        self.assertEqual(example["pins"], [
            {"name": "Enabled", "direction": "input", "type": "BOOL", "line": 6},
            {"name": "Hold", "direction": "input", "type": "BOOL", "line": 6},
            {"name": "Label", "direction": "input", "type": "STRING[20]", "line": 7},
            {"name": "Target", "direction": "in_out", "type": "REFERENCE TO DeviceType", "line": 10},
            {"name": "Total", "direction": "output", "type": "ARRAY [0..4] OF UINT", "line": 13},
        ])
        self.assertEqual(phantom["state"], "unverified")
        self.assertIn("| Target | in_out | REFERENCE TO DeviceType | 10 |", markdown(response))

    def test_motion_field_lookup_traces_structs_and_distinguishes_missing_fields(self):
        saved, catalog = self.declaration_fixture()
        formals = ("FUNCTION_BLOCK ExampleStatus\nVAR_OUTPUT\nInfo : PublicStatus;\n"
                   "Scalar : INT;\nEND_VAR\nEND_FUNCTION_BLOCK\n")
        types = ("TYPE\nPublicStatus : STRUCT\nBus : CatalogBus;\n"
                 "END_STRUCT;\nEND_TYPE\n")
        for folder in (saved, catalog["McAcp6D"]):
            self.put(folder / "McAcp6D.fun", formals)
            self.put(folder / "McAcp6D.typ", types)
        self.put(catalog["MpTraffic"] / "MpTraffic.typ",
                 "TYPE\nCatalogBus : STRUCT\nCount : UINT;\nEND_STRUCT;\nEND_TYPE\n")

        paths = ["ExampleStatus.Info.Bus.Count", "ExampleStatus.Info.CommunicationReady", "ExampleStatus.Scalar.Value"]
        response = self.native_request("motion_interface_review", blocks=["ExampleStatus"], fieldPaths=paths)
        report = response["result"]
        readback = report["motionInterfaceReview"]["fields"]
        verified, missing, unverified = readback
        self.assertEqual([row["state"] for row in readback], ["verified", "missing", "unverified"])
        self.assertEqual(verified["type"], "UINT")
        self.assertEqual(verified["line"], 3)
        self.assertEqual([step["owner"] for step in verified["trace"]], ["ExampleStatus", "PublicStatus", "CatalogBus"])
        self.assertEqual([step["source"]["origin"] for step in verified["trace"]], ["project", "project", "catalog"])
        self.assertEqual(missing["owner"], "PublicStatus")
        self.assertEqual(missing["line"], 2)
        self.assertEqual([item["code"] for item in report["diagnostics"][-2:]],
                         ["motion_field_missing", "motion_field_unverified"])
        self.assertIn("ExampleStatus.Info.Bus.Count | verified | UINT | CatalogBus", markdown(response))
        with self.assertRaisesRegex(InvalidRequest, "selected block"):
            self.native_request("motion_interface_review", blocks=["ExampleStatus"],
                                fieldPaths=["Other.Info.Bus.Count"])

    def test_motion_enum_lookup_preserves_explicit_values_and_rejects_unresolved_codes(self):
        _, catalog = self.declaration_fixture()
        self.put(catalog["MpTraffic"] / "MpTraffic.typ",
                 "(* HiddenEnum : (Phantom := 99); *)\n"
                 "TYPE\n"
                 "ExampleState : (Disabled := -2,\n"
                 "                Running := 5, (* gap preserved *)\n"
                 "                Stopped := +10);\n"
                 "ImplicitState : (Idle, Ready := 2);\n"
                 "RepeatedCode : (First := 1, Second := 1);\n"
                 "END_TYPE\n")
        names = ["examplestate", "ImplicitState", "RepeatedCode", "HiddenEnum"]
        response = self.native_request("motion_interface_review", enumTypes=names)
        report = response["result"]
        review = report["motionInterfaceReview"]
        self.assertEqual(review["blocks"], [])
        self.assertEqual(review["state"], "issues")
        chosen, *unresolved = review["enums"]
        self.assertEqual(chosen["name"], "ExampleState")
        self.assertEqual(chosen["state"], "verified")
        self.assertEqual(chosen["source"]["origin"], "catalog")
        self.assertEqual(chosen["members"], [
            {"name": "Disabled", "value": -2, "line": 3},
            {"name": "Running", "value": 5, "line": 4},
            {"name": "Stopped", "value": 10, "line": 5},
        ])
        self.assertEqual([row["state"] for row in unresolved], ["unverified"] * 3)
        self.assertIn("explicit decimal", report["diagnostics"][-3]["message"])
        self.assertIn("Duplicate enum", report["diagnostics"][-2]["message"])
        self.assertIn("| Running | 5 | 4 |", markdown(response))
        with self.assertRaisesRegex(InvalidRequest, "distinct IEC names"):
            self.native_request("motion_interface_review", enumTypes=["ExampleState", "examplestate"])

        self.put(catalog["MpTraffic"] / "MpTraffic.typ", "TYPE\nExampleState : (Ready := 2);\n")
        response = self.native_request("motion_interface_review", enumTypes=["ExampleState"])
        review = response["result"]["motionInterfaceReview"]
        self.assertEqual(review["state"], "unverified")
        self.assertEqual(review["enums"], [{"name": "ExampleState", "state": "unverified"}])

    def test_function_block_review_rejects_ambiguous_and_invalid_inputs(self):
        _, catalog = self.declaration_fixture()
        self.put(catalog["MpTraffic"] / "MpTraffic.fun",
                 "FUNCTION_BLOCK ExampleMonitor\nVAR_INPUT\nEnable : BOOL;\nEND_VAR\nEND_FUNCTION_BLOCK\n"
                 "FUNCTION_BLOCK examplemonitor\nVAR_INPUT\nEnable : BOOL;\nEND_VAR\nEND_FUNCTION_BLOCK\n")
        result = self.native_request("motion_interface_review", blocks=["ExampleMonitor"])["result"]
        self.assertEqual(result["motionInterfaceReview"]["state"], "issues")
        self.assertIn("found 2", result["diagnostics"][-1]["message"])
        for blocks in ([], "ExampleMonitor", ["../unsafe"], ["Same", "same"], [False]):
            with self.subTest(blocks=blocks), self.assertRaisesRegex(InvalidRequest, "blocks"):
                self.native_request("motion_interface_review", blocks=blocks)

    def test_motion_catalog_declaration_drift_after_staging_prevents_dispatch(self):
        _, catalog = self.declaration_fixture()
        plan = self.native_request("build_plan", verifyMotionDeclarations=True)["result"]["buildPlan"]

        def stage_and_change(manifest, destination):
            stage_inputs(manifest, destination)
            self.put(catalog["MpTraffic"] / "MpTraffic.typ", "changed catalog declaration after staging")

        with (patch("br_automation_studio.native_build.stage_inputs", side_effect=stage_and_change),
              patch("br_automation_studio.native_build.run_build") as worker):
            outcome = self.native_request("build_execute", verifyMotionDeclarations=True, planSha256=plan["sha256"],
                                          jobDirectory="changed-declaration")
            worker.assert_not_called()
        result = outcome["result"]
        self.assertEqual(result["nativeBuild"]["status"], "not_dispatched")
        self.assertIn("Installation evidence changed before dispatch", result["diagnostics"][-1]["message"])
        self.assertTrue(result["diagnostics"][-1]["message"].endswith("MpTraffic.typ"))

    def test_motion_catalog_binary_is_checked_again_after_staging(self):
        sources = self.motion_payload_fixture()
        plan = self.native_request("build_plan", verifyMotionPayloads=True)["result"]["buildPlan"]

        def stage_and_change(manifest, destination):
            stage_inputs(manifest, destination)
            self.put(sources["McAcp6DSys"], "changed version of the same file name")

        with (patch("br_automation_studio.native_build.stage_inputs", side_effect=stage_and_change),
              patch("br_automation_studio.native_build.run_build") as worker):
            outcome = self.native_request("build_execute", verifyMotionPayloads=True, planSha256=plan["sha256"],
                                          jobDirectory="changed-catalog")
            worker.assert_not_called()
        result = outcome["result"]
        self.assertEqual(result["nativeBuild"]["status"], "not_dispatched")
        self.assertIn("Installation evidence changed before dispatch", result["diagnostics"][-1]["message"])
        self.assertTrue(result["diagnostics"][-1]["message"].endswith("McAcp6DSys.br"))

    def test_motion_pin_requires_all_six_exact_ruc_members(self):
        sources = self.motion_payload_fixture()
        payloads = {name: path.read_bytes() for name, path in sources.items()}
        plan = self.native_request("build_plan", verifyMotionPayloads=True)["result"]["buildPlan"]
        pins = {row["name"]: row for row in plan["manifest"]["motionPayloads"]["pins"]}
        self.assertEqual(pins["MpTraffic"]["origin"], "catalog")
        self.assertEqual(pins["McDriveLog"]["origin"], "project")

        for case in ("matched", "changed", "absent", "duplicate"):
            with self.subTest(case=case):
                def worker(args, cwd, dispatch, log, timeout):
                    dispatch(45)
                    artifact = Path(args[args.index("-o") + 1]) / "ARsim/PC/RUCPackage/RUCPackage.zip"
                    artifact.parent.mkdir(parents=True)
                    with ZipFile(artifact, "w") as archive:
                        for name, payload in payloads.items():
                            if name == "McBase" and case == "absent":
                                continue
                            if name == "McBase" and case == "changed":
                                payload = b"wrong payload, same module name"
                            archive.writestr(f"FilesToTransfer/Data0/{name}.br", payload)
                        if case == "duplicate":
                            archive.writestr("FilesToTransfer/Data0/MCBASE.br", payloads["McBase"])
                    log.write(b"Build: 0 error(s), 0 warning(s)\n")
                    return 0, False, "empty"

                with patch("br_automation_studio.native_build.run_build", side_effect=worker):
                    outcome = self.native_request("build_execute", verifyMotionPayloads=True, planSha256=plan["sha256"],
                                                  jobDirectory=case)
                result = outcome["result"]
                job = result["nativeBuild"]
                if case == "matched":
                    self.assertEqual(job["status"], "succeeded")
                    self.assertEqual({row["name"]: row["sha256"] for row in job["package"]["motionPayloads"]},
                                     {name: sha256(data).hexdigest() for name, data in payloads.items()})
                    self.assertIn("Verified motion payloads 6", markdown(outcome))
                else:
                    self.assertEqual(job["status"], "artifact_failed")
                    self.assertIsNone(job["package"])
                    self.assertEqual(result["diagnostics"][-1]["code"], "ruc_verification_failed")
                    self.assertIn("McBase", result["diagnostics"][-1]["message"])

    def test_native_build_uses_checked_drive_alias_at_launch(self):
        self.local_core("5.29.1")
        plan = self.native_request("build_plan")["result"]["buildPlan"]
        for valid in (True, False):
            with self.subTest(valid=valid):
                physical = self.root / ("alias-ok" if valid else "alias-moved")
                drive = "W:" if physical.drive.casefold() != "w:" else "Z:"
                spelling = PureWindowsPath(drive + "/job")
                requested = MagicMock()
                requested.drive = spelling.drive
                requested.absolute.return_value = requested
                requested.resolve.return_value = physical
                requested.samefile.return_value = valid
                requested.__truediv__.side_effect = lambda segment: spelling / segment

                def worker(args, cwd, dispatch, log, timeout):
                    self.assertEqual(cwd, spelling / "project")
                    self.assertEqual(args[1], str(spelling / "project/Loop.apj"))
                    self.assertEqual(args[args.index("-o") + 1], str(spelling / "binary"))
                    self.assertEqual(args[args.index("-t") + 1], str(spelling / "temporary"))
                    dispatch(42)
                    archive = physical / "binary/ARsim/PC/RUCPackage/RUCPackage.zip"
                    archive.parent.mkdir(parents=True)
                    with ZipFile(archive, "w") as package:
                        package.writestr("FilesToTransfer/Data0/Test.br", "native package placeholder")
                    log.write(b"Build: 0 error(s), 0 warning(s)\r\n")
                    return 0, False, "empty"

                with patch("br_automation_studio.native_build.run_build", side_effect=worker) as launch:
                    result = execute_build(self.project / "Loop.apj", self.studio, None, None, None,
                                           plan["sha256"], requested)
                job = result["nativeBuild"]
                requested.samefile.assert_called_once_with(physical)
                self.assertEqual(job["directory"], str(physical))
                if valid:
                    launch.assert_called_once()
                    self.assertEqual(job["status"], "succeeded")
                else:
                    launch.assert_not_called()
                    self.assertEqual(job["status"], "not_dispatched")

    def test_timeout_is_unknown_with_receipt(self):
        self.local_core("5.29.1")
        plan = self.native_request("build_plan")["result"]["buildPlan"]

        def worker(args, project, dispatch, log, timeout):
            dispatch(43)
            log.write(b"Analyzing project...\n")
            return 1, True, "empty"

        with patch("br_automation_studio.native_build.run_build", side_effect=worker):
            response = self.native_request("build_execute", planSha256=plan["sha256"], jobDirectory="job2")
        self.assertEqual(response["status"], "issues")
        job = json.loads((self.root / "job2/job.json").read_bytes())
        self.assertEqual(job["status"], "unknown")
        self.assertIsNone(job["package"])
        self.assertTrue(job["timedOut"])

    def test_native_clean_log_still_requires_a_valid_ruc(self):
        self.local_core("5.29.1")
        plan = self.native_request("build_plan")["result"]["buildPlan"]

        def worker(args, project, dispatch, log, timeout):
            dispatch(44)
            log.write(b"Build: 0 error(s), 0 warning(s)\n")
            return 0, False, "empty"

        with patch("br_automation_studio.native_build.run_build", side_effect=worker):
            response = self.native_request("build_execute", planSha256=plan["sha256"], jobDirectory="job3")
        self.assertEqual(response["status"], "issues")
        self.assertEqual(response["result"]["nativeBuild"]["status"], "artifact_failed")

    def test_native_job_directory_cannot_be_inside_the_project(self):
        self.local_core("5.29.1")
        plan = self.native_request("build_plan")["result"]["buildPlan"]
        with patch("br_automation_studio.native_build.run_build") as worker:
            response = self.native_request("build_execute", planSha256=plan["sha256"],
                                           jobDirectory="Loop/subjob")
            worker.assert_not_called()
        self.assertEqual(response["status"], "issues")
        self.assertFalse((self.project / "subjob").exists())

    def prepare_simulation(self, selector="2.7.0", catalog_selector=None, internal=None):
        if catalog_selector is None:
            catalog_selector = selector
        if internal is None:
            internal = f"{catalog_selector}.10"
        component = "2.07.0"
        apj = self.project / "Loop.apj"
        data = apj.read_text(encoding="utf-8")
        data = data.replace('mapp6D Version="2.2.0"', f'mapp6D Version="{selector}"').replace("2.02.0", component)
        data = data.replace("</TechnologyPackages>", '<mappMotion Version="5.29.1" /></TechnologyPackages>')
        apj.write_text(data, encoding="utf-8")
        self.local_core("5.29.1")
        self.manifest("mappMotion", "5.29.1", "5.29.1.2", "", "4.9")
        self.manifest("mapp6D", catalog_selector, internal,
                      self.six_d_components().replace("2.02", "2.07"), "4.9")
        package = self.studio / PACKAGES / "mapp6D" / catalog_selector
        for library in ("McAcp6D", "MpTraffic"):
            self.put(package / "Library" / library / f"V{component}/binary.lby", self.library(component, "McBase"))
        self.put(package / f"Modules/McAcp6DSys/V{component}/SG4/IA32/McAcp6DSys.br", "synthetic payload")
        export = self.root / "Export.x6d"
        export.write_bytes(b"synthetic artifact bytes")
        return export

    def simulation(self, **overrides):
        arguments = {"project": "Loop/Loop.apj", "studioRoot": "Install/AS412",
                     "targetMapp6D": "2.7", "launchPadExport": "Export.x6d", **overrides}
        return execute({"schemaVersion": 1, "workspace": "preflight",
                        "operation": "simulation_preflight", "arguments": arguments}, self.root)

    @patch("br_automation_studio.simulation_preflight.installed_product")
    @patch("br_automation_studio.simulation_preflight.build_preflight", side_effect=AssertionError("Project check"))
    def test_simulation_environment_checks_workstation_without_a_project(self, project_check, msi):
        request = {"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
                   "arguments": {"studioRoot": "Install/AS412", "targetMapp6D": "2.7"}}
        msi.return_value = {"stateCode": -1, "version": None}
        blocked = execute(request, self.root)
        report = blocked["result"]["simulationEnvironment"]
        self.assertEqual(blocked["status"], "issues")
        self.assertEqual(report["state"], "blocked")
        self.assertEqual(report["catalogSelectors"], {"mapp6D": ["2.2.0"], "mappMotion": [], "mappView": ["5.24.5"]})
        self.assertEqual(report["installedTargetCatalog"], [])
        self.assertEqual(report["simulatorInstallation"]["state"], "unknown_product")
        self.assertIn("mappMotion selectors · none found", markdown(blocked))

        self.prepare_simulation()
        msi.return_value = {"stateCode": 5, "version": "1.25.53"}
        good = execute(request, self.root)
        report = good["result"]["simulationEnvironment"]
        self.assertEqual(good["status"], "complete", good["result"]["diagnostics"])
        self.assertEqual(report["state"], "inputs_present")
        self.assertEqual(report["studioVersion"], "4.12.10.39")
        self.assertTrue(report["installedTargetCatalog"][0]["verified"])
        self.assertEqual(report["companionCatalog"]["mappMotion"][0]["internalVersion"], "5.29.1.2")
        self.assertTrue(report["simulatorInstallation"]["matched"])
        self.assertIn("Expected Planar Motor Simulation Tool 117.25.53", markdown(good))
        project_check.assert_not_called()

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_environment_checks_proposed_package_selectors_together(self, msi):
        self.prepare_simulation()
        self.manifest("mapp6D", "2.7.0", "2.7.0.10",
                      group("DependencyMotion", VersionType="mappMotion", FromVersion="5.29.1")
                      + group("DependencyRuntime", VersionType="AutomationRuntime", FromVersion="K4.93"), "4.9")
        self.manifest("mappView", "5.24.5", "5.24.5.104",
                      group("LockoutMotion", VersionType="mappMotion", ToVersion="5.29.1"), "4.9")
        self.manifest("mappMotion", "5.30.0", "5.30.0.9", "", "4.12")
        args = {"studioRoot": "Install/AS412", "targetMapp6D": "2.7",
                "mapp6DSelector": "2.7.0", "mappViewSelector": "5.24.5", "mappMotionSelector": "5.30.0"}
        request = {"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
                   "arguments": args}

        good = execute(request, self.root)
        report = good["result"]["simulationEnvironment"]
        selected = report["packageSelection"]
        self.assertEqual(report["state"], "inputs_present", good["result"]["diagnostics"])
        self.assertEqual(selected["state"], "inputs_present")
        self.assertEqual(selected["packages"]["mappMotion"]["internalVersion"], "5.30.0.9")
        rules = {(row["package"], row["id"]): row for row in selected["constraints"]}
        self.assertEqual(rules["mappMotion", "Dependency1"]["selectedVersion"], "4.12.10.39")
        self.assertEqual(rules["mapp6D", "DependencyRuntime"]["state"], "deferred")
        view = rules["mappView", "LockoutMotion"]
        self.assertEqual((view["selectedVersion"], view["state"]), ("5.30.0", "matched"))
        self.assertIn(view["manifest"], {row["path"] for row in report["targetCatalogSnapshot"]["files"]})
        self.assertIn("mappView LockoutMotion · mappMotion any to 5.29.1 · selected 5.30.0 · matched", markdown(good))

        # Both selectors are installed. Only the newer one satisfies mapp View.
        args["mappMotionSelector"] = "5.29.1"
        result = execute(request, self.root)["result"]
        selection = result["simulationEnvironment"]["packageSelection"]
        self.assertEqual(selection["state"], "blocked")
        issue, = result["diagnostics"]
        self.assertEqual((issue["code"], issue["path"]), ("package_lockout", view["manifest"]))

        args["mappMotionSelector"] = "5.31.0"
        result = execute(request, self.root)["result"]
        selection = result["simulationEnvironment"]["packageSelection"]
        self.assertEqual(selection["state"], "blocked")
        self.assertFalse(selection["packages"]["mappMotion"]["verified"])
        self.assertEqual(result["diagnostics"][0]["code"], "simulation_selector_unavailable")

        del args["mappMotionSelector"]
        with self.assertRaisesRegex(InvalidRequest, "Supply all three numeric package selectors"):
            execute(request, self.root)

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_staged_manifest_handoff_checks_installed_bytes_and_gates_saved_review(self, msi):
        self.prepare_simulation()
        paths = {name: self.studio / PACKAGES / name / selector / "ApplicationSettings/TP.cfg"
                 for name, selector in (("mapp6D", "2.7.0"), ("mappMotion", "5.29.1"), ("mappView", "5.24.5"))}
        arguments = {"targetMapp6D": "2.7", "studioVersion": "4.12.10.39", "runtimeVersion": "J4.93"}
        for name, manifest in paths.items():
            staged = self.root / "staged" / name / "TP.cfg"
            staged.parent.mkdir(parents=True)
            shutil.copyfile(manifest, staged)
            arguments[f"{name}Manifest"] = str(staged.relative_to(self.root))
        staged_report = self.root / "manifest-review.json"
        staged_response = execute({"schemaVersion": 1, "workspace": "preflight",
                                   "operation": "simulation_manifest_review", "arguments": arguments}, self.root)
        self.assertEqual(staged_response["status"], "complete")
        self.put(staged_report, json.dumps(staged_response))
        workstation_arguments = {"studioRoot": "Install/AS412", "targetMapp6D": "2.7",
                                 "manifestReport": staged_report.name}
        workstation_request = {"schemaVersion": 1, "workspace": "preflight",
                               "operation": "simulation_environment", "arguments": workstation_arguments}
        workstation_report = self.root / "workstation.json"

        matched = execute(workstation_request, self.root)
        selection = matched["result"]["simulationEnvironment"]["packageSelection"]
        handoff = selection["stagedManifestReview"]
        self.assertEqual(matched["status"], "complete", matched["result"]["diagnostics"])
        self.assertEqual(handoff["state"], "matched")
        self.assertEqual(handoff["receipt"]["sha256"], sha256(staged_report.read_bytes()).hexdigest())
        self.assertEqual({name for name, row in handoff["packages"].items() if row["matched"]}, set(paths))
        self.assertIn("### Staged manifest comparison", markdown(matched))
        self.assertEqual(handoff["reviewedRuntimeVersion"], "J4.93")
        self.put(workstation_report, json.dumps(matched))
        preflight = self.simulation(environmentReport=workstation_report.name)
        self.assertEqual(preflight["status"], "complete")
        self.assertIn("Reviewed AR J4.93 · selected CPU AR J4.93", markdown(preflight))
        plan = self.native_request("build_plan", environmentReport=workstation_report.name)["result"]["buildPlan"]
        self.assertEqual(plan["manifest"]["environmentReview"]["reviewedRuntimeVersion"], "J4.93")

        self.put(self.runtime / "J0494/SG4/Config.xml", "<Configuration />")
        cpu = self.project / "Physical/ARsim/PC/Cpu.pkg"
        original_cpu = cpu.read_bytes()
        self.assertEqual(original_cpu.count(b"J4.93"), 1)
        cpu.write_bytes(original_cpu.replace(b"J4.93", b"J4.94"))
        self.assertEqual(self.simulation()["status"], "complete")
        wrong_runtime = self.simulation(environmentReport=workstation_report.name)["result"]
        review = wrong_runtime["simulationPreflight"]["environmentReview"]
        self.assertEqual((review["state"], review["reviewedRuntimeVersion"], review["observedRuntimeVersion"]),
                         ("mismatched", "J4.93", "J4.94"))
        self.assertTrue(all(row["matched"] for row in review["packages"].values()))
        with patch("br_automation_studio.native_build.run_build") as worker:
            rejected = self.native_request("build_execute", environmentReport=workstation_report.name,
                                           planSha256=plan["sha256"], jobDirectory="different-runtime")
            worker.assert_not_called()
        self.assertEqual(rejected["status"], "issues")
        self.assertIn("simulation_environment_runtime_mismatch", [row["code"] for row in rejected["result"]["diagnostics"]])
        self.assertFalse((self.root / "different-runtime").exists())

        handoff.pop("reviewedRuntimeVersion")
        self.put(workstation_report, json.dumps(matched))
        legacy = self.simulation(environmentReport=workstation_report.name)["result"]
        self.assertEqual(legacy["simulationPreflight"]["environmentReview"]["state"], "matched")
        cpu.write_bytes(original_cpu)

        motion = paths["mappMotion"]
        motion.write_bytes(motion.read_bytes() + b"\n")
        mismatched = execute(workstation_request, self.root)
        selection = mismatched["result"]["simulationEnvironment"]["packageSelection"]
        self.assertEqual(selection["state"], "blocked")
        self.assertTrue(selection["packages"]["mappMotion"]["verified"])
        handoff = selection["stagedManifestReview"]
        self.assertEqual(handoff["state"], "mismatched")
        self.assertEqual([name for name, row in handoff["packages"].items() if not row["matched"]], ["mappMotion"])
        self.put(workstation_report, json.dumps(mismatched))
        review = self.simulation(environmentReport=workstation_report.name)["result"]["simulationPreflight"]
        self.assertEqual(review["environmentReview"]["state"], "unverified")

        staged_response["result"]["simulationManifestReview"]["targetMapp6D"] = "2.4"
        self.put(staged_report, json.dumps(staged_response))
        wrong_family = execute(workstation_request, self.root)
        self.assertEqual(wrong_family["status"], "issues")
        self.assertEqual(wrong_family["result"]["diagnostics"][0]["code"], "simulation_manifest_report_unverified")

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_runtime_catalog_handoff_matches_bytes_across_roots(self, msi):
        self.prepare_simulation()
        manifests = {f"{name}Manifest": str(self.studio / PACKAGES / name / selector / "ApplicationSettings/TP.cfg")
                     for name, selector in (("mapp6D", "2.7.0"), ("mappMotion", "5.29.1"), ("mappView", "5.24.5"))}
        staged = execute({"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_manifest_review",
                          "arguments": {"targetMapp6D": "2.7", "studioVersion": "4.12.10.39",
                                        "runtimeVersion": "J4.93", **manifests}}, self.root)
        self.put(self.root / "staged.json", json.dumps(staged))
        clone = self.root / "reviewed-runtime"
        shutil.copytree(self.runtime, clone)
        request = {"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
                   "arguments": {"studioRoot": "Install/AS412", "targetMapp6D": "2.7",
                                 "manifestReport": "staged.json", "runtimeRoot": clone.name}}
        environment = execute(request, self.root)
        self.assertEqual(environment["status"], "complete", environment["result"]["diagnostics"])
        selection = environment["result"]["simulationEnvironment"]["packageSelection"]
        catalog = selection["stagedManifestReview"]["runtimeCatalog"]
        config = self.runtime / "J0493/SG4/Config.xml"
        self.assertEqual((catalog["state"], catalog["sha256"]), ("verified", sha256(config.read_bytes()).hexdigest()))
        self.put(self.root / "workstation.json", json.dumps(environment))

        accepted = self.native_request("build_plan", environmentReport="workstation.json")
        plan = accepted["result"]["buildPlan"]["manifest"]
        comparison = plan["environmentReview"]["runtimeCatalog"]
        self.assertTrue(comparison["matched"])
        self.assertNotEqual(comparison["reviewed"]["root"], comparison["observed"]["root"])

        config.write_bytes(config.read_bytes() + b"\n")
        self.assertEqual(self.simulation()["status"], "complete")
        preflight = self.simulation(environmentReport="workstation.json")
        review = preflight["result"]["simulationPreflight"]["environmentReview"]
        self.assertEqual(review["observedRuntimeVersion"], "J4.93")
        self.assertFalse(review["runtimeCatalog"]["matched"])
        self.assertIn("Runtime catalog match False", markdown(preflight))
        refused = self.native_request("build_plan", environmentReport="workstation.json")["result"]
        self.assertIsNone(refused["buildPlan"])
        self.assertIn("simulation_environment_runtime_catalog_mismatch", [row["code"] for row in refused["diagnostics"]])

        request["arguments"]["runtimeRoot"] = "missing-runtime"
        missing = execute(request, self.root)["result"]["simulationEnvironment"]["packageSelection"]
        self.assertEqual(missing["state"], "blocked")
        self.assertEqual(missing["stagedManifestReview"]["runtimeCatalog"]["state"], "unverified")

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_simulation_checks_exact_catalog_and_fingerprints_export(self, msi):
        export = self.prepare_simulation()
        response = self.simulation()
        result = response["result"]
        evidence = result["simulationPreflight"]
        self.assertEqual(response["status"], "complete", result["diagnostics"])
        self.assertEqual(evidence["state"], "inputs_present")
        self.assertEqual(evidence["installedTargetCatalog"][0]["internalVersion"], "2.7.0.10")
        self.assertTrue(evidence["installedTargetCatalog"][0]["verified"])
        self.assertEqual(evidence["launchPadExport"]["sha256"], sha256(export.read_bytes()).hexdigest())
        msi.assert_called_once_with(evidence["reference"]["productCode"])
        self.assertIn("Expected Planar Motor Simulation Tool 117.25.53", markdown(response))

    @patch("br_automation_studio.simulation_preflight.installed_product")
    def test_saved_simulation_checks_workstation_selection_and_manifest_hashes(self, msi):
        self.prepare_simulation()
        msi.return_value = {"stateCode": -1, "version": None}
        request = {
            "schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
            "arguments": {"studioRoot": "Install/AS412", "targetMapp6D": "2.7", "mapp6DSelector": "2.7.0",
                          "mappMotionSelector": "5.29.1", "mappViewSelector": "5.24.5"},
        }
        workstation = execute(request, self.root)
        self.assertEqual(workstation["status"], "issues")
        self.assertEqual(workstation["result"]["simulationEnvironment"]["packageSelection"]["state"], "inputs_present")
        receipt = self.root / "workstation.json"
        self.put(receipt, json.dumps(workstation))
        msi.return_value = {"stateCode": 5, "version": "1.25.53"}

        matched = self.simulation(environmentReport=receipt.name)
        evidence = matched["result"]["simulationPreflight"]
        review = evidence["environmentReview"]
        self.assertEqual(evidence["state"], "inputs_present", matched["result"]["diagnostics"])
        self.assertEqual(review["state"], "matched")
        self.assertEqual(review["receipt"]["sha256"], sha256(receipt.read_bytes()).hexdigest())
        self.assertEqual(review["reviewedStudioVersion"], review["observedStudioVersion"])
        self.assertEqual(len(review["packages"]), 3)
        self.assertTrue(all(row["reviewed"] == row["observed"] and row["matched"] for row in review["packages"].values()))
        self.assertIn("### Workstation package review", markdown(matched))

        with patch("br_automation_studio.preflight.product_version", return_value="AS4.12.11.39"):
            newer = self.simulation(environmentReport=receipt.name)["result"]
        self.assertEqual(newer["simulationPreflight"]["environmentReview"]["state"], "mismatched")
        self.assertIn("simulation_environment_studio_mismatch", [row["code"] for row in newer["diagnostics"]])

        manifest = self.studio / PACKAGES / "mappMotion/5.29.1/ApplicationSettings/TP.cfg"
        old = manifest.read_bytes()
        manifest.write_bytes(old + b"\n")
        changed = self.simulation(environmentReport=receipt.name)["result"]
        self.assertEqual(changed["simulationPreflight"]["state"], "blocked")
        motion = changed["simulationPreflight"]["environmentReview"]["packages"]["mappMotion"]
        self.assertFalse(motion["matched"])
        self.assertEqual(motion["reviewed"]["selector"], motion["observed"]["selector"])
        self.assertNotEqual(motion["reviewed"]["sha256"], motion["observed"]["sha256"])
        self.assertEqual([row["code"] for row in changed["diagnostics"]], ["simulation_environment_package_mismatch"])
        manifest.write_bytes(old)

        apj = self.project / "Loop.apj"
        apj.write_bytes(apj.read_bytes().replace(b'mappMotion Version="5.29.1"', b'mappMotion Version="5.30.0"'))
        self.manifest("mappMotion", "5.30.0", "5.30.0.1", "", "4.9")
        switched = self.simulation(environmentReport=receipt.name)["result"]
        motion = switched["simulationPreflight"]["environmentReview"]["packages"]["mappMotion"]
        self.assertEqual((motion["reviewed"]["selector"], motion["observed"]["selector"]), ("5.29.1", "5.30.0"))
        self.assertFalse(motion["matched"])

        workstation["result"]["simulationEnvironment"]["packageSelection"]["state"] = "blocked"
        self.put(receipt, json.dumps(workstation))
        blocked = self.simulation(environmentReport=receipt.name)["result"]
        self.assertEqual(blocked["simulationPreflight"]["state"], "blocked")
        self.assertEqual(blocked["simulationPreflight"]["environmentReview"]["state"], "unverified")
        self.assertEqual([row["code"] for row in blocked["diagnostics"]], ["simulation_environment_report_unverified"])

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_saved_simulation_requires_eligible_installed_companion_builds(self, msi):
        self.prepare_simulation()
        arguments = {"studioRoot": "Install/AS412", "targetMapp6D": "2.7"}
        environment = {"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
                       "arguments": arguments}
        cases = (
            ("mappMotion", "5.29.1", "5.29.1.2", "5.25.99.9999", "simulation_motion_selection"),
            ("mappView", "5.24.5", "5.24.5.104", "unverified", "simulation_view_selection"),
        )
        for name, selector, valid_build, internal, code in cases:
            with self.subTest(package=name):
                manifest = PACKAGES / f"{name}/{selector}/ApplicationSettings/TP.cfg"
                path = self.studio / manifest
                original = path.read_bytes()
                valid_property = prop("InternalVersion", valid_build).encode("utf-8")
                self.assertEqual(original.count(valid_property), 1)
                path.write_bytes(original.replace(valid_property, prop("InternalVersion", internal).encode("utf-8")))
                try:
                    workstation = execute(environment, self.root)["result"]["simulationEnvironment"]
                    self.assertFalse(workstation["companionCatalog"][name][0]["verified"])

                    response = self.simulation()
                    result = response["result"]
                    self.assertEqual(result["simulationPreflight"]["state"], "blocked")
                    issue, = result["diagnostics"]
                    self.assertEqual((issue["code"], issue["path"]), (code, manifest.as_posix()))
                    self.assertIn(internal, issue["message"])
                    self.assertIn(internal, markdown(response))
                finally:
                    path.write_bytes(original)
        self.assertEqual(self.simulation()["result"]["simulationPreflight"]["state"], "inputs_present")

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_simulation_can_inventory_export_groups_and_report_unverified_shapes(self, msi):
        export = self.prepare_simulation()
        original = b"""<?xml version="1.0"?>
        <ModeledExport>
          <Group ID="Segments"><Group ID="Segment[1]">
            <Property ID="Name" Value="Master"/>
          </Group></Group>
          <Group ID="Stations">
            <Group ID="NbOfStations"/>
            <Group ID="Station[1]"><Property ID="Name" Value="Load"/></Group>
          </Group>
          <Group ID="FutureGroup"/>
        </ModeledExport>"""
        export.write_bytes(original)
        response = self.simulation(inspectLaunchPadExport=True)
        result = response["result"]["simulationPreflight"]["launchPadExport"]
        self.assertEqual(response["status"], "complete", response["result"]["diagnostics"])
        self.assertEqual(result["structure"]["state"], "read")
        self.assertEqual(result["structure"]["root"], "ModeledExport")
        self.assertEqual(result["structure"]["otherGroupIds"], ["FutureGroup"])
        self.assertEqual([(row["id"], row["count"]) for row in result["structure"]["groups"]],
                         [("Segments", 1), ("Stations", 1)])
        self.assertEqual(result["structure"]["groups"][1]["entries"], [{"id": "Station[1]", "name": "Load"}])
        self.assertIn("Stations · Records 1", markdown(response))
        self.assertEqual(result["sha256"], sha256(original).hexdigest())
        self.assertEqual(export.read_bytes(), original)

        for invalid in (b"renamed input bytes", b"<Other xmlns='urn:example'><Group ID='Segments'/></Other>",
                        b"<Other><Group ID='Segments'/><Group ID='Segments'/></Other>"):
            with self.subTest(invalid=invalid):
                export.write_bytes(invalid)
                returned = self.simulation(inspectLaunchPadExport=True)
                report = returned["result"]["simulationPreflight"]
                self.assertEqual(report["state"], "review_required")
                self.assertEqual(report["launchPadExport"]["structure"]["state"], "unverified")
                self.assertEqual(report["launchPadExport"]["sha256"], sha256(invalid).hexdigest())
                self.assertIn("launchpad_export_structure_unverified",
                              [row["code"] for row in returned["result"]["diagnostics"]])
                self.assertNotIn("structure", self.simulation()["result"]["simulationPreflight"]["launchPadExport"])

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_simulation_companion_media_identifies_bytes_under_wrong_role(self, msi):
        self.prepare_simulation()
        firmware = self.root / "Renamed.zip"
        with ZipFile(firmware, "w") as archive:
            archive.writestr("Controller.pmiu", "synthetic firmware media")
        digest = sha256(firmware.read_bytes()).hexdigest()
        reference = {"filename": "Controller.zip", "release": "Synthetic controller firmware",
                     "payload": "Controller.pmiu", "sha256": digest}
        environment = {"schemaVersion": 1, "workspace": "preflight", "operation": "simulation_environment",
                       "arguments": {"studioRoot": "Install/AS412", "targetMapp6D": "2.7",
                                     "segmentFirmwareZip": firmware.name}}
        with patch.dict("br_automation_studio.simulation_preflight.COMPANION_MEDIA_27",
                        {"controllerFirmwareZip": reference}):
            matched = self.simulation(controllerFirmwareZip=firmware.name)
            self.assertEqual(matched["status"], "complete", matched["result"]["diagnostics"])
            media = matched["result"]["simulationPreflight"]["companionMedia"]["controllerFirmwareZip"]
            self.assertEqual(media["state"], "matched")
            self.assertEqual(media["archive"]["sha256"], digest)
            self.assertEqual(media["archive"]["observedRole"], "controllerFirmwareZip")
            self.assertIn("Reviewed archive Controller.zip · Payload Controller.pmiu", markdown(matched))

            wrong = execute(environment, self.root)["result"]
            check = wrong["simulationEnvironment"]["companionMedia"]["segmentFirmwareZip"]
            self.assertEqual(check["state"], "mismatched")
            self.assertEqual(check["archive"]["observedRelease"], reference["release"])
            self.assertIn("companion_media_mismatch", [item["code"] for item in wrong["diagnostics"]])
            substitute = self.simulation(simulatorZip=firmware.name)["result"]
            self.assertEqual(substitute["simulationPreflight"]["simulatorZip"]["observedRole"], "controllerFirmwareZip")
            self.assertIn("simulator_media_mismatch", [item["code"] for item in substitute["diagnostics"]])

        empty = self.root / "Empty.zip"
        empty.touch()
        invalid = self.simulation(controllerFirmwareZip=empty.name)["result"]
        check = invalid["simulationPreflight"]["companionMedia"]["controllerFirmwareZip"]
        self.assertEqual((check["state"], check["archive"]), ("unverified", None))
        self.assertIn("companion_media_invalid", [item["code"] for item in invalid["diagnostics"]])

    def prepare_mptraffic_definition(self):
        self.prepare_simulation()
        logical = self.project / "Logical"
        root = logical / "Package.pkg"
        root.write_bytes(root.read_bytes().replace(b"</Objects>", b'<Object Type="Package">Libraries</Object></Objects>'))
        self.put(logical / "Libraries/Package.pkg",
                 '<Package><Objects><Object Type="Library">MpTraffic</Object></Objects></Package>')
        saved = logical / "Libraries/MpTraffic"
        catalog = self.studio / PACKAGES / "mapp6D/2.7.0/Library/MpTraffic/V2.07.0"
        descriptor = ('<Library Version="2.07.0"><Files><File>MpTraffic.typ</File></Files>'
                      '<Dependencies><Dependency ObjectName="McBase" FromVersion="5.26.0"/></Dependencies></Library>')
        enum = ("TYPE MpTrafficShDetectionEnum : (mpTRAFFIC_SH_NONE := 0, mpTRAFFIC_SH_ASSIGNED := 1, "
                "mpTRAFFIC_SH_ARRIVAL := 2, mpTRAFFIC_SH_PASSTHROUGH := 3); END_TYPE")
        for folder in (saved, catalog):
            self.put(folder / "binary.lby", descriptor)
            self.put(folder / "MpTraffic.typ", enum)
            self.put(folder / "SG4/IA32/MpTraffic.br", "synthetic IA32 library")
        return saved, catalog, enum

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_simulation_verifies_saved_and_installed_mptraffic_definitions(self, msi):
        saved, catalog, enum = self.prepare_mptraffic_definition()
        self.put(saved / "MpTraffic.typ", enum + " (* saved declaration comment *)")

        response = self.simulation(verifyMpTrafficEnum=True)
        comparison = response["result"]["simulationPreflight"]["mpTrafficDefinition"]
        self.assertEqual(response["status"], "complete", response["result"]["diagnostics"])
        self.assertEqual(comparison["state"], "matched")
        self.assertEqual(comparison["installed"]["codes"]["2"], "mpTRAFFIC_SH_ARRIVAL")
        self.assertEqual(comparison["mapp6DBuild"], "2.7.0.10")
        self.assertFalse(comparison["declarationBytesMatched"])
        self.assertIn("MpTraffic definition **matched**", markdown(response))

        for filename, wrong, code in (
            ("MpTraffic.typ", enum.replace("ARRIVAL := 2", "ARRIVAL := 4"), "simulation_mptraffic_enum_mismatch"),
            ("SG4/IA32/MpTraffic.br", "synthetic different library", "simulation_mptraffic_payload_mismatch"),
        ):
            with self.subTest(filename=filename):
                path = saved / filename
                old = path.read_bytes()
                self.put(path, wrong)
                failed = self.simulation(verifyMpTrafficEnum=True)["result"]
                self.assertEqual(failed["simulationPreflight"]["state"], "blocked")
                self.assertEqual(failed["simulationPreflight"]["mpTrafficDefinition"]["state"], "issues")
                self.assertEqual([issue["code"] for issue in failed["diagnostics"]], [code])
                path.write_bytes(old)

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_simulation_can_require_a_registered_saved_mptraffic_definition(self, msi):
        self.prepare_simulation()
        ordinary = self.simulation()["result"]["simulationPreflight"]
        self.assertNotIn("mpTrafficDefinition", ordinary)
        checked = self.simulation(verifyMpTrafficEnum=True)["result"]
        self.assertEqual(checked["simulationPreflight"]["state"], "blocked")
        self.assertEqual(checked["simulationPreflight"]["mpTrafficDefinition"], {"state": "unverified"})
        self.assertEqual([issue["code"] for issue in checked["diagnostics"]], ["simulation_mptraffic_definition_unverified"])

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_same_family_does_not_substitute_for_exact_saved_selector(self, msi):
        self.prepare_simulation(catalog_selector="2.7.1")
        response = self.simulation()
        result = response["result"]
        self.assertIn("simulation_selected_package_missing", [item["code"] for item in result["diagnostics"]])
        self.assertTrue(result["simulationPreflight"]["installedTargetCatalog"][0]["verified"])

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.25.53"})
    def test_manifest_internal_build_must_match_target_family(self, msi):
        self.prepare_simulation(internal="2.4.1.10")
        result = self.simulation()["result"]
        self.assertIn("simulation_catalog_missing", [item["code"] for item in result["diagnostics"]])
        self.assertFalse(result["simulationPreflight"]["installedTargetCatalog"][0]["verified"])

    @patch("br_automation_studio.simulation_preflight.installed_product")
    def test_wrong_msi_version_or_other_user_blocks_simulation(self, msi):
        self.prepare_simulation()
        for observation in ({"stateCode": 5, "version": "1.27.14"}, {"stateCode": 2, "version": None}):
            with self.subTest(observation=observation):
                msi.return_value = dict(observation)
                result = self.simulation()["result"]
                self.assertEqual(result["simulationPreflight"]["state"], "blocked")
                self.assertIn("simulator_installation_missing", [item["code"] for item in result["diagnostics"]])

    @patch("br_automation_studio.simulation_preflight.installed_product",
           return_value={"stateCode": 5, "version": "1.20.43"})
    def test_early_24_selector_does_not_clear_the_reviewed_simulator_gate(self, msi):
        self.prepare_simulation(selector="2.4.0")
        result = self.simulation(targetMapp6D="2.4")["result"]
        self.assertIn("simulation_catalog_missing", [item["code"] for item in result["diagnostics"]])
        self.assertFalse(result["simulationPreflight"]["installedTargetCatalog"][0]["verified"])
