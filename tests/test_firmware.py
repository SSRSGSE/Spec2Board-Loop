import unittest
from pathlib import Path

from spec2board.auditors.firmware_audit import FirmwareAuditor, dma_layout
from spec2board.models import AuditContext, Severity
from spec2board.parsers.firmware import decode_firmware, parse_firmware_text
from spec2board.spec import load_spec

SPEC = Path(__file__).resolve().parents[1] / "cases/h743-fpv-fc/spec.toml"


class FirmwareChecks(unittest.TestCase):
    def setUp(self):
        _, self.spec = load_spec(SPEC)
        self.path = SPEC.parent / self.spec["artifacts"]["firmware_config"]
        self.text = self.path.read_text(encoding="utf-8")

    def errors(self, text):
        fw = parse_firmware_text(text, self.path)
        findings = FirmwareAuditor().run(AuditContext(SPEC, self.spec, firmware=fw))
        return [f.rule_id for f in findings if f.severity == Severity.ERROR]

    def test_reserved_stream_is_never_free(self):
        text = self.text.replace("SPI2_RX_DMA_OPT 3", "SPI2_RX_DMA_OPT 0")
        self.assertEqual(self.errors(text), ["FW_DMA_CONFLICT"])
        fw = parse_firmware_text(text, self.path)
        del fw.dma_options["SPI2_RX_DMA_OPT"]
        layout = dma_layout(fw, self.spec["rules"]["firmware"])
        self.assertEqual(list(layout.free_streams()), [3, 13, 14, 15])

    def test_dma_options_out_of_bounds(self):
        for invalid in ("16", "-2", "-1", "0x10"):
            with self.subTest(invalid=invalid):
                self.assertIn("FW_DMA_OUT_OF_RANGE", self.errors(self.text.replace("SPI2_RX_DMA_OPT 3", "SPI2_RX_DMA_OPT " + invalid)))
                self.assertIn("FW_DMA_OUT_OF_RANGE", self.errors(self.text.replace("2, 12)", f"2, {invalid})")))

    def test_nondecimal_and_unknown_options(self):
        for value in ("0x01", "(1)", "( 0x1 )"):
            with self.subTest(value=value):
                self.assertIn("FW_DMA_CONFLICT", self.errors(self.text.replace("SPI2_RX_DMA_OPT 3", "SPI2_RX_DMA_OPT " + value)))
        self.assertIn("FW_DMA_EXPRESSION", self.errors(self.text.replace("SPI2_RX_DMA_OPT 3", "SPI2_RX_DMA_OPT X+Y")))
        self.assertIn("FW_TIMER_MAPPING", self.errors(self.text.replace("2, 12)", "2, 12+1)")))

    def test_led_occurrence(self):
        self.assertEqual(self.errors(self.text.replace("PB0,  2", "PB0,  1")), ["FW_TIMER_PIN_MISMATCH"])

    def test_motor_gpio_and_missing_timer_row(self):
        for value in ("0, PD12", "5, PE9", "1, PE9"):
            with self.subTest(value=value):
                self.assertIn("FW_TIMER_PIN_MISMATCH", self.errors(self.text.replace("0, PE9", value)))

    def test_active_lines_and_nested_conditional_macros(self):
        text = ("#define ON\n#if 0\n#define A 0\n#else\n#ifdef ON\n#define A 1 // yes\n"
                "#else\n#define A 2\n#endif\n#endif\n#ifdef OFF\n#define B 3\n#endif\n"
                "#define C 4\n#undef C\n#define D 1\n#define D 1\n#define E 6\n")
        fw = parse_firmware_text(text, self.path)
        self.assertEqual(fw.defines, {"ON": "", "A": "1", "D": "1", "E": "6"})
        self.assertEqual(fw.define_lines, {"ON": 1, "A": 6, "D": 17, "E": 18})
        self.assertEqual(fw.unsafe_macros, {"ON", "OFF", "A", "B", "C", "D"})

    def test_comments_and_continuations_preserve_locations(self):
        text = ('/*\n#define A 0\n*/\n#define URL "a//b"\n// ignore \\\n#define B 0\n'
                '#define MAP \\\n  value\n#define A 2 /* tail */\n')
        fw = parse_firmware_text(text, self.path)
        self.assertEqual(fw.defines, {"URL": '"a//b"', "MAP": "value", "A": "2"})
        self.assertEqual(fw.define_lines["A"], 9)
        self.assertIn("MAP", fw.unsafe_macros)
        self.assertNotIn("A", fw.unsafe_macros)

    def test_redefinition_and_unknown_conditions_are_diagnostics(self):
        self.assertIn("FW_REDEFINITION", self.errors(self.text + "\n#define ADC1_DMA_OPT 12\n"))
        self.assertIn("FW_CONDITION", self.errors(self.text + "\n#if BUILD > 3\n#endif\n"))


class FirmwarePreprocessorChecks(unittest.TestCase):
    def parse(self, text):
        return parse_firmware_text(text, SPEC.parent / "config.h")

    def test_defined_requires_identifier_boundary(self):
        branch = "#if definedBOARD\n#define A 1\n#else\n#define A 2\n#endif\n"
        fw = self.parse("#define BOARD 1\n#define definedBOARD 0\n" + branch)
        self.assertFalse(fw.parse_errors)
        self.assertEqual(fw.defines["A"], "2")
        self.assertEqual(fw.unsafe_macros, {"definedBOARD", "A"})
        fw = self.parse("#define BOARD 1\n" + branch)
        self.assertEqual([e.code for e in fw.parse_errors], ["CONDITION"])
        self.assertNotIn("A", fw.defines)
        self.assertIn("definedBOARD", fw.unsafe_macros)

    def test_valid_defined_operands(self):
        for expression in ("defined BOARD", "defined(BOARD)", "defined ( BOARD )", "!defined/*c*/ MISSING"):
            with self.subTest(expression=expression):
                fw = self.parse(f"#define BOARD\n#if {expression}\n#define A 1\n#endif\n")
                self.assertFalse(fw.parse_errors)
                self.assertEqual(fw.defines["A"], "1")
                self.assertIn("MISSING" if "!" in expression else "BOARD", fw.unsafe_macros)

    def test_malformed_condition_operands_block(self):
        for condition in ("ifdef 1", "ifndef defined(BOARD)", "if defined(3)", "if defined()"):
            with self.subTest(condition=condition):
                fw = self.parse(f"#{condition}\n#define ACTIVE 1\n#endif\n")
                self.assertEqual([e.code for e in fw.parse_errors], ["CONDITION"])
                self.assertFalse(fw.defines)

    def test_standard_whitespace_preserves_bom_spans_and_physical_lines(self):
        for ws in ("\f", "\v", "\t", " \f\v\t"):
            for encoding in ("utf-8", "utf-16-le", "utf-16-be"):
                with self.subTest(ws=ws, encoding=encoding):
                    first = f"\ufeff{ws}#{ws}define{ws}ON{ws}1 /* keep */"
                    text = (f"{first}\r\n{ws}#if ON\r\n{ws}#define A 2\r\n"
                            f"{ws}#else\r\n{ws}#error skipped\r\n{ws}#endif\r\n# define B 3")
                    raw = text.encode(encoding)
                    decoded, codec = decode_firmware(raw)
                    fw = self.parse(decoded)
                    self.assertFalse(fw.parse_errors)
                    self.assertEqual(fw.define_lines, {"ON": 1, "A": 3, "B": 7})
                    self.assertEqual(fw.value_spans["ON"], (first.index("1"), first.index("1") + 1))
                    self.assertEqual(decoded.encode(codec), raw)

    def test_active_error_blocks_inactive_and_commented_errors_do_not(self):
        fw = self.parse("/* #error ignore */\n#if 0\n#error hidden\n#elif 1\n\v#\ferror stop here\n#endif\n")
        self.assertEqual([(e.code, e.line) for e in fw.parse_errors], [("ERROR", 5)])
        findings = FirmwareAuditor().run(AuditContext(SPEC, {}, firmware=fw))
        self.assertEqual([(f.rule_id, f.severity) for f in findings], [("FW_ERROR", Severity.ERROR)])
        self.assertIn("stop here", findings[0].detail)

    def test_conditional_operands_unsafe_even_if_skipped_or_not_defined(self):
        text = ("#define ENABLE 1\n#if ENABLE\n#elif defined(SKIPPED)\n#endif\n"
                "#ifdef BUILD\n#if NESTED && OTHER\n#endif\n#endif\n#ifndef NEW\n#endif\n"
                "#if 0\n#elif !defined ( SWITCH )\n#endif\n#define NEW 2\n")
        fw = self.parse(text)
        self.assertFalse(fw.parse_errors)
        self.assertEqual(fw.unsafe_macros, {"ENABLE", "SKIPPED", "BUILD", "NESTED", "OTHER", "NEW", "SWITCH"})

    def test_unknown_elif_records_all_names_and_suppresses_fallback(self):
        text = ("#if 0\n#elif defined(BOARD) && \\\n ADC_DMA_OPT > 0x01 /* ignore THIS */\n"
                "#define A 0\n#else\n#define B 1\n#endif\n#define C 2\n")
        fw = self.parse(text)
        self.assertEqual([(e.code, e.line) for e in fw.parse_errors], [("CONDITION", 2)])
        self.assertEqual(fw.unsafe_macros, {"BOARD", "ADC_DMA_OPT", "A", "B"})
        self.assertEqual(fw.define_lines, {"C": 8})

    def test_only_active_include_blocks_patching(self):
        text = '#if 0\n#include "skipped.h"\n#endif\n// #include <comment.h>\n#define A 1\n'
        self.assertFalse(self.parse(text).has_active_include)
        for include in ('#include "board.h"', '\f#\tinclude<board.h>', '#include HEADER'):
            with self.subTest(include=include):
                fw = self.parse(text + include + "\n#if 1\n#define B 2\n#endif\n")
                self.assertTrue(fw.has_active_include)
                self.assertFalse(fw.parse_errors)
                self.assertEqual(fw.defines, {"A": "1", "B": "2"})

    def test_local_definition_after_include_is_known_until_next_include(self):
        text = ('#include "board.h"\n#define LOCAL 1\n#undef REMOTE\n#if LOCAL\n#define A 2\n#endif\n'
                '#ifndef REMOTE\n#define B 3\n#endif\n')
        fw = self.parse(text)
        self.assertTrue(fw.has_active_include)
        self.assertFalse(fw.parse_errors)
        self.assertEqual(fw.defines, {"LOCAL": "1", "A": "2", "B": "3"})
        fw = self.parse(text + '#include "next.h"\n#if LOCAL\n#error unknown\n#endif\n')
        self.assertEqual([e.code for e in fw.parse_errors], ["CONDITION"])

    def test_macro_condition_after_include_is_unresolved(self):
        fw = self.parse('#include "board.h"\n#ifdef BOARD\n#define X 1\n#else\n#define X 2\n#endif\n')
        self.assertTrue(fw.has_active_include)
        self.assertEqual([e.code for e in fw.parse_errors], ["CONDITION"])
        self.assertNotIn("X", fw.defines)
        self.assertIn("BOARD", fw.unsafe_macros)


class FirmwareRuleChecks(unittest.TestCase):
    def errors(self, fw, **rules):
        ctx = AuditContext(SPEC, {"rules": {"firmware": rules}}, firmware=fw)
        return [f.rule_id for f in FirmwareAuditor().run(ctx) if f.severity == Severity.ERROR]

    def test_duplicate_timer_index_without_pin_rules(self):
        text = "#define TIMER_PIN_MAPPING TIMER_PIN_MAP(7, PA1, 1, 2) TIMER_PIN_MAP(7, PA2, 1, 3)"
        fw = parse_firmware_text(text, SPEC.parent / "config.h")
        self.assertEqual(self.errors(fw), ["FW_TIMER_DUPLICATE_INDEX"])

    def test_duplicate_timer_gpio_at_unchecked_index(self):
        text = ("#define LED_PIN PA1\n#define TIMER_PIN_MAPPING TIMER_PIN_MAP(0, PA1, 1, 2)"
                "\f\vTIMER_PIN_MAP(7, PA1, 2, 3)")
        fw = parse_firmware_text(text, SPEC.parent / "config.h")
        checks = [{"macro": "LED_PIN", "gpio": "PA1", "mcu_pin": "U1-1", "net": "LED", "timer_index": 0}]
        self.assertEqual(self.errors(fw, pin_cross_checks=checks), ["FW_TIMER_DUPLICATE_GPIO"])

    def test_invalid_pin_rule_fields_are_not_firmware_mismatches(self):
        fw = parse_firmware_text("#define LED_PIN PA1", SPEC.parent / "config.h")
        check = {"macro": "LED_PIN", "gpio": "PA1", "mcu_pin": "U1-1", "net": "LED"}
        for key in check:
            for value in (None, True, 1, [], {}, "  "):
                with self.subTest(key=key, value=value):
                    invalid = dict(check)
                    if value is None:
                        del invalid[key]
                    else:
                        invalid[key] = value
                    self.assertEqual(self.errors(fw, pin_cross_checks=[invalid]), ["SPEC_FW_INVALID_PIN_CHECK"])
        for checks in (False, "PA1", {}, [0]):
            with self.subTest(checks=checks):
                self.assertEqual(self.errors(fw, pin_cross_checks=checks), ["SPEC_FW_INVALID_PIN_CHECK"])

    def test_invalid_reserved_stream_types_never_allocate(self):
        fw = parse_firmware_text("#define SPI_DMA_OPT 1", SPEC.parent / "config.h")
        for streams in (["0"], [0.5], [0.0], [False], [0, True], [1, "2"], [[]], [{}], "0", 0, False, None, {}):
            with self.subTest(streams=streams):
                rules = {"reserved_dma_streams": streams}
                self.assertEqual(self.errors(fw, **rules), ["SPEC_FW_INVALID_DMA_RULE"])
                self.assertEqual(list(dma_layout(fw, rules).free_streams()), [])

    def test_invalid_maximum_never_allocates(self):
        fw = parse_firmware_text("#define SPI_DMA_OPT 1", SPEC.parent / "config.h")
        for maximum in (16.0, 0.5, "16", True, False, 0, -1, [], {}, None):
            with self.subTest(maximum=maximum):
                rules = {"max_dma_streams": maximum}
                self.assertEqual(self.errors(fw, **rules), ["SPEC_FW_INVALID_DMA_RULE"])
                self.assertEqual(list(dma_layout(fw, rules).free_streams()), [])

    def test_reserved_stream_range_and_valid_boundaries(self):
        fw = parse_firmware_text("#define SPI_DMA_OPT 1", SPEC.parent / "config.h")
        for stream in (-1, 4):
            with self.subTest(stream=stream):
                rules = {"max_dma_streams": 4, "reserved_dma_streams": [stream]}
                self.assertEqual(self.errors(fw, **rules), ["FW_DMA_OUT_OF_RANGE"])
                self.assertEqual(list(dma_layout(fw, rules).free_streams()), [])
        rules = {"max_dma_streams": 4, "reserved_dma_streams": [0, 3]}
        self.assertEqual(self.errors(fw, **rules), [])
        self.assertEqual(list(dma_layout(fw, rules).free_streams()), [2])
