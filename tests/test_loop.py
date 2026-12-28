"""Spec2Board-Loop V0.3 沙盒自动修复闭环测试。"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from spec2board.atomic import atomic_write
from spec2board.cli import main as cli_main
from spec2board.engine import run_audit
from spec2board.loop import plan_repairs, run_repair_loop
from spec2board.parsers import parse_betaflight_config

REPO_ROOT = Path(__file__).resolve().parents[1]
H743_SPEC = REPO_ROOT / "cases" / "h743-fpv-fc" / "spec.toml"


class TestRepairLoop(unittest.TestCase):
    def test_auto_safe_loop_converges_from_3_errors_to_pass_in_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp) / "h743_sandbox"
            shutil.copytree(H743_SPEC.parent, sandbox)

            # 在隔离沙盒中故意制造 3 个固件/硬件对账错误：
            # 1) MOTOR1_PIN 从 PE9 漂移到 PD12
            # 2) SPI2_RX_DMA_OPT 从 3 改成 1（与 SPI1_RX_DMA_OPT=1 撞车）
            # 3) DEFAULT_VOLTAGE_METER_SCALE 从 174 改错成 150
            fw_file = sandbox / "firmware" / "config_bf454_planB1.h"
            text = fw_file.read_text(encoding="utf-8")
            text = text.replace("#define MOTOR1_PIN PE9", "#define MOTOR1_PIN PD12", 1)
            text = text.replace("#define SPI2_RX_DMA_OPT 3", "#define SPI2_RX_DMA_OPT 1", 1)
            text = text.replace(
                "#define DEFAULT_VOLTAGE_METER_SCALE 174",
                "#define DEFAULT_VOLTAGE_METER_SCALE 150",
                1,
            )
            fw_file.write_text(text, encoding="utf-8")

            spec_file = sandbox / "spec.toml"

            # 先跑只读 dry-run：不改文件，应识别出 3 条 auto_safe 动作
            dry = run_repair_loop(spec_file, apply_safe=False, chip_card_policy="auto")
            self.assertFalse(dry.converged)
            self.assertEqual(dry.final_report.error_count, 3)
            self.assertEqual([a.tier for a in dry.remaining_actions], ["auto_safe", "auto_safe", "auto_safe"])

            # 再跑 --apply-safe：自动备份 -> 自动修复 3 项 -> 自动复检收敛到 0 错误 PASS
            applied = run_repair_loop(spec_file, apply_safe=True, max_rounds=3, chip_card_policy="auto")
            self.assertTrue(applied.converged, applied.to_dict())
            self.assertEqual(applied.final_report.error_count, 0)
            self.assertEqual([r.errors for r in applied.rounds], [3, 0])
            self.assertEqual(len(applied.rounds[0].applied_patches), 3)
            self.assertTrue(Path(applied.backup_dir).is_dir())

            # 验证沙盒里的固件已被修回正确值，且不会污染真实仓库
            fixed_text = fw_file.read_text(encoding="utf-8")
            self.assertIn("#define MOTOR1_PIN PE9", fixed_text)
            self.assertIn("#define DEFAULT_VOLTAGE_METER_SCALE 174", fixed_text)
            stream = parse_betaflight_config(fw_file).dma_options["SPI2_RX_DMA_OPT"]
            self.assertEqual(stream, 3)
            self.assertIn(stream, range(1, 16))

    def test_high_risk_overvoltage_redline_never_auto_modified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp) / "h743_redline"
            shutil.copytree(H743_SPEC.parent, sandbox)

            # 故意把 U1-6 (VBAT, 3.6V max) 接到 VBAT_RAW (26V)
            net_file = sandbox / "outputs" / "rev1" / "H743_Rev1.net"
            text = net_file.read_text(encoding="utf-8-sig")
            endpoint = next(line for line in text.splitlines(keepends=True) if line.startswith("U1-6 "))
            text = text.replace(endpoint, "", 1)
            text = text.replace("(\nVBAT_RAW \n", "(\nVBAT_RAW \n" + endpoint, 1)
            self.assertEqual(text.count(endpoint), 1)
            net_file.write_text(text, encoding="utf-8")
            before_bytes = net_file.read_bytes()

            res = run_repair_loop(sandbox / "spec.toml", apply_safe=True, chip_card_policy="auto")
            self.assertFalse(res.converged)
            # 网表绝不能被自动脚本盲目改写
            self.assertEqual(net_file.read_bytes(), before_bytes)
            tiers = {a.rule_id: a.tier for a in res.remaining_actions}
            self.assertEqual(tiers.get("CHIP_NETLIST_OVERVOLTAGE"), "frozen")
            self.assertEqual(tiers.get("CONN_FORBIDDEN_PIN_NET"), "frozen")
            self.assertEqual(tiers.get("CONN_REQUIRED_PIN_NET"), "frozen")
            self.assertTrue(res.to_dict()["blocked_by_human_confirm"])
            self.assertNotIn("eda_schematic", res.to_dict()["agent_prompt"])
            self.assertTrue(all(not a.mcp_steps for a in res.remaining_actions))

    def test_cli_loop_json_output_on_clean_h743_case(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "loop.json"
            rc = cli_main(
                ["loop", str(H743_SPEC), "--format", "json", "--non-interactive", "--out", str(out_json)]
            )
            self.assertEqual(rc, 0)
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(payload["converged"])
            self.assertEqual(payload["error_trajectory"], [0])
            self.assertFalse(payload["blocked_by_human_confirm"])
            self.assertEqual(payload["final_report"], run_audit(H743_SPEC).to_dict())
            self.assertTrue(any(f["waived"] for f in payload["final_report"]["findings"]))


class TestLoopSafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="loop test ")
        self.addCleanup(tmp.cleanup)
        self.spec = Path(tmp.name) / "board.toml"
        self.fw = self.spec.with_name("config.h")
        self.spec.write_text(
            '[board]\nname="Sandbox"\n[artifacts]\nfirmware_config="config.h"\n'
            '[rules.firmware]\nmax_dma_streams=16\nreserved_dma_streams=[0]\n'
            '[[rules.firmware.required_defines]]\nname="A"\nvalue="11"\n'
            '[[rules.firmware.required_defines]]\nname="B"\nvalue="22"\n', encoding="utf-8")
        self.original = b"\xef\xbb\xbf#define A 1 // old\r\n\r\n#define B 2\r\n"
        self.fw.write_bytes(self.original)

    def apply(self, **kwargs):
        return run_repair_loop(self.spec, apply_safe=True, **kwargs)

    def assert_rollback(self, result):
        self.assertFalse(result.converged)
        self.assertEqual(self.fw.read_bytes(), self.original)
        self.assertEqual((Path(result.backup_dir) / "0_config.h").read_bytes(), self.original)
        self.assertEqual(result.to_dict()["error_trajectory"], [2])
        self.assertEqual(result.final_report.error_count, 2)
        self.assertTrue(result.rounds[-1].rolled_back)
        self.assertFalse(result.rounds[-1].applied_patches)
        self.assertTrue(result.rounds[-1].stop_reason)

    def test_reserved_zero_is_error_and_repaired_to_three(self):
        self.fw.write_bytes(self.original + b"#define SPI1_RX_DMA_OPT 1\r\n#define SPI1_TX_DMA_OPT 2\r\n"
                            b"#define SPI2_RX_DMA_OPT (0) // keep\r\n")
        before = run_repair_loop(self.spec)
        self.assertIn("FW_DMA_CONFLICT", {a.rule_id for a in before.remaining_actions})
        result = self.apply(max_rounds=1)
        self.assertTrue(result.converged, result.to_dict())
        self.assertEqual(result.to_dict()["error_trajectory"], [3, 0])
        self.assertEqual(parse_betaflight_config(self.fw).dma_options["SPI2_RX_DMA_OPT"], 3)
        self.assertIn(b"SPI2_RX_DMA_OPT 3 // keep\r\n", self.fw.read_bytes())

    def test_two_conflicts_do_not_claim_the_same_free_stream(self):
        self.fw.write_bytes(self.original + b"#define X_DMA_OPT 0\n#define Y_DMA_OPT 1\n#define Z_DMA_OPT 1\n")
        self.assertTrue(self.apply().converged)
        self.assertEqual(parse_betaflight_config(self.fw).dma_options,
                         {"X_DMA_OPT": 2, "Y_DMA_OPT": 1, "Z_DMA_OPT": 3})

    def test_external_edit_before_replacement_is_preserved(self):
        def edit_after_backup(path, original, spec):
            folder = _backup_file(path, original, spec)
            path.write_bytes(b"external edit")
            return folder

        from spec2board.loop import _backup_file
        with patch("spec2board.loop._backup_file", side_effect=edit_after_backup):
            result = self.apply()
        self.assertEqual(self.fw.read_bytes(), b"external edit")
        self.assertFalse(result.converged)
        self.assertIn("备份后检测到外部编辑", result.rounds[-1].stop_reason)
        self.assertEqual((Path(result.backup_dir) / "0_config.h").read_bytes(), self.original)

    def test_external_edit_during_reaudit_is_preserved_without_rollback_overwrite(self):
        before = run_audit(self.spec)
        calls = 0
        def edit_during_recheck(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.fw.write_bytes(b"external edit")
            return before

        with patch("spec2board.loop.run_audit", side_effect=edit_during_recheck):
            result = self.apply()
        self.assertEqual(self.fw.read_bytes(), b"external edit")
        self.assertFalse(result.rollback_failed)
        self.assertFalse(result.to_dict()["rollback_failed"])
        self.assertFalse(result.converged)
        self.assertIn("外部编辑", result.rounds[-1].stop_reason)
        self.assertNotIn("PASS", result.to_dict()["status"])

    def test_rollback_failure_is_structured_and_nonzero(self):
        before = run_audit(self.spec)
        atomic_count = 0
        def fail_rollback(path, data):
            nonlocal atomic_count
            atomic_count += 1
            if atomic_count == 2:
                raise PermissionError("rollback denied")
            atomic_write(path, data)

        with patch("spec2board.loop.run_audit", side_effect=[before, before]), \
                patch("spec2board.loop.atomic_write", side_effect=fail_rollback):
            result = self.apply()
        self.assertTrue(result.rollback_failed)
        self.assertTrue(result.to_dict()["rollback_failed"])
        self.assertIn("人工从备份目录恢复", result.rounds[-1].stop_reason)
        self.assertIn(result.backup_dir, result.rounds[-1].stop_reason)
        self.assertFalse(result.converged)
        self.fw.write_bytes(self.original)
        atomic_count = 0
        with patch("spec2board.loop.run_audit", side_effect=[before, before]), \
                patch("spec2board.loop.atomic_write", side_effect=fail_rollback):
            self.assertNotEqual(cli_main(["loop", str(self.spec), "--apply-safe", "--non-interactive"]), 0)

    def test_write_failure_after_replacement_restores_bytes(self):
        def write_then_fail(path, data):
            atomic_write(path, data)
            if data != self.original:
                raise OSError("failed after replace")

        with patch("spec2board.loop.atomic_write", side_effect=write_then_fail):
            self.assert_rollback(self.apply())

    def test_reaudit_exception_restores_bytes(self):
        before = run_audit(self.spec)
        with patch("spec2board.loop.run_audit", side_effect=[before, RuntimeError("recheck")]) as audit:
            self.assert_rollback(self.apply())
            self.assertEqual(audit.call_count, 2)

    def test_second_patch_failure_never_writes_first(self):
        from spec2board.loop import _apply_firmware_patch

        def fail_on_second(text, action, rules):
            if action.targets == ["B"]:
                raise ValueError("invalid second patch")
            return _apply_firmware_patch(text, action, rules)

        with patch("spec2board.loop._apply_firmware_patch", side_effect=fail_on_second), \
                patch("spec2board.loop.atomic_write") as write:
            result = self.apply()
            write.assert_not_called()
        self.assertIn("invalid second patch", result.rounds[-1].stop_reason)
        self.assertEqual(self.fw.read_bytes(), self.original)
        self.assertFalse(result.backup_dir)

    def test_no_progress_stops_after_one_attempt(self):
        before = run_audit(self.spec)
        with patch("spec2board.loop.run_audit", return_value=before) as audit:
            result = self.apply()
            self.assert_rollback(result)
            self.assertEqual(audit.call_count, 2)
            self.assertIn("未减少", result.rounds[-1].stop_reason)

    def test_fewer_errors_with_new_target_or_rule_still_rolls_back(self):
        before = run_audit(self.spec)
        first = before.findings[0]
        for new in (replace(first, targets=["C"]), replace(first, rule_id="FW_OTHER")):
            with self.subTest(new=new):
                after = replace(before, findings=[new])
                self.assertLess(after.error_count, before.error_count)
                with patch("spec2board.loop.run_audit", side_effect=[before, after]):
                    result = self.apply()
                self.assert_rollback(result)
                self.assertIn("新的阻断错误", result.rounds[-1].stop_reason)

    def test_no_convergence_with_skipped_required_domain(self):
        fake = replace(run_audit(self.spec), findings=[], executed_auditors=["spec_lint"])
        with patch("spec2board.loop.run_audit", return_value=fake):
            result = self.apply()
        self.assertFalse(result.converged)
        self.assertEqual(result.remaining_actions[0].rule_id, "ENGINE_INCOMPLETE_AUDIT")

    def test_partial_progress_at_round_limit_includes_final_audit(self):
        before = run_audit(self.spec)
        after = replace(before, findings=before.findings[:1])
        with patch("spec2board.loop.run_audit", side_effect=[before, after]):
            result = self.apply(max_rounds=1)
        self.assertEqual(result.to_dict()["error_trajectory"], [2, 1])
        self.assertEqual(result.rounds[-1].errors, result.final_report.error_count)
        self.assertIs(result.final_report, after)
        self.assertFalse(result.converged)

    def test_reject_nonpositive_round_limits_in_api_and_cli(self):
        for count in (0, -1):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    self.apply(max_rounds=count)
                rc = cli_main(["loop", str(self.spec), "--max-rounds", str(count), "--apply-safe", "--non-interactive"])
                self.assertNotEqual(rc, 0)
                self.assertEqual(self.fw.read_bytes(), self.original)

    def test_only_unknown_names_are_blocking_even_with_a_valid_name(self):
        output = self.spec.with_suffix(".json")
        for only in ("firmwrae", "spec_lint,firmwrae"):
            with self.subTest(only=only):
                rc = cli_main(["check", str(self.spec), "--only", only, "--format", "json", "--out", str(output)])
                self.assertNotEqual(rc, 0)
                payload = json.loads(output.read_text(encoding="utf-8"))
                self.assertEqual(payload["status"], "FAIL")
                self.assertIn("firmwrae", payload["findings"][0]["targets"])

    def test_empty_or_inapplicable_selection_cannot_pass(self):
        for options in ({"auditors": []}, {"only": set()}, {"only": {"connectivity"}}):
            with self.subTest(options=options):
                report = run_audit(self.spec, **options)
                self.assertFalse(report.passed)
                self.assertEqual(report.executed_auditors, [])
                self.assertEqual(report.findings[0].rule_id, "ENGINE_NO_AUDITORS")

    def test_cli_disables_option_abbreviations_and_reports_version(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from spec2board import __version__
        from spec2board.cli import _build_parser
        self.assertEqual(__version__, "0.3.0")
        self.assertEqual(_build_parser().parse_args(["loop", str(self.spec), "--apply-safe"]).apply_safe, True)
        for prefix in ("--ap", "--apply"):
            error = None
            with self.subTest(prefix=prefix), redirect_stderr(StringIO()):
                try:
                    _build_parser().parse_args(["loop", str(self.spec), prefix])
                except SystemExit as exc:
                    error = exc
            self.assertIsNotNone(error)
            self.assertEqual(error.code, 2)

    def test_init_spec_quotes_and_validates_name(self):
        from spec2board.spec import load_spec
        path = self.spec.with_name("safe-name.toml")
        self.assertEqual(cli_main(["init-spec", str(path), "--name", 'safe"\\\n[evil]\t']), 0)
        _, data = load_spec(path)
        self.assertEqual(data["board"]["name"], 'safe"\\\n[evil]\t')

    def test_template_and_legacy_board_policy_with_cli_override(self):
        new = self.spec.with_name("template.toml")
        self.assertEqual(cli_main(["init-spec", str(new)]), 0)
        template = new.read_text(encoding="utf-8")
        self.assertLess(template.index("# chip_card_policy"), template.index("[board]"))
        original = self.spec.read_text(encoding="utf-8")
        legacy = original.replace("[board]", '[board]\nchip_card_policy="strict"')
        self.spec.write_text(legacy, encoding="utf-8")
        self.assertEqual(run_audit(self.spec).metrics["spec_lint"]["card_policy"], "strict")
        output = new.with_suffix(".json")
        for flag, expected in (([], "strict"), (["--auto-cards"], "auto")):
            cli_main(["loop", str(self.spec), "--format", "json", "--out", str(output), *flag])
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["final_report"]["metrics"]["spec_lint"]["card_policy"], expected)
        self.spec.write_text('chip_card_policy="auto"\n' + legacy, encoding="utf-8")
        self.assertEqual(run_audit(self.spec).metrics["spec_lint"]["card_policy"], "auto")

    def test_spec_conflict_freezes_unrelated_safe_actions(self):
        with self.spec.open("a", encoding="utf-8") as handle:
            handle.write('[rules.bom]\nexpected_populated=["U2"]\nexpected_dnp=["U2"]\n')
        result = self.apply()
        self.assertEqual(self.fw.read_bytes(), self.original)
        self.assertTrue(result.blocked_by_human_confirm)
        self.assertFalse(result.backup_dir)
        self.assertEqual([a.domain for a in result.remaining_actions][-3:], ["spec", "firmware", "firmware"])
        self.assertTrue(all(a.tier == "frozen" for a in result.remaining_actions))
        self.assertEqual([a.original_tier for a in result.remaining_actions][-3:], ["human_confirm", "auto_safe", "auto_safe"])
        self.assertTrue(all(not a.executable and not a.mcp_steps and not a.patch_meta for a in result.remaining_actions))
        payload = result.to_dict()
        self.assertTrue(payload["blocked_by_human_confirm"])
        self.assertEqual(payload["final_report"]["next_actions"], [])
        self.assertTrue(payload["final_report"]["findings"])
        self.assertIn("暂停", payload["agent_prompt"])

    def test_blocked_json_hides_actionable_next_actions(self):
        with self.spec.open("a", encoding="utf-8") as handle:
            handle.write('[rules.bom]\nexpected_populated=["U2"]\nexpected_dnp=["U2"]\n')
        output = self.spec.with_suffix(".json")
        rc = cli_main(["loop", str(self.spec), "--apply-safe", "--format", "json", "--out", str(output)])
        self.assertNotEqual(rc, 0)
        data = json.loads(output.read_text(encoding="utf-8"))
        self.assertTrue(data["blocked_by_human_confirm"])
        self.assertEqual(data["final_report"]["next_actions"], [])
        self.assertTrue(data["final_report"]["findings"])
        self.assertTrue(all(not a["executable"] and a["tier"] == "frozen" and not a["mcp_steps"]
                            for a in data["remaining_actions"]))

    def test_out_cannot_replace_spec_or_input_artifacts(self):
        self.spec.write_text('[board]\nname="Sandbox"\n[artifacts]\nfirmware_config="config.h"\n'
                             '[rules.firmware]\nmax_dma_streams=16\n[[rules.firmware.required_defines]]\nname="A"\nvalue="11"\n', encoding="utf-8")
        for command in ("check", "loop"):
            for target in (self.spec, self.fw):
                with self.subTest(command=command, target=target):
                    before = target.read_bytes()
                    rc = cli_main([command, str(self.spec), "--format", "json", "--out", str(target)])
                    self.assertNotEqual(rc, 0)
                    self.assertEqual(target.read_bytes(), before)
        output_inside = self.spec.parent / "project" / "file.json"
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace('firmware_config="config.h"', 'eprj3="project"'), encoding="utf-8")
        output_inside.parent.mkdir()
        (output_inside.parent / "project.eprj3").write_text("{}", encoding="utf-8")
        before = (output_inside.parent / "project.eprj3").read_bytes()
        self.assertNotEqual(cli_main(["check", str(self.spec), "--format", "json", "--out", str(output_inside)]), 0)
        self.assertEqual((output_inside.parent / "project.eprj3").read_bytes(), before)

    def test_atomic_write_rejects_read_only_and_cleanup_does_not_mask_error(self):
        import os
        import stat
        file = self.fw
        file.write_bytes(b"keep")
        old = file.stat().st_mode
        try:
            file.chmod(old & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
            with self.assertRaises(PermissionError):
                atomic_write(file, b"overwrite")
            self.assertEqual(file.read_bytes(), b"keep")
        finally:
            file.chmod(old)
        with patch("spec2board.atomic.Path.unlink", side_effect=OSError("cleanup")):
            with self.assertRaises(PermissionError):
                with patch("spec2board.atomic.Path.replace", side_effect=PermissionError("replace")):
                    atomic_write(file, b"new")
        self.assertEqual(file.read_bytes(), b"keep")

    def test_critical_pin_without_chip_card_is_human_confirm(self):
        net = self.spec.with_name("board.net")
        net.write_text("PROTEL NETLIST 2.0\n[\nDESIGNATOR\nU9\n]\n(\nSIG\nU9-1\nR1-1\n)", encoding="utf-8")
        self.spec.write_text('[board]\nname="Sandbox"\n[artifacts]\nnetlist="board.net"\nfirmware_config="config.h"\n'
                             '[rules.connectivity]\nrequired_components=["U9"]\n'
                             '[[rules.connectivity.required_pin_nets]]\npin="U9-1"\nnet="GND"\ncritical=true\n'
                             '[rules.firmware]\nmax_dma_streams=16\nreserved_dma_streams=[0]\n'
                             '[[rules.firmware.required_defines]]\nname="A"\nvalue="1"\n', encoding="utf-8")
        result = self.apply()
        self.assertFalse(result.converged)
        self.assertTrue(result.blocked_by_human_confirm)
        self.assertEqual(self.fw.read_bytes(), self.original)

    def test_missing_file_routes_to_artifact_not_schematic(self):
        missing = self.fw.with_name("missing.h")
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace("config.h", "missing.h"), encoding="utf-8")
        result = self.apply()
        action, = result.remaining_actions
        self.assertEqual(action.domain, "artifact")
        self.assertEqual(action.target_file, str(missing))
        self.assertNotEqual(action.tier, "agent_mcp")
        self.assertFalse(action.mcp_steps)
        self.assertIn(f'check "{self.spec}"', result.to_dict()["agent_prompt"])

    def test_schematic_ticket_contains_quoted_actual_spec(self):
        report = run_audit(self.spec)
        finding = replace(report.findings[0], rule_id="CONN_REQUIRED_PIN_NET", auditor="connectivity", targets=["U1-5", "GND"])
        action, = plan_repairs(replace(report, findings=[finding]), self.spec)
        self.assertEqual(action.tier, "agent_mcp")
        self.assertIn(f'check "{self.spec}"', action.mcp_steps[-1])

    def test_same_pin_promoted_even_when_secondary_target(self):
        report = run_audit(self.spec)
        signal = replace(report.findings[0], rule_id="FW_HW_NET_MISMATCH", targets=["MOTOR1_PIN", "U1-39", "M1"])
        danger = replace(signal, rule_id="CHIP_NETLIST_OVERVOLTAGE", targets=["U1-39", "+9V", "MCU"])
        actions = plan_repairs(replace(report, findings=[signal, danger]), self.spec)
        self.assertEqual([a.tier for a in actions], ["frozen"] * 2)
        self.assertFalse(any(a.mcp_steps for a in actions))

    def test_macro_in_condition_cannot_auto_patch_and_active_error_blocks(self):
        self.fw.write_bytes(b"#define A 1\n#define B 22\n#if A\n#error invalid config\n#endif\n")
        result = self.apply()
        self.assertFalse(result.converged)
        self.assertIn("FW_ERROR", {a.rule_id for a in result.remaining_actions})
        self.assertEqual(self.fw.read_bytes(), b"#define A 1\n#define B 22\n#if A\n#error invalid config\n#endif\n")
        self.fw.write_bytes(b"#define A 0\n#define B 22\n#if definedBOARD\n#error selected\n#endif\n")
        result = self.apply()
        self.assertFalse(result.converged)
        self.assertEqual(self.fw.read_bytes(), b"#define A 0\n#define B 22\n#if definedBOARD\n#error selected\n#endif\n")

    def test_active_include_blocks_safe_patch(self):
        source = b'#define A 1\n#define B 22\n#include "board.h"\n'
        self.fw.write_bytes(source)
        result = self.apply()
        self.assertFalse(result.converged)
        self.assertEqual(self.fw.read_bytes(), source)

    def test_conflicting_safe_and_schematic_actions_freeze_same_pin(self):
        report = run_audit(self.spec)
        schematic = replace(report.findings[0], rule_id="CONN_REQUIRED_PIN_NET", targets=["U1-6", "+3V3"])
        hardware = replace(schematic, rule_id="FW_HW_NET_MISMATCH", targets=["A", "U1-6", "+3V3"])
        actions = plan_repairs(replace(report, findings=[report.findings[0], schematic, hardware]), self.spec)
        self.assertEqual([a.tier for a in actions], ["frozen"] * 3)
        self.assertFalse(any(a.mcp_steps or a.patch_meta for a in actions))

    def test_conditional_repeated_and_undefined_macros_are_manual(self):
        for code in ("#if 0\n#define A 11\n#endif", "#ifdef X\n#define A 11\n#else\n#define A 1\n#endif",
                     "#define A 1\n#define A 1", "#define A 1\n#undef A", "#if 1\n#define A 1\n#endif"):
            with self.subTest(code=code):
                raw = (code + "\n#define B 22\n").encode()
                self.fw.write_bytes(raw)
                result = self.apply()
                action, = result.remaining_actions
                self.assertEqual((action.tier, action.domain), ("frozen", "firmware"))
                self.assertFalse(action.patch_meta or action.mcp_steps)
                self.assertEqual(self.fw.read_bytes(), raw)

    def test_conditional_dma_owner_is_not_auto_safe(self):
        raw = b"#define A 11\n#define B 22\n#if 1\n#define SPI_DMA_OPT 0\n#endif\n"
        self.fw.write_bytes(raw)
        action, = self.apply().remaining_actions
        self.assertEqual((action.tier, action.original_tier), ("frozen", "human_confirm"))
        self.assertEqual(self.fw.read_bytes(), raw)

    def test_patch_preserves_encoding_line_endings_comments_and_blank_lines(self):
        source = ("/*\r\n#define A 99\r\n*/\r\n\r\n\t# define A\t1   // 注释\r\n"
                  "\n#define B 22 /* untouched */")
        for encoding in ("utf-8-sig", "utf-8", "utf-16", "gbk"):
            with self.subTest(encoding=encoding):
                self.fw.write_bytes(source.encode(encoding))
                result = self.apply()
                self.assertTrue(result.converged, result.to_dict())
                self.assertEqual(self.fw.read_bytes(), source.replace("A\t1 ", "A\t11 ").encode(encoding))

    def test_missing_define_is_appended_using_existing_newlines(self):
        self.fw.write_bytes(b"#define A 11\r\n// untouched")
        self.assertTrue(self.apply().converged)
        self.assertEqual(self.fw.read_bytes(), b"#define A 11\r\n// untouched\r\n#define B 22\r\n")

    def test_invalid_gpio_spec_never_generates_auto_safe_gpio_patch(self):
        self.fw.write_bytes(b"#define A 11\n#define B 22\n#define LED0_PIN PE2\n")
        self.spec.write_text(
            '[board]\nname="Sandbox"\n[artifacts]\nfirmware_config="config.h"\n'
            '[rules.firmware]\nmax_dma_streams=16\n'
            '[[rules.firmware.required_defines]]\nname="A"\nvalue="11"\n'
            '[[rules.firmware.pin_cross_checks]]\nmacro="LED0_PIN"\ngpio="PE16"\nmcu_pin="U1-1"\nnet="LED0"\n',
            encoding="utf-8")
        before = self.fw.read_bytes()
        result = self.apply()
        self.assertFalse(result.converged)
        self.assertEqual(self.fw.read_bytes(), before)
        tiers = {a.rule_id: a.tier for a in result.remaining_actions}
        self.assertNotEqual(tiers.get("FW_GPIO_MISMATCH"), "auto_safe")
        self.assertTrue(result.blocked_by_human_confirm)
        self.assertIn("SPEC_FW_MAPPING_CONFLICT", tiers)

    def test_active_firmware_gpio_shared_or_invalid_is_error(self):
        self.fw.write_bytes(b"#define A 11\n#define B 22\n#define LED0_PIN PA9\n#define UART1_TX_PIN PA9\n"
                            b"#define GOOD_PIN PE2\n")
        report = run_audit(self.spec)
        rule_ids = {f.rule_id for f in report.findings}
        self.assertIn("FW_GPIO_SHARED", rule_ids)
        self.fw.write_bytes(b"#define A 11\n#define B 22\n#define LED0_PIN PE16\n")
        report = run_audit(self.spec)
        self.assertIn("FW_GPIO_INVALID", {f.rule_id for f in report.findings})

    def test_truncated_utf16_firmware_loop_reports_artifact_error_without_crash(self):
        self.fw.write_bytes(b"\xff\xfe" + "abc".encode("utf-16-le")[:-1])
        report = run_audit(self.spec)
        self.assertFalse(report.passed)
        self.assertIn("ARTIFACT_PARSE_FAILED", {f.rule_id for f in report.findings})
        result = run_repair_loop(self.spec, apply_safe=True)
        self.assertFalse(result.converged)
        action = next(a for a in result.remaining_actions if a.rule_id == "ARTIFACT_PARSE_FAILED")
        self.assertEqual(action.domain, "artifact")
        self.assertEqual(action.target_file, str(self.fw.resolve()))

    def test_artifact_undeclared_ticket_points_to_spec(self):
        self.spec.write_text(
            '[board]\nname="Sandbox"\n[artifacts]\nfirmware_config="config.h"\n'
            '[rules.bom]\nexpected_populated=[]\n', encoding="utf-8")
        report = run_audit(self.spec)
        self.assertFalse(report.passed)
        actions = plan_repairs(report, self.spec)
        undeclared = [a for a in actions if a.rule_id == "ARTIFACT_UNDECLARED"]
        self.assertTrue(undeclared)
        for action in undeclared:
            self.assertEqual(action.domain, "artifact")
            self.assertEqual(action.target_file, str(self.spec.resolve()))

    def test_loop_out_protection_runs_before_any_repair_write(self):
        before = self.fw.read_bytes()
        rc = cli_main(["loop", str(self.spec), "--apply-safe", "--non-interactive", "--out", str(self.fw)])
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.fw.read_bytes(), before)
        self.assertFalse(any(p.name.startswith("0_") for p in self.fw.parent.iterdir()))

    def test_init_spec_template_rails_include_min_v(self):
        import tomllib
        path = self.spec.with_name("template-rails.toml")
        self.assertEqual(cli_main(["init-spec", str(path)]), 0)
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        for rail in ("VBAT_RAW", "+5V_SYS", "+3V3", "GND"):
            with self.subTest(rail=rail):
                self.assertIn("min_v", data["rails"][rail])
                self.assertIn("max_v", data["rails"][rail])
                self.assertLessEqual(data["rails"][rail]["min_v"], data["rails"][rail]["max_v"])


    def test_physical_pin_label_mismatch_blocks_gpio_auto_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp) / "h743_label"
            shutil.copytree(H743_SPEC.parent, sandbox)
            spec_file = sandbox / "spec.toml"
            text = spec_file.read_text(encoding="utf-8")
            updated = text.replace('macro = "LED0_PIN"\ngpio = "PE2"', 'macro = "LED0_PIN"\ngpio = "PD12"')
            self.assertNotEqual(updated, text)
            spec_file.write_text(updated, encoding="utf-8")
            fw_file = sandbox / "firmware" / "config_bf454_planB1.h"
            before = fw_file.read_bytes()
            report = run_audit(spec_file, online=False)
            self.assertFalse(report.passed)
            ids = {f.rule_id for f in report.findings}
            self.assertIn("SPEC_FW_MAPPING_CONFLICT", ids)
            self.assertIn("FW_GPIO_PIN_MISMATCH", ids)
            result = run_repair_loop(spec_file, apply_safe=True, chip_card_policy="auto")
            self.assertFalse(result.converged)
            self.assertEqual(fw_file.read_bytes(), before)
            self.assertTrue(result.blocked_by_human_confirm)
            action = next(a for a in result.remaining_actions if a.rule_id == "FW_GPIO_MISMATCH")
            self.assertEqual((action.tier, action.original_tier), ("frozen", "human_confirm"))
            self.assertFalse(action.patch_meta)

    def test_unconfirmed_physical_mapping_degrades_to_human_confirm(self):
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp) / "h743_unknown_label"
            shutil.copytree(H743_SPEC.parent, sandbox)
            net_file = sandbox / "outputs" / "rev1" / "H743_Rev1.net"
            text = net_file.read_text(encoding="utf-8-sig")
            updated = text.replace("U1-39 STM32H743VIT6-PE9 Passive", "U1-39 STM32H743VIT6-NC Passive")
            self.assertNotEqual(updated, text)
            net_file.write_text(updated, encoding="utf-8")
            fw_file = sandbox / "firmware" / "config_bf454_planB1.h"
            fw_file.write_text(fw_file.read_text(encoding="utf-8").replace(
                "#define MOTOR1_PIN PE9", "#define MOTOR1_PIN PD12"), encoding="utf-8")
            before = fw_file.read_bytes()
            report = run_audit(sandbox / "spec.toml", online=False)
            self.assertIn("FW_GPIO_MISMATCH", {f.rule_id for f in report.findings})
            self.assertNotIn("SPEC_FW_MAPPING_CONFLICT", {f.rule_id for f in report.findings})
            result = run_repair_loop(sandbox / "spec.toml", apply_safe=True, chip_card_policy="auto")
            self.assertFalse(result.converged)
            self.assertEqual(fw_file.read_bytes(), before)
            action = next(a for a in result.remaining_actions if a.rule_id == "FW_GPIO_MISMATCH")
            self.assertEqual((action.tier, action.original_tier), ("frozen", "human_confirm"))
            self.assertTrue(result.blocked_by_human_confirm)

    def test_malformed_required_defines_full_check_and_loop_are_structured(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "config.h").write_text(
                "#define A 1\n#define SPI1_RX_DMA_OPT 1\n#define SPI1_TX_DMA_OPT 1\n", encoding="utf-8")
            spec = case / "spec.toml"
            out = case / "out.json"
            forms = [
                'required_defines = [{ value = "1" }]',
                'required_defines = ["oops"]',
                'required_defines = "broken"',
                'required_defines = [0]',
            ]
            for form in forms:
                with self.subTest(form=form):
                    spec.write_text(
                        '[board]\nname = "Sandbox"\n[artifacts]\nfirmware_config = "config.h"\n'
                        '[rules.firmware]\nmax_dma_streams = 16\nreserved_dma_streams = [0]\n' + form + "\n",
                        encoding="utf-8")
                    rc = cli_main(["check", str(spec), "--format", "json", "--non-interactive", "--out", str(out)])
                    self.assertNotEqual(rc, 0)
                    payload = json.loads(out.read_text(encoding="utf-8"))
                    self.assertEqual(payload["status"], "FAIL")
                    self.assertIn("SPEC_FW_INVALID_DEFINE", {f["rule_id"] for f in payload["findings"]})
                    rc = cli_main(["loop", str(spec), "--format", "json", "--non-interactive", "--out", str(out)])
                    self.assertNotEqual(rc, 0)
                    payload = json.loads(out.read_text(encoding="utf-8"))
                    self.assertFalse(payload["converged"])
                    self.assertIn("SPEC_FW_INVALID_DEFINE", {a["rule_id"] for a in payload["remaining_actions"]})


if __name__ == "__main__":
    unittest.main()
