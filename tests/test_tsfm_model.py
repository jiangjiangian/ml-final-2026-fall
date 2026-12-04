"""src/models/m8_tsfm_rp43.py（TSFM 影子跑，使用者 2026-12-04）要 torch 的測試。在 TSFM 自己的環境跑：

    .venv-tsfm/bin/python -m pytest -q tests/test_tsfm_model.py

正式的 .venv 沒有 torch，整個檔跳過。用到 stage 的測試要給環境變數 TSFM_STAGE（stage 資料夾，正式是
.cache/tsfm/stage），沒給就跳過：
- 套件版本、渲染雜湊等於 models/tsfm_rp43/pins.json；stage 每個檔重算 sha256、clone 的 commit 和 git status 都對
  （也用命令列的 --verify-stage 跑一次）。
- 重跑一天（很慢，要 TSFM_REPLAY=1 才跑）：照正式的命令列跑 pins 驗證過的那組 (t, commit)，tsfm_<t>.csv 要和
  repo 裡 Kaggle 的逐位元組一樣。會連證交所、櫃買（每個主機間隔 6.5 秒）和 Yahoo，只在台北 09:00 之後、
  排程時段以外跑。shadow csv 用 TSFM_SHADOW_CSV、git show，或工作目錄裡那份（Git 物件 id 要等於 pins 的
  shadow_blob）。TSFM_CACHE_DIR 可以指到已經有那天回應的重播快取，少連幾次。
- 通過的條件是 0 skipped：`pytest -q -rs` 看跳過的原因。
"""

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
from src.models import m8_tsfm_rp43 as m8  # noqa: E402（沒有 torch 時整個檔跳過）

ROOT = Path(m8.__file__).resolve().parents[2]
PINS = json.loads((ROOT / m8.DEFAULT_PINS).read_text(encoding="utf-8"))
V = PINS["validated"]
STAGE = Path(os.environ["TSFM_STAGE"]).expanduser() if os.environ.get("TSFM_STAGE") else None
needs_stage = pytest.mark.skipif(STAGE is None, reason="沒給 TSFM_STAGE（stage 資料夾）")


def test_versions_and_python_are_what_was_validated():
    assert m8.check_versions(PINS) == []
    assert torch.__version__ == PINS["packages"]["torch"]


def test_the_validated_pair_renders_to_the_pinned_hash():
    cells = m8.render(m8.load_template(ROOT / m8.DEFAULT_TEMPLATE, PINS), PINS, V["t"], V["repo_sha"])
    assert m8.rendered_sha256(cells) == V["rendered_code_sha256"]


@needs_stage
def test_stage_matches_the_manifest_byte_for_byte():
    assert m8.check_stage(STAGE, PINS, full=True) == []
    out = subprocess.run([sys.executable, "-m", "src.models.m8_tsfm_rp43", "--verify-stage", "--stage-dir", str(STAGE)],
                         cwd=ROOT, capture_output=True, text=True, timeout=900)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
    report = json.loads(out.stdout)
    assert report["ok"] and report["rendered_code_sha256"] == V["rendered_code_sha256"]
    assert str(Path.home()) not in out.stdout


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def shadow_bytes(t: str, sha: str, blob: str) -> bytes:
    """那個 commit 的 shadow_<t>.csv：TSFM_SHADOW_CSV、git show，或工作目錄裡那份（Git 物件 id 等於 pins 記的
    shadow_blob 才用，暫存的測試資料夾沒有 .git 也行）。內容都要等於 pins 記的那個物件。"""
    if os.environ.get("TSFM_SHADOW_CSV"):
        data = Path(os.environ["TSFM_SHADOW_CSV"]).read_bytes()
    else:
        out = subprocess.run(["git", "show", f"{sha}:data/submission/shadow_{t}.csv"], cwd=ROOT, capture_output=True)
        data = out.stdout if out.returncode == 0 else (ROOT / "data" / "submission" / f"shadow_{t}.csv").read_bytes()
    assert git_blob_id(data) == blob, "shadow csv 不是驗證過那個 commit 的內容"
    return data


@needs_stage
@pytest.mark.skipif(os.environ.get("TSFM_REPLAY") != "1", reason="很慢而且會連網：要 TSFM_REPLAY=1")
def test_replaying_the_validated_day_gives_the_kaggle_columns(tmp_path):
    t, sha = V["t"], V["repo_sha"]
    shadow = tmp_path / f"shadow_{t}.csv"
    shadow.write_bytes(shadow_bytes(t, sha, V["shadow_blob"]))
    sub = tmp_path / "sub"
    (sub / "tsfm").mkdir(parents=True)
    shutil.copy(ROOT / "data" / "submission" / "tsfm" / "runs.csv", sub / "tsfm" / "runs.csv")
    cache = Path(os.environ["TSFM_CACHE_DIR"]).expanduser() if os.environ.get("TSFM_CACHE_DIR") else tmp_path / "cache"
    work, cwd = tmp_path / "work", tmp_path / "cwd"
    cwd.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("COURSE_")}
    env.update({"PYTHONPATH": str(ROOT), "OMP_NUM_THREADS": str(PINS["threads"]), "MKL_NUM_THREADS": str(PINS["threads"]),
                "HF_HOME": str(STAGE / "hf_home"), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"})
    command = [sys.executable, "-m", "src.models.m8_tsfm_rp43", "--date", t, "--repo-sha", sha, "--shadow-csv", str(shadow),
               "--submission-dir", str(sub), "--stage-dir", str(STAGE), "--work-dir", str(work), "--cache-dir", str(cache),
               "--template", str(ROOT / m8.DEFAULT_TEMPLATE), "--pins", str(ROOT / m8.DEFAULT_PINS),
               "--exchange-min-interval", "6.5", "--exchange-max-requests", "40"]
    out = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=900)
    assert out.returncode == 0, out.stderr[-3000:]
    print(out.stdout.strip().splitlines()[-1])
    mine_bytes = (sub / "tsfm" / f"tsfm_{t}.csv").read_bytes()
    assert mine_bytes == (ROOT / "data" / "submission" / "tsfm" / f"tsfm_{t}.csv").read_bytes()   # 逐位元組一樣
    assert list(cwd.iterdir()) == []   # 沒有寫到 cwd 的檔
    mine = {r["stock_id"]: r for r in csv.DictReader(open(sub / "tsfm" / f"tsfm_{t}.csv", encoding="utf-8"))}
    ref = {r["stock_id"]: r for r in csv.DictReader(open(ROOT / "data/submission/tsfm" / f"tsfm_{t}.csv", encoding="utf-8"))}
    assert set(mine) == set(ref)
    same = sum(mine[s][c] == ref[s][c] for s in ref for c in m8.COLS3)
    assert same == 150
    diff = 0.0
    for s in ref:
        for c, v in ref[s].items():
            try:
                a, b = float(v), float(mine[s][c])
            except ValueError:
                continue
            if a != a and b != b:
                continue
            diff = max(diff, abs(a - b)) if a == a and b == b else float("inf")
    print("數字欄最大差", diff)
    assert diff == 0
    runs = list(csv.DictReader(open(sub / "tsfm" / "runs.csv", encoding="utf-8")))
    assert list(runs[0]) == m8.RUN_FIELDS and next(r for r in runs if r["t"] == t)["runner"] == "oop"
    text = (sub / "tsfm" / f"inputs_{t}.json").read_text(encoding="utf-8")
    assert str(Path.home()) not in text and str(tmp_path) not in text
