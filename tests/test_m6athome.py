import os
import sys
import re

import pytest

# Make the project root importable regardless of how pytest is invoked
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from M6AtHome import (
    parse_args,
    extract_tool_comment,
    extract_body,
    detect_coolant,
    detect_high_feed,
    restore_rapids,
    fix_tool_references,
    combine,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def fixture_lines(name):
    """Read a fixture file and return a list of stripped lines (no newlines)."""
    with open(os.path.join(FIXTURES, name)) as f:
        return [line.rstrip("\n\r") for line in f]


# ---------------------------------------------------------------------------
# parse_args
# ---------------------------------------------------------------------------

class TestParseArgs:
    def test_single_file_tool_pair(self):
        files, output, program, restore = parse_args(["op1.nc=T1"])
        assert len(files) == 1
        assert files[0]["file"] == "op1.nc"
        assert files[0]["tool"] == "T1"
        assert files[0]["tool_num"] == "1"

    def test_multiple_file_tool_pairs(self):
        files, output, program, restore = parse_args(["a.nc=T1", "b.nc=T2", "c.nc=T3"])
        assert len(files) == 3
        assert files[1]["tool"] == "T2"
        assert files[2]["tool_num"] == "3"

    def test_tool_number_without_T_prefix_gets_prepended(self):
        files, *_ = parse_args(["op.nc=3"])
        assert files[0]["tool"] == "T3"
        assert files[0]["tool_num"] == "3"

    def test_tool_number_with_T_prefix_accepted(self):
        files, *_ = parse_args(["op.nc=T5"])
        assert files[0]["tool"] == "T5"

    def test_output_flag_short(self):
        _, output, _, _ = parse_args(["op.nc=T1", "-o", "my_out.nc"])
        assert output == "my_out.nc"

    def test_output_flag_long(self):
        _, output, _, _ = parse_args(["op.nc=T1", "--output", "result.nc"])
        assert output == "result.nc"

    def test_program_flag_short(self):
        _, _, program, _ = parse_args(["op.nc=T1", "-p", "O09001"])
        assert program == "O09001"

    def test_program_flag_long(self):
        _, _, program, _ = parse_args(["op.nc=T1", "--program", "O99999"])
        assert program == "O99999"

    def test_no_rapids_sets_restore_rapids_false(self):
        _, _, _, restore = parse_args(["op.nc=T1", "--no-rapids"])
        assert restore is False

    def test_restore_rapids_true_by_default(self):
        _, _, _, restore = parse_args(["op.nc=T1"])
        assert restore is True

    def test_no_input_files_raises_system_exit(self):
        with pytest.raises(SystemExit):
            parse_args([])

    def test_unexpected_argument_raises_system_exit(self):
        with pytest.raises(SystemExit):
            parse_args(["--unknown-flag"])


# ---------------------------------------------------------------------------
# extract_tool_comment
# ---------------------------------------------------------------------------

class TestExtractToolComment:
    def test_returns_matching_comment_line(self):
        lines = fixture_lines("spot_drill.nc")
        comment = extract_tool_comment(lines)
        assert comment == "(T0 D=0.5 CR=0. TAPER=90deg - ZMIN=-0.05 - spot drill)"

    def test_returns_none_when_no_tool_comment(self):
        lines = ["N10 G90 G94 G17", "N15 G20", "(some other comment)"]
        assert extract_tool_comment(lines) is None


# ---------------------------------------------------------------------------
# extract_body
# ---------------------------------------------------------------------------

class TestExtractBody:
    def test_header_lines_stripped(self):
        lines = fixture_lines("spot_drill.nc")
        body = extract_body(lines)
        # None of the header patterns should appear in body
        for line in body:
            assert not re.match(r'^%', line)
            assert not re.match(r'^O\d+', line)
            assert not re.match(r'^G90\s+G94', line)
            assert not re.match(r'^G20$', line)
            assert not re.match(r'^G53\s+G0\s+Z', line)
            assert not line.startswith("(Using high feed")
            assert not re.match(r'^\(T\d+\s+D=', line)

    def test_footer_lines_stripped(self):
        lines = fixture_lines("spot_drill.nc")
        body = extract_body(lines)
        for line in body:
            assert not re.match(r'^M30$', line)
            assert not re.match(r'^M5$', line)
            # M9 is part of the footer in the fixture so it should be stripped
            assert not re.match(r'^M9$', line)

    def test_n_numbers_stripped_from_body_lines(self):
        lines = fixture_lines("spot_drill.nc")
        body = extract_body(lines)
        for line in body:
            assert not re.match(r'^N\d+', line), f"N-number not stripped: {line!r}"

    def test_body_contains_expected_lines(self):
        lines = fixture_lines("spot_drill.nc")
        body = extract_body(lines)
        assert "T0 M6" in body
        assert "S2000 M3" in body
        assert "G43 H0 Z1." in body
        assert "M8" in body
        assert "G1 F196.85 X1.0 Y1.0 Z0.5" in body
        assert "G81 X1.0 Y1.0 Z-0.05 R0.1 F10." in body
        assert "G80" in body


# ---------------------------------------------------------------------------
# detect_high_feed
# ---------------------------------------------------------------------------

class TestDetectHighFeed:
    def test_extracts_feedrate_from_spot_drill(self):
        lines = fixture_lines("spot_drill.nc")
        assert detect_high_feed(lines) == "196.85"

    def test_extracts_feedrate_from_drill(self):
        lines = fixture_lines("drill.nc")
        assert detect_high_feed(lines) == "650."

    def test_returns_none_when_comment_missing(self):
        lines = fixture_lines("no_rapids_comment.nc")
        assert detect_high_feed(lines) is None


# ---------------------------------------------------------------------------
# detect_coolant
# ---------------------------------------------------------------------------

class TestDetectCoolant:
    def test_detects_m8_flood_coolant_on(self):
        lines = fixture_lines("spot_drill.nc")
        coolant_on, _ = detect_coolant(lines)
        assert "M8" in coolant_on

    def test_detects_m9_coolant_off(self):
        lines = fixture_lines("spot_drill.nc")
        _, coolant_off = detect_coolant(lines)
        assert "M9" in coolant_off

    def test_returns_empty_lists_when_no_coolant(self):
        lines = fixture_lines("no_rapids_comment.nc")
        coolant_on, coolant_off = detect_coolant(lines)
        assert coolant_on == []
        assert coolant_off == []


# ---------------------------------------------------------------------------
# restore_rapids
# ---------------------------------------------------------------------------

class TestRestoreRapids:
    def test_g1_at_high_feed_becomes_g0(self):
        body = ["G1 F196.85 X1.0 Y1.0 Z0.5"]
        result = restore_rapids(body, "196.85")
        assert result == ["G0 X1.0 Y1.0 Z0.5"]

    def test_g1_at_different_feed_left_alone(self):
        body = ["G1 F10. X1.0 Y1.0 Z-0.05"]
        result = restore_rapids(body, "196.85")
        assert result == ["G1 F10. X1.0 Y1.0 Z-0.05"]

    def test_high_feed_none_lines_unchanged(self):
        body = ["G1 F196.85 X1.0 Y1.0"]
        result = restore_rapids(body, None)
        assert result == body

    def test_comment_lines_pass_through_unchanged(self):
        body = ["(this is a comment)", "G1 F196.85 X0. Y0."]
        result = restore_rapids(body, "196.85")
        assert result[0] == "(this is a comment)"

    def test_full_fixture_spot_drill(self):
        lines = fixture_lines("spot_drill.nc")
        body = extract_body(lines)
        result = restore_rapids(body, "196.85")
        assert "G0 X1.0 Y1.0 Z0.5" in result
        # The rapid G1 line is gone
        assert "G1 F196.85 X1.0 Y1.0 Z0.5" not in result


# ---------------------------------------------------------------------------
# fix_tool_references
# ---------------------------------------------------------------------------

class TestFixToolReferences:
    def test_t0_replaced_with_correct_tool(self):
        body = ["T0 M6", "S2000 M3"]
        result = fix_tool_references(body, "T2", "2")
        assert result[0] == "T2 M6"

    def test_h0_replaced_with_correct_offset(self):
        body = ["G43 H0 Z1."]
        result = fix_tool_references(body, "T2", "2")
        assert result[0] == "G43 H2 Z1."

    def test_t0_m6_not_doubled(self):
        body = ["T0 M6"]
        result = fix_tool_references(body, "T2", "2")
        # Should be exactly "T2 M6", not "T2 M6 M6" or "T2 T2 M6"
        assert result[0] == "T2 M6"

    def test_no_residual_t0_references(self):
        lines = fixture_lines("spot_drill.nc")
        body = extract_body(lines)
        result = fix_tool_references(body, "T3", "3")
        for line in result:
            assert not re.search(r'\bT0\b', line), f"T0 still present: {line!r}"
            assert not re.search(r'\bH0\b', line), f"H0 still present: {line!r}"


# ---------------------------------------------------------------------------
# combine (integration)
# ---------------------------------------------------------------------------

class TestCombine:
    def test_output_file_created(self, tmp_path):
        out = str(tmp_path / "combined.nc")
        files = [
            {"file": os.path.join(FIXTURES, "spot_drill.nc"), "tool": "T1", "tool_num": "1"},
            {"file": os.path.join(FIXTURES, "drill.nc"), "tool": "T2", "tool_num": "2"},
        ]
        combine(files, out, "O09001", do_restore_rapids=True)
        assert os.path.exists(out)

    def test_output_starts_with_percent(self, tmp_path):
        out = str(tmp_path / "combined.nc")
        files = [
            {"file": os.path.join(FIXTURES, "spot_drill.nc"), "tool": "T1", "tool_num": "1"},
            {"file": os.path.join(FIXTURES, "drill.nc"), "tool": "T2", "tool_num": "2"},
        ]
        combine(files, out, "O09001", do_restore_rapids=True)
        with open(out) as f:
            content = f.read()
        assert content.startswith("%")

    def test_output_contains_tool_change(self, tmp_path):
        out = str(tmp_path / "combined.nc")
        files = [
            {"file": os.path.join(FIXTURES, "spot_drill.nc"), "tool": "T1", "tool_num": "1"},
            {"file": os.path.join(FIXTURES, "drill.nc"), "tool": "T2", "tool_num": "2"},
        ]
        combine(files, out, "O09001", do_restore_rapids=True)
        with open(out) as f:
            content = f.read()
        assert "T2 M6" in content

    def test_output_contains_g0_rapids(self, tmp_path):
        out = str(tmp_path / "combined.nc")
        files = [
            {"file": os.path.join(FIXTURES, "spot_drill.nc"), "tool": "T1", "tool_num": "1"},
            {"file": os.path.join(FIXTURES, "drill.nc"), "tool": "T2", "tool_num": "2"},
        ]
        combine(files, out, "O09001", do_restore_rapids=True)
        with open(out) as f:
            content = f.read()
        assert "G0" in content

    def test_output_has_no_t0_references(self, tmp_path):
        out = str(tmp_path / "combined.nc")
        files = [
            {"file": os.path.join(FIXTURES, "spot_drill.nc"), "tool": "T1", "tool_num": "1"},
            {"file": os.path.join(FIXTURES, "drill.nc"), "tool": "T2", "tool_num": "2"},
        ]
        combine(files, out, "O09001", do_restore_rapids=True)
        with open(out) as f:
            lines = f.readlines()
        for line in lines:
            assert not re.search(r'\bT0\b', line), f"T0 found in output: {line!r}"

    def test_output_has_no_h0_references(self, tmp_path):
        out = str(tmp_path / "combined.nc")
        files = [
            {"file": os.path.join(FIXTURES, "spot_drill.nc"), "tool": "T1", "tool_num": "1"},
            {"file": os.path.join(FIXTURES, "drill.nc"), "tool": "T2", "tool_num": "2"},
        ]
        combine(files, out, "O09001", do_restore_rapids=True)
        with open(out) as f:
            lines = f.readlines()
        for line in lines:
            assert not re.search(r'\bH0\b', line), f"H0 found in output: {line!r}"

    def test_sequential_n_numbering(self, tmp_path):
        out = str(tmp_path / "combined.nc")
        files = [
            {"file": os.path.join(FIXTURES, "spot_drill.nc"), "tool": "T1", "tool_num": "1"},
            {"file": os.path.join(FIXTURES, "drill.nc"), "tool": "T2", "tool_num": "2"},
        ]
        combine(files, out, "O09001", do_restore_rapids=True)
        with open(out) as f:
            content = f.read()
        n_numbers = [int(m.group(1)) for m in re.finditer(r'^N(\d+)\s', content, re.MULTILINE)]
        assert len(n_numbers) > 0
        for i in range(1, len(n_numbers)):
            assert n_numbers[i] == n_numbers[i - 1] + 5, (
                f"N-numbering gap at index {i}: {n_numbers[i-1]} -> {n_numbers[i]}"
            )
