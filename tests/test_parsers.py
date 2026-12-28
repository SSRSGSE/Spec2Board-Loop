import tempfile
import unittest
from pathlib import Path

from spec2board.auditors import BomAuditor, ConnectivityAuditor
from spec2board.engine import run_audit
from spec2board.loop import run_repair_loop
from spec2board.models import AuditContext, Severity
from spec2board.parsers import parse_bom, parse_protel_netlist


class ExportChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "export"

    def parse(self, body):
        self.path.write_text("PROTEL NETLIST 2.0\n[\nDESIGNATOR\nU201\n]\n" + body, encoding="utf-8")
        data = parse_protel_netlist(self.path)
        self.assertTrue(data.parse_errors)
        findings = ConnectivityAuditor().run(AuditContext(self.path, {}, netlist=data))
        self.errors = [f.rule_id for f in findings if f.severity == Severity.ERROR]
        self.assertEqual(len(data.parse_errors), sum(code.startswith("CONN_PARSE_") for code in self.errors))
        return data

    def test_duplicate_designator_keeps_first(self):
        data = self.parse("[\nDESIGNATOR\nU201\nFOOTPRINT\nBAD\n]\n")
        self.assertEqual(data.components["U201"].footprint, "")
        self.assertIn("CONN_PARSE_DUPLICATE_DESIGNATOR", self.errors)

    def test_duplicate_net_keeps_both_blocks(self):
        data = self.parse("(\nGND\nU201-13\n)\n(\nGND\nU201-31\n)")
        self.assertEqual(data.nets["GND"], ["U201-13", "U201-31"])
        self.assertIn("CONN_PARSE_DUPLICATE_NET", self.errors)

    def test_pin_in_multiple_nets_is_not_overwritten(self):
        data = self.parse("(\n+3V3\nU201-31\n)\n(\nGND\nU201-31\n)")
        self.assertEqual(data.pin_to_net["U201-31"], "+3V3")
        self.assertEqual(data.parse_errors[0].targets, ["U201-31", "+3V3", "GND"])
        self.assertIn("CONN_PARSE_PIN_MULTIPLE_NETS", self.errors)

    def test_duplicate_endpoint_is_single(self):
        data = self.parse("(\nGND\nU201-31 a\nU201-31 b\n)")
        self.assertEqual(data.nets["GND"], ["U201-31"])
        self.assertIn("CONN_PARSE_DUPLICATE_ENDPOINT", self.errors)
        self.assertIn("CONN_SINGLE_PIN_NET", self.errors)

    def test_unclosed_blocks_recover_at_next_opener(self):
        data = self.parse("[\nDESIGNATOR\nR1\n(\nGND\nU201-31\nR1-1\n")
        self.assertEqual(self.errors.count("CONN_PARSE_UNCLOSED_BLOCK"), 2)
        self.assertIn("GND", data.nets)

    def test_empty_net_name(self):
        for body in ("(\n \nU201-31\n)", "(\n)"):
            with self.subTest(body=body):
                self.parse(body)
                self.assertIn("CONN_PARSE_EMPTY_NET_NAME", self.errors)

    def test_complete_audit_requires_design_artifacts(self):
        for rule, keys in (("connectivity", {"netlist"}), ("firmware", {"firmware_config"}),
                           ("project", {"eprj3"}), ("bom", {"netlist", "bom"}),
                           ("component_constraints", {"netlist", "bom"})):
            with self.subTest(rule=rule):
                table = '[[rules.component_constraints]]\ndesignator="U1"' if rule == "component_constraints" else f"[rules.{rule}]"
                self.path.write_text('[board]\nname="test"\n[artifacts]\n' + table, encoding="utf-8")
                report = run_audit(self.path)
                self.assertFalse(report.passed)
                self.assertEqual({f.targets[0] for f in report.findings if f.rule_id == "ARTIFACT_UNDECLARED"}, keys)
                self.assertFalse(run_repair_loop(self.path).converged)

    def test_empty_inputs_cannot_converge(self):
        for tail in ("", "[artifacts]", '[artifacts]\nunknown="design"'):
            with self.subTest(tail=tail):
                self.path.write_text('[board]\nname="test"\n' + tail, encoding="utf-8")
                result = run_repair_loop(self.path, apply_safe=True)
                self.assertFalse(result.converged)
                self.assertIn("ARTIFACT_EMPTY", {a.rule_id for a in result.remaining_actions})

    def test_module_filter_does_not_hide_parse_errors(self):
        self.path.write_text('[board]\nname="test"\n[artifacts]\nnetlist="n"\nbom="b"\nfirmware_config="f"', encoding="utf-8")
        self.path.with_name("n").write_text("PROTEL NETLIST 2.0\n(\nGND\nU1-1\nU1-1\n)", encoding="utf-8")
        self.path.with_name("b").write_text("Quantity,Designator\nabc,U1", encoding="utf-8")
        self.path.with_name("f").write_text("#define SPI_DMA_OPT X+1", encoding="utf-8")
        for only in ({"spec_lint"}, {"firmware"}, None):
            with self.subTest(only=only):
                report = run_audit(self.path, only=only)
                errors = [f.rule_id for f in report.findings if f.severity == Severity.ERROR]
                for rid in ("CONN_PARSE_DUPLICATE_ENDPOINT", "BOM_INVALID_QUANTITY", "FW_DMA_EXPRESSION"):
                    self.assertEqual(errors.count(rid), 1)

    def test_invalid_chip_card_blocks_audit_without_traceback(self):
        self.path.write_text('[board]\nname="test"\n[artifacts]\nfirmware_config="f"', encoding="utf-8")
        self.path.with_name("f").write_text("#define A 1", encoding="utf-8")
        cards = self.path.parent / "chips"
        cards.mkdir()
        (cards / "test.toml").write_text('[chip]\npart="A"\nverified="false"', encoding="utf-8")
        self.assertIn("SPEC_INVALID_CHIP_CARD", {f.rule_id for f in run_audit(self.path).findings})

    def test_invalid_quantity_is_blocking(self):
        for qty in ("abc", "", "-1", "1.5", "0"):
            with self.subTest(qty=qty):
                self.path.write_text(f"Quantity,Designator,Supplier Part\n{qty},U201,C470958\n", encoding="utf-8")
                bom = parse_bom(self.path)
                self.assertNotEqual(bom.rows[0].quantity, 1)
                self.assertIn(repr(qty), bom.parse_errors[0].detail)
                findings = BomAuditor().run(AuditContext(self.path, {}, bom=bom))
                self.assertEqual([(f.rule_id, f.severity) for f in findings], [("BOM_INVALID_QUANTITY", Severity.ERROR)])
