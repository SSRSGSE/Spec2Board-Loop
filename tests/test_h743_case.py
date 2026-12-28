"""Spec2Board-Loop 端到端回归测试、任务书自检、芯片红线卡片与首次偏好测试。"""

from __future__ import annotations

import csv
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from spec2board.cli import main as cli_main
from spec2board.config import load_user_config, reset_user_config, resolve_chip_card_policy
from spec2board.engine import run_audit
from spec2board.auditors import BomAuditor, ConnectivityAuditor
from spec2board.models import AuditContext, Severity
from spec2board.loop import run_repair_loop
from spec2board.parsers import parse_bom, parse_protel_netlist
from spec2board.spec import load_spec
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
        # U1 卡片：VBAT + 5 VDD + 2 VDDA + 6 VSS + 2 VCAP = 16；
        # U201/U202 卡片：PVIN(3) + VCC + BIAS + RT + SS + FB + SYNC + 10 地脚 = 23；共 16 + 2*23
        self.assertEqual(report.metrics["spec_lint"]["chip_pins_checked"], 16 + 2 * 23)
        # VCAP_1/VCAP_2 等卡片引脚所在网络未声明电源轨（VCAP 退耦网不声明电压）
        self.assertEqual(report.metrics["spec_lint"]["chip_undeclared_nets"], 13)
        self.assertGreater(report.metrics["spec_lint"]["chip_pins_uncovered"], 0)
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

    def test_core_ic_model_and_population_locked(self):
        path, spec = load_spec(H743_SPEC)
        nl = parse_protel_netlist(path.parent / spec["artifacts"]["netlist"])
        bom = parse_bom(path.parent / spec["artifacts"]["bom"])
        ctx = AuditContext(path, spec, netlist=nl, bom=bom)
        for ref in ("U1", "U201", "U202", "U203"):
            comp = nl.components[ref]
            for field, value in (("manufacturer_part", ""), ("add_into_bom", False)):
                with self.subTest(ref=ref, field=field):
                    old = getattr(comp, field)
                    setattr(comp, field, value)
                    self.assertTrue(any(f.rule_id == "BOM_COMPONENT_CONSTRAINT" and f.targets == [ref]
                                        and f.severity == Severity.ERROR for f in BomAuditor().run(ctx)))
                    setattr(comp, field, old)

    def test_core_ic_footprint_drift_freezes_repairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, case)
            spec_path, spec = load_spec(case / "spec.toml")
            net, bom, fw = (case / spec["artifacts"][key] for key in ("netlist", "bom", "firmware_config"))
            net_text = net.read_text(encoding="utf-8-sig")
            firmware = fw.read_bytes()
            conflict = firmware.replace(b"SPI2_RX_DMA_OPT 3", b"SPI2_RX_DMA_OPT 1", 1)
            self.assertNotEqual(conflict, firmware)
            with bom.open(encoding="utf-16", newline="") as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))

            # U201 和 U202 共用一行，拆分后才能单独验证每个位号的封装锁定。
            shared = next(row for row in rows if row["Designator"] == "U201,U202")
            rows.remove(shared)
            rows.extend(dict(shared, Designator=ref, Quantity="1") for ref in ("U201", "U202"))
            for ref in ("U1", "U201", "U202", "U203"):
                with self.subTest(ref=ref):
                    original = next(row["Footprint"] for row in rows if row["Designator"] == ref)
                    marker = f"DESIGNATOR\n{ref}\nFOOTPRINT\n{original}\n"
                    self.assertIn(marker, net_text)
                    net.write_text(net_text.replace(marker, marker.replace(original, "TEST_PACKAGE"), 1), encoding="utf-8")
                    with bom.open("w", encoding="utf-16", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), delimiter="\t")
                        writer.writeheader()
                        writer.writerows(dict(row, Footprint="TEST_PACKAGE") if row["Designator"] == ref else row
                                         for row in rows)
                    self.assertEqual(parse_bom(bom).by_designator[ref].footprint, "TEST_PACKAGE")
                    self.assertEqual(parse_protel_netlist(net).components[ref].footprint, "TEST_PACKAGE")
                    for dma, before in ((False, firmware), (True, conflict)):
                        with self.subTest(dma=dma):
                            fw.write_bytes(before)
                            result = run_repair_loop(spec_path, apply_safe=True, chip_card_policy="auto")
                            self.assertFalse(result.converged)
                            self.assertTrue(result.blocked_by_human_confirm)
                            self.assertEqual(result.final_report.error_count, 2 if dma else 1)
                            actions = {a.rule_id: a for a in result.remaining_actions}
                            self.assertEqual(actions["BOM_COMPONENT_CONSTRAINT"].targets, [ref])
                            self.assertEqual(actions["BOM_COMPONENT_CONSTRAINT"].original_tier, "human_confirm")
                            if dma:
                                self.assertEqual(actions["FW_DMA_CONFLICT"].original_tier, "auto_safe")
                            self.assertTrue(all(a.tier == "frozen" and not a.executable and not a.patch_meta
                                                and not a.mcp_steps for a in result.remaining_actions))
                            self.assertEqual(result.to_dict()["final_report"]["next_actions"], [])
                            self.assertFalse(result.backup_dir)
                            self.assertFalse(any(r.applied_patches for r in result.rounds))
                            self.assertEqual(fw.read_bytes(), before)

    def test_critical_feedback_bias_enable_and_ldo_connections_locked(self):
        path, spec = load_spec(H743_SPEC)
        nl = parse_protel_netlist(path.parent / spec["artifacts"]["netlist"])
        ctx = AuditContext(path, spec, netlist=nl)
        critical = {r["pin"] for r in spec["rules"]["connectivity"]["required_pin_nets"] if r.get("critical")}
        for pin in ("U201-9", "U202-9", "U201-12", "U202-12", "U201-18", "U202-18", "U203-1",
                    "U203-3", "U203-2", "U203-6", "U203-5", "U3-9", "J1-3", "U201-17", "U202-17", "U1-6"):
            with self.subTest(pin=pin):
                self.assertIn(pin, critical)
                old = nl.pin_to_net.pop(pin)
                self.assertTrue(any(f.rule_id == "CONN_REQUIRED_PIN_NET" and f.targets[0] == pin
                                    for f in ConnectivityAuditor().run(ctx)))
                nl.pin_to_net[pin] = old

    def test_fault_injection_catches_vbat_redline_and_j4_footprint_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)

            # 故障 1：把 U1-6 (VBAT) 移出 +3V3 接到 VBAT_RAW（模拟严重烧板错连）
            # 故障 2：把 J4 封装回退成旧的过孔封装 CONN-TH
            net_file = tmp_case / "outputs" / "rev1" / "H743_Rev1.net"
            text = net_file.read_text(encoding="utf-8-sig")
            self.assertIn("U1-6 ", text)
            endpoint = next(line for line in text.splitlines(keepends=True) if line.startswith("U1-6 "))
            text = text.replace(endpoint, "", 1)
            new_text = text.replace("(\nVBAT_RAW \n", "(\nVBAT_RAW \n" + endpoint, 1)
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
                spec_file.read_text(encoding="utf-8").replace(
                    'pin = "U203-1"\nnet = "+5V_SYS"', 'pin = "U203-1"\nnet = "VBAT_RAW"', 1),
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


class TestReviewRoundA(unittest.TestCase):
    """「审查」第二轮 No-Go 的三组 P0 注入场景回归。"""

    def test_p0_a1_illegal_or_duplicate_gpio_task_book_is_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)
            spec_file = tmp_case / "spec.toml"
            original = spec_file.read_text(encoding="utf-8")
            cases = {
                "越界16": ('gpio = "PE2"', 'gpio = "PE16"'),
                "越界999": ('gpio = "PE2"', 'gpio = "PE999"'),
                "前导零": ('gpio = "PE2"', 'gpio = "PE03"'),
                "端口非法": ('gpio = "PE2"', 'gpio = "PZ2"'),
                "撞活动固件宏": ('gpio = "PE2"', 'gpio = "PA9"'),
                "完全相同映射": (None, None),  # LED0 与 LED1 全同映射
            }
            for label, (old, new) in cases.items():
                with self.subTest(label=label):
                    if label == "完全相同映射":
                        text = original.replace('gpio = "PE3"\nmcu_pin = "U1-2"\nnet = "LED1_STATUS"',
                                                'gpio = "PE2"\nmcu_pin = "U1-1"\nnet = "LED0_STATUS"')
                    else:
                        text = original.replace(old, new, 1)
                    spec_file.write_text(text, encoding="utf-8")
                    report = run_audit(spec_file, online=False, only={"spec_lint"})
                    self.assertFalse(report.passed)
                    self.assertIn("SPEC_FW_MAPPING_CONFLICT", {f.rule_id for f in report.findings})
            spec_file.write_text(original, encoding="utf-8")
            report = run_audit(spec_file, online=False, only={"spec_lint"})
            self.assertTrue(report.passed)

    def test_p0_a2_supply_function_nets_short_to_ground_are_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)
            net_file = tmp_case / "outputs" / "rev1" / "H743_Rev1.net"
            original = net_file.read_text(encoding="utf-8-sig")
            scenarios = {
                "U201 VCC 短地": ("GND", "VCC_5V", "U201-8 LM76003RNPR-VCC Passive "),
                "U202 VCC 短地": ("GND", "VCC_9V", "U202-8 LM76003RNPR-VCC Passive "),
                "U201 RT 短地": ("GND", "RT_5V", "U201-10 LM76003RNPR-RT Passive "),
                "U202 RT 短地": ("GND", "RT_9V", "U202-10 LM76003RNPR-RT Passive "),
                "U1 VCAP 短地": ("GND", "VCAP_1", "U1-48 STM32H743VIT6-VCAP Passive "),
            }
            for label, (ground_net, source_net, endpoint) in scenarios.items():
                with self.subTest(label=label):
                    moved = f"(\n{source_net} \n{endpoint}\n"
                    injected = original.replace(moved, f"(\n{source_net} \n", 1)
                    self.assertNotEqual(injected, original, f"{label} 移出失败")
                    gnd_head = f"(\n{ground_net} \n"
                    injected = injected.replace(gnd_head, gnd_head + endpoint + "\n", 1)
                    net_file.write_text(injected, encoding="utf-8")
                    report = run_audit(tmp_case / "spec.toml", online=False)
                    self.assertFalse(report.passed)
                    self.assertIn("CHIP_NETLIST_SHORT_TO_GROUND", {f.rule_id for f in report.findings},
                                  [f.to_dict() for f in report.findings])
                    net_file.write_text(original, encoding="utf-8")
            report = run_audit(tmp_case / "spec.toml", online=False)
            self.assertTrue(report.passed, [f.to_dict() for f in report.findings])

    def test_p0_a2_wrong_explicit_chip_assignment_cannot_silence_redlines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)
            spec_file = tmp_case / "spec.toml"
            original = spec_file.read_text(encoding="utf-8")
            # U1 显式错配为 U203 的无逐脚规则卡片，同时断开 U1-11（VDD）
            text = original.replace('[rules.firmware]', '[chips]\nU1 = "TLV75733PDYDR"\n\n[rules.firmware]')
            net_file = tmp_case / "outputs" / "rev1" / "H743_Rev1.net"
            net_original = net_file.read_text(encoding="utf-8-sig")
            endpoint = next(line for line in net_original.splitlines(keepends=True)
                            if line.startswith("U1-11 "))
            injected = net_original.replace(endpoint, "", 1)
            self.assertNotEqual(injected, net_original)
            net_file.write_text(injected, encoding="utf-8")
            spec_file.write_text(text, encoding="utf-8")
            report = run_audit(spec_file, online=False)
            self.assertFalse(report.passed)
            rule_ids = {f.rule_id for f in report.findings}
            self.assertIn("SPEC_CHIP_ASSIGNMENT_MISMATCH", rule_ids)
            self.assertIn("CHIP_NETLIST_REQUIRED_NC", rule_ids)

            # U201 显式错配并断开 U201-31（AGND/PGND），同样必须双重阻断
            endpoint201 = next(line for line in net_original.splitlines(keepends=True)
                               if line.startswith("U201-31 "))
            injected201 = net_original.replace(endpoint201, "", 1)
            self.assertNotEqual(injected201, net_original)
            net_file.write_text(injected201, encoding="utf-8")
            spec_file.write_text(original.replace('[rules.firmware]', '[chips]\nU201 = "TLV75733PDYDR"\n\n[rules.firmware]'),
                                 encoding="utf-8")
            report = run_audit(spec_file, online=False)
            self.assertFalse(report.passed)
            rule_ids = {f.rule_id for f in report.findings}
            self.assertIn("SPEC_CHIP_ASSIGNMENT_MISMATCH", rule_ids)
            self.assertIn("CHIP_NETLIST_REQUIRED_NC", rule_ids)

    def test_p0_a3_critical_component_constraint_freezes_whole_round(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)
            # 同步篡改网表中 U1 的 PARTTYPE/Manufacturer Part（触发 critical BOM_COMPONENT_CONSTRAINT），
            # 同时注入独立固件 GPIO 漂移（若分级正确，固件补丁必须被冻结，不得写入）
            net_file = tmp_case / "outputs" / "rev1" / "H743_Rev1.net"
            net_text = net_file.read_text(encoding="utf-8-sig").replace(
                "PARTTYPE\nSTM32H743VIT6", "PARTTYPE\nSTM32H743FAKE").replace(
                "Manufacturer Part\nSTM32H743VIT6", "Manufacturer Part\nSTM32H743FAKE")
            net_file.write_text(net_text, encoding="utf-8")
            fw_file = tmp_case / "firmware" / "config_bf454_planB1.h"
            fw_text = fw_file.read_text(encoding="utf-8").replace("#define MOTOR1_PIN PE9", "#define MOTOR1_PIN PD12")
            fw_file.write_text(fw_text, encoding="utf-8")
            before_bytes = fw_file.read_bytes()

            result = run_repair_loop(tmp_case / "spec.toml", apply_safe=True, chip_card_policy="auto")
            self.assertFalse(result.converged)
            self.assertTrue(result.blocked_by_human_confirm)
            self.assertEqual(fw_file.read_bytes(), before_bytes)
            tiers = {a.rule_id: (a.tier, a.original_tier) for a in result.remaining_actions}
            # 关键器件约束异常提升为 human_confirm，并冻结整轮所有自动补丁
            self.assertEqual(tiers.get("BOM_COMPONENT_CONSTRAINT"), ("frozen", "human_confirm"))
            self.assertEqual(tiers.get("FW_GPIO_MISMATCH"), ("frozen", "auto_safe"))
            self.assertTrue(all(a.tier == "frozen" and not a.executable and not a.mcp_steps and not a.patch_meta
                                for a in result.remaining_actions))
            payload = result.to_dict()
            self.assertEqual(payload["final_report"]["next_actions"], [])

    def test_p1_structured_errors_for_malformed_firmware_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            fw = case / "config.h"
            fw.write_text("#define A 1\n", encoding="utf-8")
            spec = case / "spec.toml"
            base = ('[board]\nname = "Sandbox"\n[artifacts]\nfirmware_config = "config.h"\n'
                    '[rules.firmware]\n')
            # pin_cross_checks 非数组
            spec.write_text(base + 'pin_cross_checks = "broken"\n', encoding="utf-8")
            report = run_audit(spec, online=False, only={"spec_lint"})
            self.assertFalse(report.passed)
            self.assertIn("SPEC_FW_INVALID_PIN_CHECK", {f.rule_id for f in report.findings})
            # pin_cross_checks 数组内含非表元素
            spec.write_text(base + 'pin_cross_checks = ["oops"]\n', encoding="utf-8")
            report = run_audit(spec, online=False, only={"spec_lint"})
            self.assertFalse(report.passed)
            self.assertIn("SPEC_FW_INVALID_PIN_CHECK", {f.rule_id for f in report.findings})
            # required_defines 条目缺 name
            spec.write_text(base + 'required_defines = [{ value = "1" }]\n', encoding="utf-8")
            report = run_audit(spec, online=False, only={"spec_lint"})
            self.assertFalse(report.passed)
            self.assertIn("SPEC_FW_INVALID_DEFINE", {f.rule_id for f in report.findings})


    def test_p0_b1_explicit_chip_model_whitespace_and_alias_keep_redlines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_case = Path(tmp) / "case"
            shutil.copytree(H743_SPEC.parent, tmp_case)
            net_file = tmp_case / "outputs" / "rev1" / "H743_Rev1.net"
            original_net = net_file.read_text(encoding="utf-8-sig")
            spec_file = tmp_case / "spec.toml"
            original_spec = spec_file.read_text(encoding="utf-8")
            cases = [
                ("STM32H743VIT6", "U1", "U1-11 "),
                ("STM32H743VIT6 ", "U1", "U1-11 "),
                (" STM32H743VIT6", "U1", "U1-11 "),
                (" STM32H743VIT6 ", "U1", "U1-11 "),
                ("STM32H743", "U1", "U1-11 "),
                ("LM76003RNPR", "U201", "U201-31 "),
                ("LM76003RNPR ", "U201", "U201-31 "),
                (" LM76003RNPR ", "U201", "U201-31 "),
                ("LM76003", "U201", "U201-31 "),
            ]
            for model, ref, prefix in cases:
                with self.subTest(ref=ref, model=model):
                    endpoint = next(line for line in original_net.splitlines(keepends=True)
                                    if line.startswith(prefix))
                    net_file.write_text(original_net.replace(endpoint, "", 1), encoding="utf-8")
                    spec_file.write_text(
                        original_spec.replace('[rules.firmware]',
                                              f'[chips]\n{ref} = "{model}"\n\n[rules.firmware]'),
                        encoding="utf-8")
                    report = run_audit(spec_file, online=False)
                    self.assertFalse(report.passed)
                    self.assertIn("CHIP_NETLIST_REQUIRED_NC", {f.rule_id for f in report.findings})
                    stats = report.metrics["spec_lint"]
                    self.assertEqual(stats["chip_cards_blocking"], 3)
                    self.assertEqual(stats["chip_pins_checked"], 62)
                    net_file.write_text(original_net, encoding="utf-8")
            spec_file.write_text(original_spec, encoding="utf-8")
            self.assertTrue(run_audit(spec_file, online=False).passed)

    def test_p1_b2_allow_alias_exception_is_consistent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "board.net").write_text(
                "PROTEL NETLIST 2.0\n[\nDESIGNATOR\nU1\nFOOTPRINT\nLQFP-100\nPARTTYPE\nTESTMCU\n"
                "Manufacturer Part\nTESTMCU\nAdd into BOM\nyes\nConvert to PCB\nyes\n]\n"
                "[\nDESIGNATOR\nR1\nFOOTPRINT\nR0402\nPARTTYPE\n10k\nAdd into BOM\nyes\nConvert to PCB\nyes\n]\n"
                "(\nLED0_STATUS \nU1-1 TESTMCU-PE2 Passive \nR1-1 10k-1 Passive \n)\n",
                encoding="utf-8")
            (case / "config.h").write_text("#define LED0_PIN PE2\n#define LED1_PIN PE2\n", encoding="utf-8")
            spec = case / "spec.toml"
            for allow in (False, "second", "both"):
                with self.subTest(allow=allow):
                    first = "allow_alias = true\n" if allow == "both" else ""
                    second = "allow_alias = true\n" if allow in ("second", "both") else ""
                    spec.write_text(
                        '[board]\nname = "AliasSandbox"\n[artifacts]\nnetlist = "board.net"\n'
                        'firmware_config = "config.h"\n[rules.firmware]\nmax_dma_streams = 16\n'
                        '[[rules.firmware.pin_cross_checks]]\nmacro = "LED0_PIN"\ngpio = "PE2"\n'
                        'mcu_pin = "U1-1"\nnet = "LED0_STATUS"\n' + first +
                        '[[rules.firmware.pin_cross_checks]]\nmacro = "LED1_PIN"\ngpio = "PE2"\n'
                        'mcu_pin = "U1-1"\nnet = "LED0_STATUS"\n' + second,
                        encoding="utf-8")
                    report = run_audit(spec, online=False)
                    ids = {f.rule_id for f in report.findings}
                    if allow:
                        self.assertTrue(report.passed, [f.to_dict() for f in report.findings])
                        self.assertNotIn("SPEC_FW_MAPPING_CONFLICT", ids)
                        self.assertNotIn("FW_GPIO_SHARED", ids)
                    else:
                        self.assertFalse(report.passed)
                        self.assertIn("SPEC_FW_MAPPING_CONFLICT", ids)
                        self.assertIn("FW_GPIO_SHARED", ids)


if __name__ == "__main__":
    unittest.main()
