import csv
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from types import ModuleType

import pytest

import ashare_common as ac

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "tests" / "fixtures" / "demo"


def load_script(skill: str, script: str) -> ModuleType:
    path = ROOT / "skills" / skill / "scripts" / f"{script}.py"
    spec = importlib.util.spec_from_file_location(script, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[script] = mod  # dataclasses 等需要通过 sys.modules 找到模块
    spec.loader.exec_module(mod)
    return mod


def read_only_json(out_dir: Path, prefix: str) -> dict:
    files = list(Path(out_dir).glob(f"{prefix}*.json"))
    assert len(files) == 1, files
    return json.loads(files[0].read_text(encoding="utf-8"))


def csv_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture(autouse=True)
def _no_replay(monkeypatch):
    monkeypatch.delenv(ac.FIXTURES_ENV, raising=False)


@pytest.fixture
def demo(monkeypatch) -> Path:
    monkeypatch.setenv(ac.FIXTURES_ENV, str(DEMO))
    return DEMO


@pytest.fixture
def replay_copy(tmp_path, monkeypatch):
    def make(drop=(), files=None) -> Path:
        fx = tmp_path / "fx"
        shutil.copytree(DEMO, fx)
        for name in drop:
            (fx / name).unlink()
        for name, text in (files or {}).items():
            (fx / name).write_text(text, encoding="utf-8", newline="\n")
        monkeypatch.setenv(ac.FIXTURES_ENV, str(fx))
        return fx

    return make


@pytest.fixture(autouse=True)
def _offline_datacenter(request, monkeypatch):
    """离线测试不联网：本模块自己实现的东方财富数据中心请求（备用源）一律失败，联网冒烟测试除外。"""
    if request.node.get_closest_marker("online") is None:
        def offline(params):
            raise ConnectionError("离线测试不联网")

        monkeypatch.setattr(ac, "_dc_get", offline)
