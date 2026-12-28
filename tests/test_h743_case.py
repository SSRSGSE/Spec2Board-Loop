"""Spec2Board-Loop 端到端回归测试、任务书自检、芯片红线卡片与首次偏好测试。"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from spec2board.cli import main as cli_main
from spec2board.config import load_user_config, reset_user_config, resolve_chip_card_policy
from spec2board.engine import run_audit
from spec2board.models import Severity
from spec2board.reporter import format_json

REPO_ROOT = Path(__file__).resolve().parents[1]
H743_SPEC = REPO_ROOT / "cases" / "h743-fpv-fc" / "spec.toml"


class TestH743Rev1Case(unittest.TestCase):
    def test_real_h743_rev1_passes_all_blocking_rules(self) -> None:
        report = run_audit(H743_SPEC, online=False)
        self.assertTrue(report.passed, [f.to_dict() for f in report.findings])
        self.assertEqual(report.error_count, 0)
        self.assertEqual(report.executed_auditors[0], "spec_lint")
        self.assertGreaterEqual(report.metrics["spec_lint"]["chip_cards_matched"], 4)  # U1, U201, U202, U203
        self.assertGreaterEqual(report.metrics["spec_lint"]["chip_pins_checked"], 60)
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
            self.assertIn("CHIP_NETLIST_OVERVOLTAGE", rule_ids)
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

    def test_spec_lint_catches_wrong_task_book_logic_and_overvoltage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)

            spec_file = tmp_case / "spec.toml"
            text = spec_file.read_text(encoding="utf-8")
            # 模拟“任务书自己写错了”：
            # 1) 把 U1-6 错写成必须接 VBAT_RAW（26V > 3.6V，芯片红线卡片应直接拦下）
            # 2) 把 R36 同时写进 expected_dnp（任务书内部逻辑打架）
            text = text.replace(
                'pin = "U1-6"\nnet = "+3V3"',
                'pin = "U1-6"\nnet = "VBAT_RAW"',
                1,
            )
            text = text.replace(
                'expected_dnp = ["R39", "R42", "R67", "J1"]',
                'expected_dnp = ["R36", "R39", "R42", "R67", "J1"]',
                1,
            )
            spec_file.write_text(text, encoding="utf-8")

            report = run_audit(spec_file, online=False, only={"spec_lint"})
            self.assertFalse(report.passed)
            rule_ids = {f.rule_id for f in report.findings}
            self.assertIn("SPEC_CHIP_OVERVOLTAGE", rule_ids)
            self.assertIn("SPEC_RULE_CONFLICT_REQ_FORB", rule_ids)
            self.assertIn("SPEC_BOM_CONFLICT", rule_ids)

    def test_unverified_chip_card_auto_vs_strict_policy_and_first_run_picker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)

            # 创建一张未人工转正（verified = false）的本地草稿卡片：U203 TLV75733PDYDR
            # 故意在 spec.toml 里把 U203-1 错写成接 VBAT_RAW (26V > 5.5V)
            chips_dir = tmp_case / "chips"
            chips_dir.mkdir(parents=True, exist_ok=True)
            (chips_dir / "TLV75733PDYDR.toml").write_text(
                '[chip]\npart = "TLV75733PDYDR"\nverified = false\n\n'
                '[[pins]]\npins = ["1"]\nname = "IN"\nmax_v = 5.5\npage = "p.4"\n',
                encoding="utf-8",
            )
            spec_file = tmp_case / "spec.toml"
            spec_file.write_text(
                spec_file.read_text(encoding="utf-8")
                + '\n[[rules.connectivity.required_pin_nets]]\npin = "U203-1"\nnet = "VBAT_RAW"\n',
                encoding="utf-8",
            )

            # 1) 默认 auto 模式：免人工转正，草稿卡片直接报 ERROR 阻断
            rep_auto = run_audit(spec_file, online=False, chip_card_policy="auto", only={"spec_lint"})
            self.assertFalse(rep_auto.passed)
            ov_auto = [f for f in rep_auto.findings if f.rule_id == "SPEC_CHIP_OVERVOLTAGE"]
            self.assertEqual(len(ov_auto), 1)
            self.assertEqual(ov_auto[0].severity, Severity.ERROR)

            # 2) 可选 strict 模式：草稿卡片降级为 WARNING，并提醒尚未人工转正
            rep_strict = run_audit(spec_file, online=False, chip_card_policy="strict", only={"spec_lint"})
            ov_strict = [f for f in rep_strict.findings if f.rule_id == "SPEC_CHIP_OVERVOLTAGE"]
            self.assertEqual(len(ov_strict), 1)
            self.assertEqual(ov_strict[0].severity, Severity.WARNING)
            self.assertIn("CHIP_CARD_UNVERIFIED", {f.rule_id for f in rep_strict.findings})

            # 3) 首次运行弹窗选择 + 记住偏好 + 重置测试
            cfg_file = Path(tmp) / "user_cfg.json"
            prompts = 0

            def fake_input(_prompt: str) -> str:
                nonlocal prompts
                prompts += 1
                return "2"

            p1, src1 = resolve_chip_card_policy(
                config_path=cfg_file,
                interactive=True,
                input_fn=fake_input,
                output_fn=lambda _msg: None,
            )
            self.assertEqual((p1, src1), ("strict", "first_run_prompt"))
            self.assertEqual(prompts, 1)
            self.assertEqual(load_user_config(cfg_file)["chip_card_policy"], "strict")

            # 第二次运行应直接读已保存偏好，不再弹窗
            p2, src2 = resolve_chip_card_policy(
                config_path=cfg_file,
                interactive=True,
                input_fn=fake_input,
                output_fn=lambda _msg: None,
            )
            self.assertEqual((p2, src2), ("strict", "user_config"))
            self.assertEqual(prompts, 1)

            # 重置后清除配置
            self.assertTrue(reset_user_config(cfg_file))
            self.assertEqual(load_user_config(cfg_file), {})

    def test_cli_json_and_init_spec_and_chip_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "report.json"
            rc = cli_main(
                ["check", str(H743_SPEC), "--format", "json", "--non-interactive", "--out", str(out_json)]
            )
            self.assertEqual(rc, 0)
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "PASS")
            self.assertIn("next_actions", data)

            new_spec = Path(tmp) / "mini_fc" / "spec.toml"
            rc2 = cli_main(["init-spec", str(new_spec), "--name", "H743_Mini_20x20"])
            self.assertEqual(rc2, 0)
            self.assertIn('name = "H743_Mini_20x20"', new_spec.read_text(encoding="utf-8"))

            rc3 = cli_main(["chip", "list"])
            self.assertEqual(rc3, 0)

        report = run_audit(H743_SPEC, online=False)
        parsed = json.loads(format_json(report))
        self.assertEqual(parsed["board"]["name"], "H743_FPV_FC_V1")


if __name__ == "__main__":
    unittest.main()
