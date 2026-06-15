# Copyright (c) 2026 Philip Cox
# SPDX-License-Identifier: Apache-2.0
import csv
import hashlib

import pytest

from bintools import genbytes


def test_gen_bytes_emits_exact_deterministic_patterns():
    assert genbytes.gen_bytes("zeros", 4, seed=9, fill=0x41, inc_start=7) == b"\x00" * 4
    assert genbytes.gen_bytes("fill", 3, seed=9, fill=0x41, inc_start=7) == b"AAA"
    assert genbytes.gen_bytes("increment", 5, seed=9, fill=0x41, inc_start=0xFE) == bytes(
        [0xFE, 0xFF, 0x00, 0x01, 0x02]
    )


def test_seeded_patterns_are_reproducible_and_ascii_is_printable():
    random_one = genbytes.gen_bytes("random", 32, seed=17, fill=0, inc_start=0)
    random_two = genbytes.gen_bytes("random", 32, seed=17, fill=0, inc_start=0)
    ascii_data = genbytes.gen_bytes("ascii", 64, seed=-3, fill=0, inc_start=0)

    assert random_one == random_two
    assert random_one != genbytes.gen_bytes("random", 32, seed=18, fill=0, inc_start=0)
    assert ascii_data == genbytes.gen_bytes("ascii", 64, seed=-3, fill=0, inc_start=0)
    assert all(0x20 <= b <= 0x7E for b in ascii_data)


def test_parse_lengths_accepts_lists_ranges_steps_hex_and_deduplicates():
    assert genbytes.parse_lengths("4,0x2,1-5:2,4") == [1, 2, 3, 4, 5]


@pytest.mark.parametrize("spec", ["bad", "5-1", "1-5:0", "-1"])
def test_parse_lengths_exits_for_bad_specs(spec):
    with pytest.raises(SystemExit) as exc:
        genbytes.parse_lengths(spec)

    assert exc.value.code == 2


def test_parse_int_list_and_fill_validation():
    assert genbytes.parse_int_list("1, 0x10, -3") == [1, 16, -3]
    assert genbytes.parse_int_list(",,") == []
    assert genbytes.parse_fill("0xff") == 0xFF

    with pytest.raises(SystemExit) as exc:
        genbytes.parse_int_list("1,nope")
    assert exc.value.code == 2

    with pytest.raises(SystemExit) as exc:
        genbytes.parse_fill("0x100")
    assert exc.value.code == 2


def test_scalars_reports_counts_and_sha256():
    data = b"\x00ABC\x00A"

    assert genbytes.scalars(data) == {
        "zero_count": 2,
        "nonzero_count": 4,
        "distinct_bytes": 4,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def test_build_plan_ignores_seeds_for_deterministic_patterns_and_expands_seeded_patterns():
    plan = genbytes.build_plan(
        ["zeros", "random"],
        [2],
        seeds=[1, 2],
        fill=0xAA,
        inc_start=0,
        replicates=2,
        padw=6,
        output_template="outputs/{sample_id}.out",
    )

    assert [row["sample_id"] for row in plan] == [
        "zeros_len000002_r0",
        "zeros_len000002_r1",
        "random_len000002_s1_r0",
        "random_len000002_s1_r1",
        "random_len000002_s2_r0",
        "random_len000002_s2_r1",
    ]
    assert [row["seed"] for row in plan] == [None, None, 1, 1, 2, 2]
    assert plan[0]["replicate_group"] == plan[1]["replicate_group"] == "zeros_len000002"
    assert plan[2]["replicate_group"] == plan[3]["replicate_group"] == "random_len000002_s1"
    assert plan[2]["output_path"] == "outputs/random_len000002_s1_r0.out"


def test_write_corpus_writes_manifest_inputs_scalars_and_static_output_dir(tmp_path, capsys):
    plan = genbytes.build_plan(
        ["fill", "random"],
        [3],
        seeds=[7],
        fill=0x41,
        inc_start=0,
        replicates=2,
        padw=6,
        output_template="outputs/{sample_id}.out",
    )

    genbytes.write_corpus(plan, str(tmp_path), force=False, dry_run=False,
                          output_template="outputs/{sample_id}.out")

    captured = capsys.readouterr()
    assert "wrote 2 input files and 4 manifest rows" in captured.out
    assert (tmp_path / "outputs").is_dir()
    assert (tmp_path / "inputs" / "fill41_len000003.bin").read_bytes() == b"AAA"
    random_bytes = genbytes.gen_bytes("random", 3, seed=7, fill=0, inc_start=0)
    assert (tmp_path / "inputs" / "random_len000003_s7.bin").read_bytes() == random_bytes

    with open(tmp_path / "manifest.csv", newline="") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 4
    assert rows[0] == {
        "sample_id": "fill41_len000003_r0",
        "input_path": "inputs/fill41_len000003.bin",
        "output_path": "outputs/fill41_len000003_r0.out",
        "replicate_group": "fill41_len000003",
        "pattern": "fill",
        "seed": "",
        "fill": "0x41",
        "length": "3",
        "zero_count": "0",
        "nonzero_count": "3",
        "distinct_bytes": "1",
        "sha256": hashlib.sha256(b"AAA").hexdigest(),
        "exit_code": "",
        "status": "",
    }
    assert rows[1]["input_path"] == rows[0]["input_path"]
    assert rows[1]["output_path"] == "outputs/fill41_len000003_r1.out"
    assert rows[2]["seed"] == "7"
    assert rows[2]["sha256"] == hashlib.sha256(random_bytes).hexdigest()


def test_write_corpus_with_dynamic_output_template_creates_only_static_prefix(tmp_path):
    plan = genbytes.build_plan(
        ["zeros"],
        [1],
        seeds=[0],
        fill=0xFF,
        inc_start=0,
        replicates=1,
        padw=6,
        output_template="outputs/run-{sample_id}/out.bin",
    )

    genbytes.write_corpus(plan, str(tmp_path), force=False, dry_run=False,
                          output_template="outputs/run-{sample_id}/out.bin")

    assert (tmp_path / "outputs").is_dir()
    assert not (tmp_path / "outputs" / "run-zeros_len000001").exists()
    with open(tmp_path / "manifest.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["output_path"] == "outputs/run-zeros_len000001/out.bin"


def test_write_corpus_protects_existing_manifest_unless_forced(tmp_path):
    plan = genbytes.build_plan(
        ["zeros"],
        [1],
        seeds=[0],
        fill=0xFF,
        inc_start=0,
        replicates=1,
        padw=6,
        output_template="outputs/{sample_id}.out",
    )
    genbytes.write_corpus(plan, str(tmp_path), force=False, dry_run=False,
                          output_template="outputs/{sample_id}.out")

    with pytest.raises(SystemExit) as exc:
        genbytes.write_corpus(plan, str(tmp_path), force=False, dry_run=False,
                              output_template="outputs/{sample_id}.out")
    assert exc.value.code == 2

    genbytes.write_corpus(plan, str(tmp_path), force=True, dry_run=False,
                          output_template="outputs/{sample_id}.out")


def test_write_corpus_dry_run_prints_without_writing(tmp_path, capsys):
    plan = genbytes.build_plan(
        ["increment"],
        [1, 2],
        seeds=[0],
        fill=0xFF,
        inc_start=0,
        replicates=1,
        padw=6,
        output_template="outputs/{sample_id}.out",
    )

    genbytes.write_corpus(plan, str(tmp_path), force=False, dry_run=True,
                          output_template="outputs/{sample_id}.out")

    captured = capsys.readouterr()
    assert "# dry run: 2 manifest rows, 2 unique input files" in captured.out
    assert "increment_len000001 -> outputs/increment_len000001.out" in captured.out
    assert not (tmp_path / "manifest.csv").exists()
    assert not (tmp_path / "inputs").exists()


def test_write_single_writes_exact_bytes_to_file(tmp_path):
    out_path = tmp_path / "sample.bin"

    genbytes.write_single(b"\x00ABC", str(out_path))

    assert out_path.read_bytes() == b"\x00ABC"


def test_main_single_mode_writes_binary_data_to_stdout(capsys):
    genbytes.main(["--length", "3", "--pattern", "fill", "--fill", "0x41"])

    captured = capsys.readouterr()
    assert captured.out == "AAA"
    assert captured.err == ""


def test_main_corpus_mode_writes_manifest_and_inputs(tmp_path):
    out_dir = tmp_path / "corpus"

    genbytes.main([
        "--out-dir",
        str(out_dir),
        "--lengths",
        "2",
        "--pattern",
        "fill",
        "--fill",
        "0x42",
    ])

    assert (out_dir / "inputs" / "fill42_len000002.bin").read_bytes() == b"BB"
    with open(out_dir / "manifest.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert rows[0]["sample_id"] == "fill42_len000002"
    assert rows[0]["sha256"] == hashlib.sha256(b"BB").hexdigest()


def test_main_corpus_mode_rejects_empty_length_spec(tmp_path):
    with pytest.raises(SystemExit) as exc:
        genbytes.main(["--out-dir", str(tmp_path), "--lengths", ",,"])

    assert exc.value.code == 2


@pytest.mark.parametrize(
    "argv",
    [
        ["--length", "1", "--pattern", "zeros,fill"],
        ["--length", "1", "--seeds", "1,2"],
        ["--length", "1", "--replicates", "2"],
        ["--length", "1", "--output-template", "outputs/static.out"],
        ["--out-dir", "corpus"],
        ["--out-dir", "corpus", "--length", "1", "--out", "sample.bin"],
        ["--length", "-1"],
        ["--lengths", "1,2"],
        ["--length", "1", "--pattern", "unknown"],
    ],
)
def test_main_exits_for_invalid_cli_combinations(argv, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as exc:
        genbytes.main(argv)

    assert exc.value.code == 2
