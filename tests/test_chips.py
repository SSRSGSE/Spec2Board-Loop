import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from spec2board.auditors import SpecLintAuditor
from spec2board.chips import fetch_and_create_card, load_chip_card
from spec2board.cli import main
from spec2board.models import AuditContext, Component, NetlistData, Severity
from spec2board.parsers import parse_protel_netlist
from spec2board.spec import load_spec

SPEC = Path(__file__).resolve().parents[1] / "cases/h743-fpv-fc/spec.toml"


class PinChecks(unittest.TestCase):
    def setUp(self):
        path, spec = load_spec(SPEC)
        self.nl = parse_protel_netlist(path.parent / spec["artifacts"]["netlist"])
        self.ctx = AuditContext(path, spec, netlist=self.nl)

    def errors(self):
        return {(f.rule_id, f.targets[0]) for f in SpecLintAuditor().run(self.ctx)
                if f.severity == Severity.ERROR}

    def test_supply_pins_require_a_valid_positive_rail(self):
        for pin, net in (("U1-11", "LED0_STATUS"), ("U1-11", "USB_VBUS"), ("U201-20", "LED0_STATUS")):
            with self.subTest(pin=pin, net=net):
                self.nl.pin_to_net[pin] = net
                self.assertIn(("CHIP_NETLIST_INVALID_SUPPLY", pin), self.errors())
        self.nl.pin_to_net["U201-20"] = "+3V3"
        self.assertIn(("CHIP_NETLIST_UNDERVOLTAGE", "U201-20"), self.errors())
        self.ctx.spec["rails"]["+3V3"].pop("min_v")
        self.assertIn(("CHIP_NETLIST_INVALID_SUPPLY", "U201-20"), self.errors())

    def test_invalid_rail_declarations_block(self):
        for low, high, kind in [(0, 9.5, "ground"), (5, 3, "power"), (float("nan"), 3, "power"),
                                (0, float("inf"), "power"), (False, 3, "power"), (1, "3", "power")]:
            with self.subTest(low=low, high=high):
                self.ctx.spec["rails"]["TEST"] = {"min_v": low, "max_v": high, "kind": kind}
                self.assertIn(("SPEC_INVALID_RAIL", "TEST"), self.errors())

    def test_firmware_mapping_uniqueness_and_syntax(self):
        checks = self.ctx.spec["rules"]["firmware"]["pin_cross_checks"]
        led = next(c for c in checks if c["macro"] == "LED0_PIN")
        for field, value in [("gpio", "PE3"), ("gpio", "PE9"), ("gpio", "PZ1"), ("gpio", "PE2 "),
                             ("mcu_pin", "U1-39"), ("net", "M1"), ("macro", "LED1_PIN")]:
            with self.subTest(field=field, value=value):
                old = led[field]
                led[field] = value
                self.assertIn("SPEC_FW_MAPPING_CONFLICT", {rid for rid, _ in self.errors()})
                led[field] = old
        checks.append(led.copy())
        self.assertIn(("SPEC_FW_MAPPING_CONFLICT", "LED0_PIN"), self.errors())

    def test_mapping_checked_against_forbidden_and_electrical_rules(self):
        checks = self.ctx.spec["rules"]["firmware"]["pin_cross_checks"]
        motor = next(c for c in checks if c["macro"] == "MOTOR1_PIN")
        motor["net"] = "+9V_VTX"
        errors = self.errors()
        self.assertIn(("SPEC_FW_MAPPING_CONFLICT", "MOTOR1_PIN"), errors)
        self.assertIn(("SPEC_CHIP_OVERVOLTAGE", "U1-39"), errors)

    def test_hint_only_card_is_not_counted_as_protection(self):
        self.assertFalse(self.errors())
        stats = self.ctx.metrics["spec_lint"]
        self.assertEqual(stats["chip_cards_matched"], 4)
        self.assertEqual(stats["chip_cards_blocking"], 3)
        self.assertEqual(stats["chip_cards_without_pin_rules"], 1)
        self.assertEqual(stats["chip_cards_with_pin_rules"], 3)

    def test_required_power_ground_ep_missing(self):
        for pin in ["U1-6", "U1-11", "U1-21", "U1-10", "U201-20", "U201-13", "U202-24", "U201-31"]:
            with self.subTest(pin=pin):
                net = self.nl.pin_to_net.pop(pin)
                self.assertIn(("CHIP_NETLIST_REQUIRED_NC", pin), self.errors())
                self.nl.pin_to_net[pin] = net

    def test_unmounted_ic_does_not_require_connection(self):
        self.nl.components["U201"].add_into_bom = False
        del self.nl.pin_to_net["U201-31"]
        self.assertNotIn(("CHIP_NETLIST_REQUIRED_NC", "U201-31"), self.errors())

    def test_ground_on_undeclared_signal(self):
        self.nl.pin_to_net["U201-31"] = "LED0_STATUS"
        self.ctx.spec["rules"]["connectivity"]["required_pin_nets"].append({"pin": "U1-10", "net": "LED0_STATUS"})
        errors = self.errors()
        self.assertIn(("CHIP_NETLIST_GROUND_VIOLATION", "U201-31"), errors)
        self.assertIn(("SPEC_CHIP_GROUND_VIOLATION", "U1-10"), errors)

    def test_power_pin_short_and_undervoltage(self):
        self.ctx.spec["rails"]["LOW"] = {"max_v": 1.0, "kind": "power"}
        self.ctx.spec["rails"]["GROUND"] = {"kind": "ground"}
        for net in ("GND", "GROUND", "LOW"):
            with self.subTest(net=net):
                self.nl.pin_to_net["U1-11"] = net
                self.assertIn(("CHIP_NETLIST_UNDERVOLTAGE", "U1-11"), self.errors())

    def test_eco_low_voltage_limits(self):
        for pin, maximum in [(8, 5.5), (9, 24), (10, 5), (11, 5), (12, 5), (17, 5.5)]:
            with self.subTest(pin=pin):
                key = f"U201-{pin}"
                self.nl.pin_to_net[key] = "TEST"
                self.ctx.spec["rails"]["TEST"] = {"max_v": maximum, "kind": "power"}
                self.assertNotIn(("CHIP_NETLIST_OVERVOLTAGE", key), self.errors())
                self.ctx.spec["rails"]["TEST"]["max_v"] += 0.01
                self.assertIn(("CHIP_NETLIST_OVERVOLTAGE", key), self.errors())

    def test_sync_is_board_policy(self):
        rules = self.ctx.spec["rules"]["connectivity"]["required_pin_nets"]
        for pin in ("U201-17", "U202-17"):
            self.assertIn((pin, "GND"), {(r["pin"], r["net"]) for r in rules})
            self.nl.pin_to_net[pin] = "+3V3"
            self.assertNotIn(("CHIP_NETLIST_GROUND_VIOLATION", pin), self.errors())

    def test_global_limit_requires_opt_in_and_counts_only_checked_pins(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "spec.toml"
            folder = path.parent / "chips"
            folder.mkdir()
            nl = NetlistData(path, "test", {"U1": Component("U1", part_type="TEST")}, {},
                             {"U1-1": "BAT", "U1-2": "SIG", "U1-3": "SIG"})
            ctx = AuditContext(path, {"rails": {"BAT": {"min_v": 10, "max_v": 12}}}, netlist=nl)
            for flag in (False, True):
                (folder / "test.toml").write_text(
                    '[chip]\npart = "TEST"\nabs_max_v = 5\n'
                    + ('abs_max_v_applies_all_pins = true\n' if flag else '')
                    + '[[pins]]\npins = ["2", "3"]\nmax_v = 3.6\n', encoding="utf-8")
                findings = SpecLintAuditor().run(ctx)
                self.assertEqual([f.rule_id for f in findings], ["CHIP_NETLIST_OVERVOLTAGE"] if flag else [])
                stats = ctx.metrics["spec_lint"]
                self.assertEqual(stats["chip_pins_checked"], int(flag))
                self.assertEqual(stats["chip_pins_uncovered"], int(not flag))
                self.assertEqual(stats["chip_undeclared_nets"], 1)


class CardFetch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        special = '件"\\\n[table]\t\x7f\x01'
        self.comp = Component("U1", manufacturer_part="IC" + special, footprint=special,
                              supplier_part=special, raw_attrs={"Datasheet": 'https://example.invalid/"test.pdf'})
        request = patch("spec2board.chips.urllib.request.urlopen")
        self.response = request.start().return_value.__enter__.return_value
        self.addCleanup(request.stop)
        self.response.read.return_value = b"%PDF-1.4\n%%EOF"

    def fetch(self):
        return fetch_and_create_card(self.comp, chips_dir=self.root, cache_dir=self.root)

    @patch("spec2board.chips._extract_pdf_hints", return_value=(55.0, ['"\\\n']))
    def test_toml_roundtrip_and_hints_are_nonbinding(self, _):
        card, _ = self.fetch()
        data = tomllib.loads(card.card_path.read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"chip"})
        self.assertEqual(card.part, self.comp.manufacturer_part.strip())
        self.assertEqual(card.package, self.comp.footprint)
        self.assertEqual(card.source, self.comp.raw_attrs["Datasheet"])
        self.assertEqual(data["chip"]["lcsc_part"], self.comp.supplier_part)
        self.assertEqual(card.notes, ['"\\\n'])
        self.assertEqual(load_chip_card(card.card_path).voltage_hints, [55.0])
        self.assertNotIn("abs_max_v", data["chip"])

    @patch("spec2board.chips._extract_pdf_hints", return_value=(None, []))
    def test_invalid_toml_never_replaces_card(self, _):
        card, _ = self.fetch()
        original = card.card_path.read_bytes()
        with patch("spec2board.chips._toml_string", return_value='"bad'):
            with self.assertRaises(tomllib.TOMLDecodeError):
                self.fetch()
        self.assertEqual(card.card_path.read_bytes(), original)

    def test_invalid_chip_schema_does_not_coerce_toml(self):
        path = self.root / "card.toml"
        for data in ('verified="false"', 'abs_max_v=nan', 'voltage_hints=[inf]',
                     '[[pins]]\npins="11"', '[[pins]]\npins=["1"]\nmust_be_ground="false"',
                     '[[pins]]\npins=["1"]\nrequired_connected="true"',
                     '[[pins]]\npins=["1"]\nmin_v=-inf', '[[pins]]\npins=["1"]\nmax_v=nan'):
            with self.subTest(data=data):
                path.write_text('[chip]\npart="TEST"\n' + data, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_chip_card(path)

    def test_failed_download_creates_no_card(self):
        self.response.read.return_value = b"<html>not a datasheet</html>"
        self.assertIsNone(self.fetch()[0])
        self.response.read.side_effect = OSError("offline")
        self.assertIsNone(self.fetch()[0])
        self.assertFalse(list(self.root.glob("*.toml")))

    @patch("spec2board.cli.fetch_and_create_card", return_value=(None, "offline"))
    def test_fetch_failure_cli_nonzero(self, fetch):
        self.assertNotEqual(main(["chip", "fetch", str(SPEC), "--part", "U2", "--out-dir", str(self.root)]), 0)
        fetch.assert_called_once()
