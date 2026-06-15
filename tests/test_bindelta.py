# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import pytest

from bintools import bindelta


def test_offset_helpers_find_group_and_merge_changes():
    changed = bindelta.find_changed(b"abcdef", b"abXdeY", compare_len=6)

    assert changed == [2, 5]
    assert bindelta.group_runs(changed) == [(2, 3), (5, 6)]
    assert bindelta.merge_windows([(1, 4), (3, 6), (8, 9)]) == [(1, 6), (8, 9)]


def test_alignment_hunks_summarize_clean_insertion():
    hunks = bindelta.align_hunks(b"HEADTAIL", b"HEADXYZTAIL")

    assert [(h.kind, h.b0, h.b1, h.n0, h.n1) for h in hunks] == [
        (bindelta.EQUAL, 0, 4, 0, 4),
        (bindelta.INSERT, 4, 4, 4, 7),
        (bindelta.EQUAL, 4, 8, 7, 11),
    ]
    counts, inserted, deleted, replaced = bindelta.summarize_hunks(hunks)
    assert counts == {
        bindelta.EQUAL: 2,
        bindelta.REPLACE: 0,
        bindelta.INSERT: 1,
        bindelta.DELETE: 0,
    }
    assert (inserted, deleted, replaced) == (3, 0, 0)
    assert bindelta.classify_alignment(hunks, min_anchor=4) == (
        "clean",
        {"changes": 1, "strong_anchors": 2, "weak_anchors": 0},
    )
    assert bindelta.narrative_lines(hunks, "clean") == [
        "-> 3 byte(s) inserted at base 0x4 (new 0x4); tail re-aligns afterward."
    ]


def test_alignment_classification_marks_many_weak_anchors_noisy():
    hunks = [
        bindelta.Hunk(bindelta.EQUAL, 0, 1, 0, 1),
        bindelta.Hunk(bindelta.REPLACE, 1, 2, 1, 2),
        bindelta.Hunk(bindelta.EQUAL, 2, 3, 2, 3),
        bindelta.Hunk(bindelta.INSERT, 3, 3, 3, 4),
        bindelta.Hunk(bindelta.EQUAL, 3, 4, 4, 5),
        bindelta.Hunk(bindelta.DELETE, 4, 5, 5, 5),
    ]

    assert bindelta.classify_alignment(hunks, min_anchor=4) == (
        "noisy",
        {"changes": 3, "strong_anchors": 0, "weak_anchors": 3},
    )


def test_main_offset_mode_reports_changed_bytes_and_returns_one(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"ABCDEF")
    other.write_bytes(b"ABXDEY")

    with pytest.raises(SystemExit) as exc:
        bindelta.main([
            "--mode",
            "offset",
            "--bytes",
            "--xor",
            "--color",
            "never",
            str(base),
            str(other),
        ])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "mode:       offset" in captured.out
    assert "changed:    2 byte(s) in 2 run(s)" in captured.out
    assert "0x00000002  43 -> 58   |C->X|  xor=1b" in captured.out
    assert "0x00000005  46 -> 59   |F->Y|  xor=1f" in captured.out
    assert captured.err == ""


def test_main_auto_mode_uses_alignment_for_insertions(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"HEADTAIL")
    other.write_bytes(b"HEADXYZTAIL")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--color", "never", str(base), str(other)])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "mode:       align   (auto: unequal lengths -> align)" in captured.out
    assert "hunks:      1 INSERT, 0 DELETE, 0 REPLACE, 2 EQUAL" in captured.out
    assert "3 byte(s) inserted at base 0x4 (new 0x4); tail re-aligns afterward." in captured.out
    assert "@ INSERT   new 0x00000004..0x00000006  len=3  (at base 0x00000004)" in captured.out
    assert captured.err == ""


def test_main_pad_mode_compares_full_padded_length(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"A\x00")
    other.write_bytes(b"A\x00\xff")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--pad", "--color", "never", str(base), str(other)])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "mode:       offset" in captured.out
    assert "compared:   0x3 (3) bytes  (padded)" in captured.out
    assert "changed:    1 byte(s) in 1 run(s)" in captured.out
    assert "base 0x00000002  --" in captured.out
    assert "bindelta: warning: --pad selected" in captured.err
    assert "padded positions are assumed zero" in captured.err


def test_main_identical_files_return_zero(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"same")
    other.write_bytes(b"same")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--color", "never", str(base), str(other)])

    captured = capsys.readouterr()
    assert exc.value.code == 0
    assert "-> identical." in captured.out
    assert "-> identical over compared region." in captured.out
    assert captured.err == ""


def test_main_multiple_comparisons_return_one_if_any_file_differs(tmp_path, capsys):
    base = tmp_path / "base.bin"
    same = tmp_path / "same.bin"
    changed = tmp_path / "changed.bin"
    base.write_bytes(b"same")
    same.write_bytes(b"same")
    changed.write_bytes(b"diff")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--color", "never", str(base), str(same), str(changed)])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "same.bin  vs  base.bin" in captured.out
    assert "changed.bin  vs  base.bin" in captured.out
    assert "changed:    4 byte(s) in 1 run(s)" in captured.out


def test_main_offset_mode_reports_uncompared_tail_without_padding(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"AB")
    other.write_bytes(b"ABCD")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--mode", "offset", "--color", "never", str(base), str(other)])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "compared:   0x2 (2) bytes  (truncate-to-shortest)" in captured.out
    assert "changed:    0 byte(s) in 0 run(s)" in captured.out
    assert "tail:      2 byte(s) past 0x2 exist only in new" in captured.out


def test_main_auto_alignment_falls_back_when_max_align_exceeded(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"HEAD")
    other.write_bytes(b"HEADX")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--max-align", "3", "--color", "never", str(base), str(other)])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "mode:       offset   (auto: align, fell back to offset" in captured.out
    assert "aligned view unavailable (files exceed --max-align)" in captured.out
    assert "falling back to offset mode" in captured.err


def test_main_warns_when_bytes_option_is_used_in_align_mode(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"HEADTAIL")
    other.write_bytes(b"HEADXYZTAIL")

    with pytest.raises(SystemExit) as exc:
        bindelta.main([
            "--mode",
            "align",
            "--bytes",
            "--color",
            "never",
            str(base),
            str(other),
        ])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "mode:       align" in captured.out
    assert "bindelta: warning: --bytes applies to offset mode" in captured.err


def test_main_quiet_limit_suppresses_extra_offset_runs(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"abcdef")
    other.write_bytes(b"XbYdZf")

    with pytest.raises(SystemExit) as exc:
        bindelta.main([
            "--mode",
            "offset",
            "--quiet",
            "--limit",
            "2",
            "--color",
            "never",
            str(base),
            str(other),
        ])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "  @ 0x00000000..0x00000000  len=1" in captured.out
    assert "  @ 0x00000002..0x00000002  len=1" in captured.out
    assert "... 1 more run(s) suppressed by --limit" in captured.out


def test_main_show_equal_dumps_equal_alignment_hunks(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"HEADTAIL")
    other.write_bytes(b"HEADXYZTAIL")

    with pytest.raises(SystemExit) as exc:
        bindelta.main([
            "--show-equal",
            "--color",
            "never",
            str(base),
            str(other),
        ])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "@ EQUAL    base 0x00000000..0x00000003" in captured.out
    assert "48 45 41 44" in captured.out


def test_main_align_replace_renders_hunk_with_context_and_xor(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    # Equal lengths, so force align mode; the differing middle is a REPLACE of
    # equal length, which enables the xor view, flanked by EQUAL context.
    base.write_bytes(b"AAAAxxBBBB")
    other.write_bytes(b"AAAAyyBBBB")

    with pytest.raises(SystemExit) as exc:
        bindelta.main([
            "--mode", "align",
            "--xor",
            "--context", "2",
            "--color", "never",
            str(base), str(other),
        ])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "@ REPLACE  base 0x00000004..0x00000005 (len=2)" in captured.out
    assert "context (before" in captured.out
    assert "context (after" in captured.out
    # xor of 'xx' (0x78) ^ 'yy' (0x79) == 0x01 per byte.
    assert "xor  0x00000004  01 01" in captured.out


def test_main_align_delete_renders_deleted_hunk(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"HEADxyzTAIL")
    other.write_bytes(b"HEADTAIL")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--color", "never", str(base), str(other)])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "mode:       align" in captured.out
    assert "@ DELETE   base 0x00000004..0x00000006  len=3  (at new 0x00000004)" in captured.out


def test_main_align_noisy_alignment_is_flagged_in_detail(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    # Alternating matches/mismatches produce many weak single-byte anchors,
    # which classify_alignment labels "noisy".
    base.write_bytes(b"a1b2c3d4e5")
    other.write_bytes(b"aXbYcZdWeV")

    with pytest.raises(SystemExit) as exc:
        bindelta.main(["--mode", "align", "--color", "never", str(base), str(other)])

    captured = capsys.readouterr()
    assert exc.value.code == 1
    assert "alignment:  noisy" in captured.out
    assert "alignment is noisy; showing hunks as candidates only" in captured.out


def test_color_always_and_never_control_ansi_sequences(tmp_path, capsys):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"A")
    other.write_bytes(b"B")

    with pytest.raises(SystemExit):
        bindelta.main([
            "--mode",
            "offset",
            "--bytes",
            "--color",
            "always",
            str(base),
            str(other),
        ])
    colored = capsys.readouterr()

    with pytest.raises(SystemExit):
        bindelta.main([
            "--mode",
            "offset",
            "--bytes",
            "--color",
            "never",
            str(base),
            str(other),
        ])
    plain = capsys.readouterr()

    assert "\033[31m41\033[0m -> \033[32m42\033[0m" in colored.out
    assert "\033[" not in plain.out


@pytest.mark.parametrize(
    "argv",
    [
        ["--width", "0"],
        ["--context", "-1"],
        ["--limit", "-1"],
        ["--min-anchor", "0"],
        ["--max-align", "-1"],
        ["--pad", "--mode", "align"],
    ],
)
def test_main_exits_for_invalid_cli_options(argv, tmp_path):
    base = tmp_path / "base.bin"
    other = tmp_path / "other.bin"
    base.write_bytes(b"base")
    other.write_bytes(b"other")

    with pytest.raises(SystemExit) as exc:
        bindelta.main([*argv, str(base), str(other)])

    assert exc.value.code == 2
