import importlib.util
import sys
import types

from conftest import DEMO, ROOT

import ashare_common as ac


def _load_recorder():
    spec = importlib.util.spec_from_file_location("record_fixtures", ROOT / "tools" / "record_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_records_cover_demo_fixtures():
    rf = _load_recorder()
    names = {f"{n}__{k}.csv" if k else f"{n}.csv" for n, k, _ in rf.RECORDS}
    assert names == {p.name for p in DEMO.glob("*.csv")}
    assert all(n in ac.ALIASES for n, _, _ in rf.RECORDS)
    assert rf.SERIES <= set(ac.ALIASES)


def test_record_trims_and_skips_failures(tmp_path, monkeypatch):
    import pandas as pd

    rows = pd.DataFrame({"日期": [f"d{i:04d}" for i in range(600)]})
    fake = types.ModuleType("akshare")
    fake.stock_index_pe_lg = fake.stock_zh_a_spot_em = lambda **kw: rows  # 没有 stock_index_pb_lg
    monkeypatch.setitem(sys.modules, "akshare", fake)
    rf = _load_recorder()
    rc = rf.main(["--out", str(tmp_path), "--only", "index_pe", "--only", "a_spot", "--only", "index_pb"])
    assert rc == 3
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a_spot.csv", "index_pe__000300.csv"]
    pe = (tmp_path / "index_pe__000300.csv").read_bytes().decode("utf-8").split("\n")
    spot = (tmp_path / "a_spot.csv").read_bytes().decode("utf-8").split("\n")
    assert len(pe) == len(spot) == rf.MAX_ROWS + 2  # 表头 + 500 行 + 末尾空串，换行为 \n
    assert pe[1] == "d0100" and spot[-2] == "d0499"  # 序列取 tail，快照取 head
