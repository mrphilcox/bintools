# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import pytest

from bintools import bindiffmap


def test_map_modes_identify_byte_and_bit_stability():
    buffers = [
        bytes([0x41, 0x00, 0xF0, 0x01]),
        bytes([0x41, 0x02, 0xF0, 0x03]),
    ]
    n = 4

    assert bytes(bindiffmap.map_eq(buffers, n)) == bytes([0xFF, 0x00, 0xFF, 0x00])
    assert bytes(bindiffmap.map_values(buffers, n)) == bytes([0x41, 0x00, 0xF0, 0x00])
    assert bytes(bindiffmap.map_and(buffers, n)) == bytes([0x41, 0x00, 0xF0, 0x01])
    assert bytes(bindiffmap.map_or(buffers, n)) == bytes([0x41, 0x02, 0xF0, 0x03])
    assert bytes(bindiffmap.map_fixed(buffers, n)) == bytes([0xFF, 0xFD, 0xFF, 0xFD])


def test_zero_map_marks_only_offsets_zero_in_every_input():
    buffers = [
        bytes([0x00, 0x10, 0x00]),
        bytes([0x00, 0x00, 0x20]),
    ]

    assert bytes(bindiffmap.map_zero(buffers, 3)) == bytes([0xFF, 0x00, 0x00])


def test_align_truncates_by_default_and_can_pad_to_longest():
    buffers = [b"abcdef", b"xyz"]

    truncated, truncated_len = bindiffmap.align(buffers, pad=False, pad_byte=0)
    padded, padded_len = bindiffmap.align(buffers, pad=True, pad_byte=0x2E)

    assert truncated == [b"abc", b"xyz"]
    assert truncated_len == 3
    assert padded == [b"abcdef", b"xyz..."]
    assert padded_len == 6


def test_apply_mask_zeroes_offsets_beyond_mask_length():
    result = bytearray([0xFF, 0xF0, 0x0F, 0xAA])

    masked = bindiffmap.apply_mask(result, bytes([0x0F, 0xFF]), 4)

    assert bytes(masked) == bytes([0x0F, 0xF0, 0x00, 0x00])


def test_main_writes_requested_map_and_summary(tmp_path, capsys):
    one = tmp_path / "one.bin"
    two = tmp_path / "two.bin"
    out = tmp_path / "out.eq"
    one.write_bytes(bytes([0x41, 0x00, 0x10]))
    two.write_bytes(bytes([0x41, 0x02, 0x10]))

    bindiffmap.main(["--mode", "eq", "-o", str(out), str(one), str(two)])

    captured = capsys.readouterr()
    assert out.read_bytes() == bytes([0xFF, 0x00, 0xFF])
    assert "Compared 2 files, aligned length 3 bytes, mode=eq" in captured.err
    assert "eq: 2/3 bytes non-zero" in captured.err


def test_main_applies_mask_to_values_map(tmp_path):
    one = tmp_path / "one.bin"
    two = tmp_path / "two.bin"
    mask = tmp_path / "mask.bin"
    out = tmp_path / "out.values"
    one.write_bytes(bytes([0x41, 0x22, 0x10]))
    two.write_bytes(bytes([0x41, 0x33, 0x10]))
    mask.write_bytes(bytes([0xFF, 0xFF]))

    bindiffmap.main([
        "--mode",
        "values",
        "--mask",
        str(mask),
        "-o",
        str(out),
        str(one),
        str(two),
    ])

    assert out.read_bytes() == bytes([0x41, 0x00, 0x00])


def test_byte_arg_accepts_integer_syntax_and_rejects_out_of_range():
    assert bindiffmap.byte_arg("0xff") == 0xFF
    assert bindiffmap.byte_arg("17") == 17

    with pytest.raises(Exception):
        bindiffmap.byte_arg("0x100")


def test_accumulator_updates_cross_batch_state(tmp_path):
    prefix = tmp_path / "state"

    acc, n = bindiffmap.update_accumulator(
        str(prefix),
        [bytes([0x41, 0x01, 0x10]), bytes([0x41, 0x02, 0x10])],
        3,
    )
    assert n == 3
    assert bytes(acc["eq"]) == bytes([0xFF, 0x00, 0xFF])

    acc, n = bindiffmap.update_accumulator(
        str(prefix),
        [bytes([0x41, 0x03, 0x11]), bytes([0x41, 0x04, 0x11])],
        3,
    )

    assert n == 3
    assert bytes(acc["eq"]) == bytes([0xFF, 0x00, 0x00])
    assert bytes(acc["values"]) == bytes([0x41, 0x00, 0x00])
    assert bytes(acc["zero"]) == bytes([0x00, 0x00, 0x00])


def test_accumulator_truncates_to_shorter_later_batch(tmp_path):
    prefix = tmp_path / "state"

    bindiffmap.update_accumulator(str(prefix), [b"ABC", b"ABC"], 3)
    acc, n = bindiffmap.update_accumulator(str(prefix), [b"AB", b"AX"], 2)

    assert n == 2
    assert bytes(acc["eq"]) == bytes([0xFF, 0x00])
    assert (tmp_path / "state.and").read_bytes() == bytes([0x41, 0x40])
    assert (tmp_path / "state.ref").read_bytes() == b"AB"


def test_accumulator_rejects_partial_state(tmp_path):
    prefix = tmp_path / "broken"
    (tmp_path / "broken.and").write_bytes(b"\xff")

    with pytest.raises(RuntimeError, match="incomplete accumulator state"):
        bindiffmap.update_accumulator(str(prefix), [b"a", b"a"], 1)


def test_main_rejects_single_file_without_accumulate(tmp_path):
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"A")

    with pytest.raises(SystemExit) as exc:
        bindiffmap.main(["-o", str(tmp_path / "out.eq"), str(sample)])

    assert exc.value.code == 2


def test_main_allows_single_file_with_accumulate(tmp_path):
    sample = tmp_path / "sample.bin"
    out = tmp_path / "out.eq"
    sample.write_bytes(b"A")

    bindiffmap.main([
        "--accumulate",
        str(tmp_path / "state"),
        "-o",
        str(out),
        str(sample),
    ])

    assert out.read_bytes() == b"\xff"


def test_main_rejects_mask_with_accumulate(tmp_path):
    one = tmp_path / "one.bin"
    two = tmp_path / "two.bin"
    mask = tmp_path / "mask.bin"
    one.write_bytes(b"A")
    two.write_bytes(b"A")
    mask.write_bytes(b"\xff")

    with pytest.raises(SystemExit) as exc:
        bindiffmap.main([
            "--mask",
            str(mask),
            "--accumulate",
            str(tmp_path / "state"),
            "-o",
            str(tmp_path / "out.eq"),
            str(one),
            str(two),
        ])

    assert exc.value.code == 2


@pytest.mark.parametrize("mode", ["zero", "values"])
def test_main_warns_when_padding_modes_treat_synthetic_bytes_as_real(
    mode,
    tmp_path,
    capsys,
):
    one = tmp_path / "one.bin"
    two = tmp_path / "two.bin"
    out = tmp_path / "out.map"
    one.write_bytes(b"\x00")
    two.write_bytes(b"\x00\x00")

    bindiffmap.main(["--pad", "--mode", mode, "-o", str(out), str(one), str(two)])

    captured = capsys.readouterr()
    expected = b"\xff\xff" if mode == "zero" else b"\x00\x00"
    assert "synthetic pad bytes as real data" in captured.err
    assert out.read_bytes() == expected
