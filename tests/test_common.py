import argparse
import json
import re
import subprocess
import sys
from datetime import date

import pytest
from conftest import ROOT

import ashare_common as ac


@pytest.mark.parametrize("raw,expected", [
    ("600519", ("600519", "A")), ("sh600519", ("600519", "A")), ("600519.SH", ("600519", "A")),
    ("SZ000001", ("000001", "A")), ("000001.sz", ("000001", "A")), ("920001", ("920001", "A")),
    ("00700", ("00700", "HK")), ("0700.HK", ("00700", "HK")), ("hk00700", ("00700", "HK")),
    ("700", ("00700", "HK")), (" 600519 ", ("600519", "A"))])
def test_norm_code(raw, expected):
    assert ac.norm_code(raw) == expected


@pytest.mark.parametrize("raw", ["abc", "", "6005190", "600519.HK", "６００５１９"])
def test_norm_code_rejects(raw):
    with pytest.raises(ac.UsageError, match="无法识别的代码"):
        ac.norm_code(raw)


def test_parse_date():
    assert ac.parse_date("20261120") == date(2026, 11, 20)
    assert ac.parse_date("2026-11-20") == date(2026, 11, 20)
    for bad in ["2026/11/20", "2026111", "20261320", "x"]:
        with pytest.raises(argparse.ArgumentTypeError):
            ac.parse_date(bad)


def test_today_and_replay_dir(monkeypatch):
    assert isinstance(ac.today_cn(), date)
    assert ac.replay_dir() is None
    monkeypatch.setenv(ac.FIXTURES_ENV, "tests/fixtures/demo")
    assert ac.replay_dir().name == "demo"


def test_pct():
    assert ac.pct(1, 4) == 25.0
    assert ac.pct(1, 3) == 33.33
    assert ac.pct(1, 0) is None
    assert ac.pct(None, 3) is None
    assert ac.pct(1, None) is None


def test_formatters():
    assert ac.fmt_num(20000, comma=True) == "20,000.00"
    assert ac.fmt_num(1500.05) == "1500.05"
    assert ac.fmt_num(1.23456, 3) == "1.235"
    assert ac.fmt_num(None) == "-"
    assert ac.fmt_num(float("nan")) == "-"
    assert ac.fmt_pct(3) == "3.00%"
    assert ac.fmt_pct(None) == "-"
    assert ac.fmt_yi(123456789) == "1.23"
    assert ac.fmt_yi(None) == "-"


def test_md_table():
    assert ac.md_table(["a", "b"], [[1, None], ["x|y", 2.5]]) == (
        "| a | b |\n| --- | --- |\n| 1 | - |\n| x\\|y | 2.5 |")
    assert ac.md_table(["a"], [[float("nan")], ["l1\nl2"]]) == "| a |\n| --- |\n| - |\n| l1 l2 |"
    assert ac.md_table(["a"], []) == "（无数据）"


def test_emit_writes_md_and_json(tmp_path, capsys):
    md_p, js_p = ac.emit("ashare-demo", "演示报告", [("第一节", "内容")], {"x": 1},
                         as_of=date(2026, 11, 20), params={"p": 1}, output_dir=tmp_path / "out", key="600519")
    assert md_p.name == "ashare-demo_600519_20261120.md" and js_p.suffix == ".json"
    assert js_p.name == "ashare-demo_600519_20261120.json"
    md = md_p.read_text(encoding="utf-8")
    assert md.startswith("# 演示报告（2026-11-20）")
    assert re.search(r"^数据来源：AKShare .+｜生成时间：\d{4}-\d\d-\d\d \d\d:\d\d:\d\d（UTC\+8）$", md, re.M)
    assert "提示：" not in md
    assert re.findall(r"^## (.+)$", md, re.M) == ["第一节", "免责声明"]
    assert "## 第一节\n\n内容\n\n## 免责声明" in md
    assert md.rstrip().endswith(ac.DISCLAIMER)
    out, err = capsys.readouterr()
    assert out.strip() == md.strip() and "已保存" in err and "已保存" not in out
    assert err.count("已保存：") == 2
    doc = json.loads(js_p.read_text(encoding="utf-8"))
    assert list(doc) == ["skill", "version", "generated_at", "as_of", "params", "data", "warnings", "disclaimer"]
    assert doc["as_of"] == "2026-11-20" and doc["generated_at"].endswith("+08:00") and doc["warnings"] == []
    assert doc["skill"] == "ashare-demo" and doc["version"] == ac.VERSION and doc["disclaimer"] == ac.DISCLAIMER
    assert doc["params"] == {"p": 1} and doc["data"] == {"x": 1}

    md_p, _ = ac.emit("ashare-demo", "演示报告", [], {}, as_of=date(2026, 11, 20), params={},
                      output_dir=tmp_path / "out")
    assert md_p.name == "ashare-demo_20261120.md"


def test_emit_replay_note(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(ac.FIXTURES_ENV, str(tmp_path))
    md_p, js_p = ac.emit("ashare-demo", "t", [("一", "x")], {}, as_of=date(2026, 11, 20), params={},
                         output_dir=tmp_path, warnings=["另一条"])
    head = md_p.read_text(encoding="utf-8").split("\n## ")[0]
    assert f"> 提示：{ac.REPLAY_NOTE}\n> 提示：另一条" in head
    assert json.loads(js_p.read_text(encoding="utf-8"))["warnings"] == [ac.REPLAY_NOTE, "另一条"]

    md_p, js_p = ac.emit("ashare-demo", "t", [("一", "x")], {}, as_of=date(2026, 11, 20), params={},
                         output_dir=tmp_path, offline=True)
    md = md_p.read_text(encoding="utf-8")
    assert "回放模式" not in md and "数据来源：用户输入，离线计算" in md
    assert json.loads(js_p.read_text(encoding="utf-8"))["warnings"] == []


def test_emit_json_is_strict(tmp_path, capsys):
    import numpy as np
    import pandas as pd

    data = {"a": float("nan"), "b": np.int64(3), "c": np.float64("nan"), "d": date(2026, 1, 2),
            "e": [float("inf")], "f": np.bool_(True), "g": pd.NaT, "h": (np.float64(1.5), pd.Timestamp("2026-11-20"))}
    _, js_p = ac.emit("ashare-demo", "t", [], data, as_of=date(2026, 11, 20),
                      params={"out": tmp_path}, output_dir=tmp_path)
    text = js_p.read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text
    doc = json.loads(text)
    assert doc["data"] == {"a": None, "b": 3, "c": None, "d": "2026-01-02", "e": [None], "f": True,
                           "g": None, "h": [1.5, "2026-11-20T00:00:00"]}
    assert doc["params"] == {"out": str(tmp_path)}


def test_emit_unwritable_dir(tmp_path, capsys):
    (tmp_path / "f").write_text("x")
    with pytest.raises(ac.UsageError, match="无法写入输出目录"):
        ac.emit("ashare-demo", "t", [], {}, as_of=date(2026, 11, 20), params={},
                output_dir=tmp_path / "f" / "sub")
    assert capsys.readouterr().out == ""


def test_run_exit_codes(capsys):
    def raiser(exc):
        def main_fn(argv):
            raise exc
        return main_fn

    def bad_args(argv):
        argparse.ArgumentParser().parse_args(["--nope"])

    assert ac.run(raiser(ac.UsageError("参数不对")), []) == 2
    assert ac.run(raiser(ac.DataError("接口变了")), []) == 3
    assert ac.run(raiser(ImportError("x", name="pandas")), []) == 4
    assert ac.run(bad_args, []) == 2
    assert ac.run(lambda argv: None, []) == 0
    assert ac.run(lambda argv: 5, []) == 5
    err = capsys.readouterr().err
    assert "错误：参数不对" in err and "数据获取失败：接口变了" in err
    assert "缺少依赖 pandas，请运行 pip install akshare pandas" in err
    assert "Traceback" not in err


def test_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, 'shared'); import ashare_common; "
            "print('pandas' in sys.modules, 'akshare' in sys.modules)")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert r.stdout.strip() == "False False"
