from hashlib import sha256
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from br_automation_studio.operations import execute


FIXTURE = Path(__file__).resolve().parent / "fixtures/Loop"
HARDWARE = Path("Physical/ARsim/Hardware.hw")
CPU = Path("Physical/ARsim/PC")
MOTION = CPU / "mapp6D"
WIDGET = Path("Logical/mappView/Overview.content")
SERVER = CPU / "View.mappviewcfg"
SIMULATION = b'<Parameter ID="Simulation" Value="1" />'
DEVICE = b'''<Group ID="FileDevice1" />
<Parameter ID="FileDeviceName1" Value="6DData" />
<Parameter ID="FileDevicePath1" Value="USER_PATH" />'''
WHITELIST = b'<Group ID="FileDeviceWhitelist"><Property ID="FileDeviceName[1]" Value="6DData" /></Group>'
PRODUCT_LABEL = b'<Properties><productLabel /></Properties>'


class AS6SourceCheckTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(dir=os.environ.get("BR_STUDIO_TEST_SCRATCH"))
        self.addCleanup(scratch.cleanup)
        self.working = Path(scratch.name)
        self.project = self.working / "Source"
        shutil.copytree(FIXTURE, self.project)
        self.replace("Loop.apj", b'WorkingVersion="4.12"', b'WorkingVersion="6.9"')
        self.replace("Loop.apj", b'Version="4.12.10.39"', b'Version="6.9.0.172"')
        self.replace("Loop.apj", b'mapp6D Version="2.2.0"', b'mapp6D Version="3.9.0"')
        self.replace("Loop.apj", b'mappView Version="5.24.5"', b'mappView Version="6.9.0"')
        self.replace("Loop.apj", b'</TechnologyPackages>', b'<OpcUaCs Version="6.8.0" /></TechnologyPackages>')
        self.replace(CPU / "Cpu.pkg", b'Version="J4.93"', b'Version="6.9.3"')
        self.replace(CPU / "Cpu.pkg", b'</Objects>', b'<Object Type="File">View.mappviewcfg</Object></Objects>')
        for old, new in (("DemoTraffic.trafficmanager", "PTraffic.trafficmanager"),
                         ("DemoObjects.trafficobjectlist", "PObjects.trafficobjectlist"),
                         ("DemoMappings.trafficmappinglist", "PMappings.trafficmappinglist")):
            (self.project / MOTION / old).rename(self.project / MOTION / new)
            self.replace(MOTION / "Package.pkg", old.encode(), new.encode())
        (self.project / HARDWARE).write_bytes(
            b'<Hardware><Module Name="PC" Type="PC_any">' + SIMULATION + DEVICE + b'</Module></Hardware>'
        )
        (self.project / SERVER).write_bytes(
            b'<Configuration><Element ID="MappViewConfiguration" Type="MAPPVIEWCFG"><Group ID="Server">' +
            WHITELIST + b'</Group></Element></Configuration>'
        )
        self.replace(WIDGET, b'mpLinkTrafficManager="mapp6D::DemoTraffic" />',
                     b'mpLinkTrafficManager="mapp6D::DemoTraffic">' + PRODUCT_LABEL + b'</Widget>')

    def replace(self, relative, before, after):
        path = self.project / relative
        data = path.read_bytes()
        self.assertEqual(data.count(before), 1)
        path.write_bytes(data.replace(before, after))

    def run_check(self):
        return execute({
            "schemaVersion": 1, "workspace": "as6-source-check-test",
            "operation": "as6_mappview_source_check",
            "arguments": {"project": "Source/Loop.apj", "configuration": "ARsim", "cpu": "PC"},
        }, self.working)

    def test_valid_fixture_reports_selected_source_and_preserves_it(self):
        before = {p.relative_to(self.project).as_posix(): sha256(p.read_bytes()).hexdigest()
                  for p in self.project.rglob("*") if p.is_file()}
        response = self.run_check()
        self.assertEqual(response["status"], "complete")
        result = response["result"]
        self.assertEqual(result["diagnostics"], [])
        check = result["as6SourceCheck"]
        self.assertTrue(check["applied"])
        self.assertEqual(check["simulationValues"], ["1"])
        self.assertEqual(check["layoutDevice"]["target"], "USER_PATH")
        self.assertTrue(check["layoutDeviceWhitelisted"])
        self.assertEqual(result["widgets"][0]["manager"], "mapp6D::DemoTraffic")
        read_set = {entry["path"]: entry["sha256"] for entry in result["snapshot"]["files"]}
        for path in (HARDWARE, SERVER, WIDGET, MOTION / "PObjects.trafficobjectlist"):
            self.assertEqual(read_set[path.as_posix()], before[path.as_posix()])
        for path, expected in before.items():
            self.assertEqual(sha256((self.project / path).read_bytes()).hexdigest(), expected)

    def test_compile_regressions_are_reported_in_one_read(self):
        old = "PMappings.trafficmappinglist"
        new = "ProofMappings.trafficmappinglist"
        (self.project / MOTION / old).rename(self.project / MOTION / new)
        self.replace(MOTION / "Package.pkg", old.encode(), new.encode())
        for path in (self.project / MOTION).glob("*.traffic*"):
            path.write_bytes(path.read_bytes().replace(b'Value="Load"', b'Value="eXiT"'))
        self.replace(WIDGET, PRODUCT_LABEL, b"")
        response = self.run_check()
        self.assertEqual(response["status"], "issues")
        diagnostics = {record["code"]: record["path"] for record in response["result"]["diagnostics"]}
        self.assertEqual(diagnostics, {
            "as6_traffic_module_name": (MOTION / new).as_posix(),
            "as6_traffic_reserved_name": (MOTION / "PObjects.trafficobjectlist").as_posix(),
            "as6_widget_product_label": WIDGET.as_posix(),
        })

    def test_selected_cpu_and_6ddata_controls_are_checked(self):
        self.replace(HARDWARE, SIMULATION, b"")
        self.replace(HARDWARE, b"</Hardware>",
                     b'<Module Name="Other" Type="PC_any">' + SIMULATION + b'</Module></Hardware>')
        self.replace(HARDWARE, DEVICE, b"")
        self.replace(SERVER, WHITELIST, b"")
        response = self.run_check()
        self.assertEqual(response["status"], "issues")
        self.assertEqual({item["code"] for item in response["result"]["diagnostics"]},
                         {"as6_cpu_simulation_flag", "as6_layout_device", "as6_layout_device_whitelist"})

    def test_heartbeat_page_does_not_need_assembly_file_device(self):
        self.replace(WIDGET, b'widgets.mapp6D.Assembly6D', b'widgets.brease.NumericOutput')
        self.replace(HARDWARE, DEVICE, b"")
        self.replace(SERVER, WHITELIST, b"")
        response = self.run_check()
        self.assertEqual(response["status"], "complete")
        self.assertNotIn("layoutDevice", response["result"]["as6SourceCheck"])

    def test_paper_inline_svg_line_break_is_found_without_assembly_widget(self):
        self.replace(WIDGET, b'widgets.mapp6D.Assembly6D', b'widgets.brease.NumericOutput')
        self.replace(WIDGET, b"</Widgets>",
                     b'<Widget xsi:type="widgets.brease.Paper" id="PuckMap" '
                     b'svgContent="&lt;g&gt;&#10;&lt;/g&gt;" /></Widgets>')
        response = self.run_check()
        self.assertEqual(response["status"], "issues")
        self.assertEqual([(entry["code"], entry["path"]) for entry in response["result"]["diagnostics"]],
                         [("as6_paper_inline_svg_line_break", WIDGET.as_posix())])

        self.replace(WIDGET, b"&#10;", b"")
        self.assertEqual(self.run_check()["status"], "complete")

    def test_older_widget_schema_is_outside_verified_scope(self):
        self.replace("Loop.apj", b'mapp6D Version="3.9.0"', b'mapp6D Version="3.8.0"')
        self.replace(WIDGET, PRODUCT_LABEL, b"")
        response = self.run_check()
        self.assertEqual(response["status"], "partial")
        self.assertFalse(response["result"]["as6SourceCheck"]["applied"])
        self.assertEqual([entry["code"] for entry in response["result"]["diagnostics"]],
                         ["as6_source_version_scope"])

    def test_known_opcua_startup_pair_is_flagged(self):
        self.replace("Loop.apj", b'OpcUaCs Version="6.8.0"', b'OpcUaCs Version="6.0.0"')
        response = self.run_check()
        self.assertEqual(response["status"], "partial")
        self.assertEqual([entry["code"] for entry in response["result"]["diagnostics"]],
                         ["as6_opcua_provider_pair"])
