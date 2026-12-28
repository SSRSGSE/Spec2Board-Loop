"""Spec2Board-Loop 端到端回归测试 + 故障注入测试。"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from spec2board.cli import main as cli_main
from spec2board.engine import run_audit
from spec2board.reporter import format_json

REPO_ROOT = Path(__file__).resolve().parents[1]
H743_SPEC = REPO_ROOT / "cases" / "h743-fpv-fc" / "spec.toml"


class TestH743Rev1Case(unittest.TestCase):
    def test_real_h743_rev1_passes_all_blocking_rules(self) -> None:
        report = run_audit(H743_SPEC, online=False)
        self.assertTrue(report.passed, [f.to_dict() for f in report.findings])
        self.assertEqual(report.error_count, 0)
        self.assertEqual(report.metrics["netlist"]["components_total"], 260)
        self.assertEqual(report.metrics["netlist"]["nets_total"], 143)
        self.assertEqual(report.metrics["netlist"]["single_pin_nets"], 0)
        self.assertEqual(report.metrics["bom"]["rows_total"], 70)
        self.assertEqual(report.metrics["bom"]["assembled_pcs"], 187)
        self.assertEqual(report.metrics["bom"]["basic_rows"], 27)
        self.assertEqual(report.metrics["bom"]["extended_rows"], 43)
        self.assertEqual(report.metrics["firmware"]["allocated_dma_streams"], 12)

        rule_ids = {f.rule_id for f in report.findings}
        self.assertIn("WAIVER_J4_ATTRMATCHCODE", rule_ids)
        self.assertIn("BOM_EXTENDED_FEEDER_HIGH", rule_ids)

    def test_fault_injection_catches_vbat_redline_and_j4_footprint_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)

            # 故障 1：把 U1-6 (VBAT) 移出 +3V3 接到 VBAT_RAW（模拟严重烧板错连）
            # 故障 2：把 J4 封装回退成旧的过孔封装 CONN-TH
            net_file = tmp_case / "outputs" / "rev1" / "H743_Rev1.net"
            text = net_file.read_text(encoding="utf-8-sig")
            self.assertIn("U1-6 ", text)
            text = text.replace("U1-6 ", "U1-6_REMOVED ", 1)
            new_text = text.replace("(\nVBAT_RAW \n", "(\nVBAT_RAW \nU1-6 STM32H743VIT6-VBAT Passive \n", 1)
            self.assertNotEqual(new_text, text, "故障注入未生效：未匹配到 VBAT_RAW 网络头")
            text = new_text.replace(
                "CONN-SMD_8P-P1.00_SM08B-SRSS-TB",
                "CONN-TH_8P-P1.00_OLD",
            )
            net_file.write_text(text, encoding="utf-8")

            report = run_audit(tmp_case / "spec.toml", online=False)
            self.assertFalse(report.passed)
            rule_ids = {f.rule_id for f in report.findings}
            self.assertIn("CONN_FORBIDDEN_PIN_NET", rule_ids)
            self.assertIn("CONN_REQUIRED_PIN_NET", rule_ids)
            self.assertIn("BOM_COMPONENT_CONSTRAINT", rule_ids)

    def test_fault_injection_catches_firmware_pin_drift_and_dma_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)

            fw_file = tmp_case / "firmware" / "config_bf454_planB1.h"
            text = fw_file.read_text(encoding="utf-8")
            text = text.replace("#define MOTOR1_PIN PE9", "#define MOTOR1_PIN PD12")
            text = text.replace("#define SPI2_RX_DMA_OPT 3", "#define SPI2_RX_DMA_OPT 1")
            fw_file.write_text(text, encoding="utf-8")

            report = run_audit(tmp_case / "spec.toml", online=False)
            self.assertFalse(report.passed)
            rule_ids = {f.rule_id for f in report.findings}
            self.assertIn("FW_GPIO_MISMATCH", rule_ids)
            self.assertIn("FW_DMA_CONFLICT", rule_ids)

    def test_cli_json_and_init_spec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "report.json"
            rc = cli_main(["check", str(H743_SPEC), "--format", "json", "--out", str(out_json)])
            self.assertEqual(rc, 0)
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "PASS")
            self.assertIn("next_actions", data)

            new_spec = Path(tmp) / "mini_fc" / "spec.toml"
            rc2 = cli_main(["init-spec", str(new_spec), "--name", "H743_Mini_20x20"])
            self.assertEqual(rc2, 0)
            self.assertIn('name = "H743_Mini_20x20"', new_spec.read_text(encoding="utf-8"))

        # 确保 JSON 序列化无编码异常
        report = run_audit(H743_SPEC, online=False)
        parsed = json.loads(format_json(report))
        self.assertEqual(parsed["board"]["name"], "H743_FPV_FC_V1")


if __name__ == "__main__":
    unittest.main()
