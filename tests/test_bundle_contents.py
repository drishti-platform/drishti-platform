# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved. Drishti platform. Proprietary: see LICENSE.
"""What a built bundle holds against drill/guards/bundle-contents.tsv (drill/guards/bundle_contents.py)."""
import io
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drill" / "guards"))

import bundle_contents as bc  # noqa: E402

CLEAN = {"drishti/data/testdata/core/book/book.jsonl.gz": b"x",
         "drishti/drishti-console/web/static/vendor/bootstrap-icons/LICENSE": b"MIT",
         "drishti/drishti-console/web/static/vendor/bootstrap-icons/bootstrap-icons.css": b"x",
         "drishti/drishti-console/web/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2": b"x",
         "drishti/kernel/Main.java": b"source needs no row"}


def bundle(tmp_path: Path, files: dict) -> Path:
    target = tmp_path / "bundle.zip"
    with zipfile.ZipFile(target, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return target


def run(tmp_path, capsys, extra: dict, *args) -> tuple[int, str]:
    code = bc.main([str(bundle(tmp_path, {**CLEAN, **extra})), *args])
    return code, capsys.readouterr().out


def test_a_clean_bundle_is_green_under_strict(tmp_path, capsys):
    code, out = run(tmp_path, capsys, {}, "--strict")
    assert code == 0, out
    assert "0 with no row, 0 internal-only, 0 vendored" in out


@pytest.mark.parametrize("path", ["drishti/data/testdata/world-economy/economy/economy.jsonl.gz",
                                  "drishti/data/testdata/news-and-markets/quote/quote.jsonl.gz",
                                  "drishti/tools/realdata/dataset/forecast.jsonl",
                                  "drishti/modules/external_data/packs/world-economy/tests/economy/cases.jsonl",
                                  "drishti/lakes/us-equities/price-history/part.parquet",
                                  "drishti/docs/endur.json"])
def test_a_seeded_internal_only_file_reddens(tmp_path, capsys, path):
    code, out = run(tmp_path, capsys, {path: b"x"}, "--strict")
    assert code == 1 and f"internal-only: {path}" in out


def test_report_only_exits_zero_and_says_the_same(tmp_path, capsys):
    code, out = run(tmp_path, capsys, {"drishti/tools/realdata/dataset/forecast.jsonl": b"x"})
    assert code == 0 and "internal-only: drishti/tools/realdata/dataset/forecast.jsonl" in out


@pytest.mark.parametrize("path", ["drishti/data/testdata/new-family/new.jsonl.gz", "drishti/somewhere/blob.parquet",
                                  "drishti/web/vendor/newlib/newlib.js", "drishti/web/static/other.min.js"])
def test_a_file_with_no_row_reddens(tmp_path, capsys, path):
    code, out = run(tmp_path, capsys, {path: b"x"}, "--strict")
    assert code == 1 and f"no row: {path}" in out


def test_a_vendored_library_without_its_notice_reddens(tmp_path, capsys):
    code, out = run(tmp_path, capsys, {"drishti-elements/vendor/echarts/echarts.min.js": b"x", "drishti-elements/vendor/echarts/LICENSE": b"x"},
                    "--strict")
    assert code == 1 and "no licence notice: drishti-elements/vendor/echarts: NOTICE" in out


def wheel(licensed: bool) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as w:
        w.writestr("pkg-1.0.dist-info/METADATA", "Name: pkg\n" + ("License-Expression: MIT\n" if licensed else "") + "\nLicense: in the text only\n")
    return out.getvalue()


def test_a_third_party_wheel_must_carry_a_licence(tmp_path, capsys):
    code, out = run(tmp_path, capsys, {"good-1.0-py3-none-any.whl": wheel(True), "bad-1.0-py3-none-any.whl": wheel(False)}, "--strict")
    assert code == 1 and "no licence notice: bad-1.0" in out and "good-1.0" not in out


def test_a_folder_is_read_like_a_bundle(tmp_path, capsys):
    (tmp_path / "data/testdata/news-and-markets/news").mkdir(parents=True)
    (tmp_path / "data/testdata/news-and-markets/news/news.jsonl.gz").write_bytes(b"x")
    assert bc.main([str(tmp_path), "--prefix", "drishti/", "--strict"]) == 1
    assert "internal-only: drishti/data/testdata/news-and-markets/news/news.jsonl.gz" in capsys.readouterr().out


def test_a_bad_table_or_bundle_is_exit_2(tmp_path, capsys):
    table = tmp_path / "t.tsv"
    table.write_text("a/**\tdata\tMIT\tsrc\tmaybe\t-\n", encoding="utf-8")
    assert bc.main([str(bundle(tmp_path, CLEAN)), "--table", str(table)]) == 2
    assert bc.main([str(tmp_path / "none.zip")]) == 2
    capsys.readouterr()


def test_the_table_reads_and_no_row_is_twice():
    rows = bc.read_table(bc.TABLE)
    assert len({r["glob"] for r in rows}) == len(rows)
