"""TSFM 影子跑（使用者 2026-12-04）在排程這一側的測試：src/pipeline/tsfm_shadow.py 什麼時候開子程序、
給子程序的命令列和環境變數、逾時整組砍掉、出事時收尾照常、傍晚打分，以及 config、crontab、.gitignore 的約定。

正式的 .venv 沒有 torch：子程序換成假的 Python 檔（測試自己寫），不跑 m8。要 git 的測試在暫存資料夾建 repo
和 bare 的 origin，不碰這個 repo 的歷史。m8 本身在 tests/test_tsfm_child.py、tests/test_tsfm_model.py。
"""

import ast
import copy
import csv
import inspect
import json
import logging
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import run_daily as rd
import src.pipeline as pipeline_pkg
from src.models import MODEL_KINDS, SHADOW_ONLY
from src.pipeline import step3_train_predict as tp, tsfm_shadow as ts, utils

LOG = logging.getLogger("test_tsfm_shadow")
ROOT = Path(rd.__file__).resolve().parent
REAL = {"tsfm_step": rd.tsfm_step, "tsfm_score": rd.tsfm_score}   # wrap 換掉之前的真的函式
T = "2026-12-08"
SLOTS = ["07:10", "07:25", "07:40", "07:55", "08:05", "08:25"]
CLI_KEYS = ["--date", "--repo-sha", "--shadow-csv", "--submission-dir", "--stage-dir", "--work-dir", "--cache-dir",
            "--template", "--pins", "--exchange-min-interval", "--exchange-max-requests"]
FAKE_CHILD = '''#!{python}
import json, os, subprocess, sys, time
args = sys.argv[1:]
pairs = dict(zip(args[2::2], args[3::2]))
d = os.environ["TSFM_TEST_DIR"]
with open(os.path.join(d, "call.json"), "w") as f:
    json.dump({{"args": args, "cwd": os.getcwd(), "env": dict(os.environ),
               "shadow": open(pairs["--shadow-csv"], "rb").read().decode()}}, f)
with open("left_in_work.txt", "w") as f:   # 每次的 work 跑完要整個刪掉
    f.write("x")
mode = os.environ.get("TSFM_TEST_MODE", "quiet")
if mode == "quiet":
    sys.exit(0)
if mode == "ok":
    out = os.path.join(pairs["--submission-dir"], "tsfm")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "tsfm_" + pairs["--date"] + ".csv"), "w") as f:
        f.write("date,stock_id\\n")
    print("TSFM " + pairs["--date"] + " 寫好")
    sys.exit(0)
if mode in ("1", "2", "3", "4", "5"):
    print("停下：" + mode, file=sys.stderr)
    sys.exit(int(mode))
if mode == "published_then_sleep":   # 寫好了，砍在存快取或收尾的時候
    out = os.path.join(pairs["--submission-dir"], "tsfm")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "tsfm_" + pairs["--date"] + ".csv"), "w") as f:
        f.write("date,stock_id\\n")
    time.sleep(60)
if mode == "sleep":
    out = os.path.join(pairs["--submission-dir"], "tsfm")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, ".tsfm_" + pairs["--date"] + ".csv.ab12.tmp"), "w") as f:   # 砍在改名之前
        f.write("date,stock_id\\n")
    grandchild = subprocess.Popen(["sleep", "60"])
    with open(os.path.join(d, "pids"), "w") as f:
        f.write(str(os.getpid()) + " " + str(grandchild.pid))
    time.sleep(60)
if mode == "bytes":
    sys.stdout.buffer.write(b"tsfm \\xff\\xfe ok\\n")
    sys.exit(0)
if mode == "leak":
    msg = ("File " + os.environ["TSFM_TEST_ROOT"] + "/src/models/m8_tsfm_rp43.py, line 1: import torch; File "
           + os.path.expanduser("~") + "/x/.venv-tsfm/lib/torch/__init__.py: ModuleNotFoundError: boom")
    print(msg)
    print(msg, file=sys.stderr)
    sys.exit(int(os.environ["TSFM_TEST_CODE"]))
'''


def sh(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def clock(hhmm, t=T):
    hour, minute, *second = (int(x) for x in hhmm.split(":"))
    return datetime(*(int(x) for x in t.split("-")), hour, minute, second[0] if second else 0, tzinfo=utils.TAIPEI)


def gone(pid) -> bool:
    """程序已經不在（或只剩等著被收的殭屍）。"""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    stat = Path(f"/proc/{pid}/stat")
    try:
        return stat.read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except (OSError, IndexError):
        return False


# ---------------------------------------------------------------- 暫存的 repo、假的子程序


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """暫存的 repo（分支 BRANCH、bare 的 origin），shadow_<T>.csv 已經 commit 並推上去；假的 .venv-tsfm python、
    stage、cache 在 repo 外面。回傳 ctx：root、cfg、dir、step（叫 run_step，回傳子程序記下的內容或 None）。"""
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "test")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "test@example.com")
    origin, root = tmp_path / "origin.git", tmp_path / "work"
    sh(tmp_path, "init", "-q", "--bare", str(origin))
    sh(tmp_path, "init", "-q", "-b", rd.BRANCH, str(root))
    sh(root, "config", "commit.gpgsign", "false")
    sub = root / "data" / "submission"
    sub.mkdir(parents=True)
    (sub / f"shadow_{T}.csv").write_text(f"date,stock_id,pred_c2v2d\n{T},2330,1\n")
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "-m", "shadow")
    sh(root, "remote", "add", "origin", str(origin))
    sh(root, "push", "-q", "origin", rd.BRANCH)
    fake = tmp_path / "fake" / "python"
    fake.parent.mkdir()
    fake.write_text(FAKE_CHILD.format(python=sys.executable))
    fake.chmod(0o755)
    stage = tmp_path / "stage"
    stage.mkdir()
    cfg = {"data": {"submission_dir": "data/submission", "raw_dir": "data/raw"},
           "submit": {"redo_incomplete": True, "redo_latest": "08:44"},
           "daily_model": {"tsfm": {"enabled": True, "python": str(fake), "stage_dir": str(stage),
                                    "cache_dir": str(tmp_path / "cache"),
                                    "template": "models/tsfm_rp43/rp43f_live_cpu.ipynb",
                                    "pins": "models/tsfm_rp43/pins.json", "first_day": "2026-12-07",
                                    "last_day": "2026-12-24", "timeout_seconds": 600, "min_window_seconds": 300,
                                    "start_before": "08:45", "finish_by": "08:58", "next_slots": SLOTS,
                                    "slot_margin_seconds": 210, "threads": 2, "exchange_min_interval_seconds": 6.5,
                                    "exchange_max_requests_per_host": 40}}}
    monkeypatch.setenv("TSFM_TEST_DIR", str(tmp_path))
    monkeypatch.setenv("TSFM_TEST_MODE", "quiet")
    monkeypatch.setenv("COURSE_PASSWORD", "pw-不能給子程序")

    def step(hhmm="07:26:30", t=T, today=None, phase=2, status="already_submitted"):
        ts.run_step(root, cfg, t, today or t, phase, LOG, now=clock(hhmm, t), branch=rd.BRANCH, status=status)
        record = tmp_path / "call.json"
        if not record.exists():
            return None
        data = json.loads(record.read_text())
        record.unlink()
        return data

    return SimpleNamespace(root=root, cfg=cfg, conf=cfg["daily_model"]["tsfm"], dir=tmp_path, sub=sub, step=step,
                           work=tmp_path / "cache" / "work")


# ---------------------------------------------------------------- 關著時什麼都不做


def test_disabled_makes_no_subprocess_and_no_git_call(repo, monkeypatch, caplog):
    calls = []

    def record(*args, **kwargs):
        calls.append(args)
        raise AssertionError("關著時不能開子程序")

    monkeypatch.setattr(ts.subprocess, "Popen", record)
    monkeypatch.setattr(ts.subprocess, "run", record)
    repo.conf["enabled"] = False
    configs = [repo.cfg, {"daily_model": {"tsfm": {"enabled": False}}}, {"daily_model": {}},
               {"daily_model": {"tsfm": None}}, {}]
    with caplog.at_level(logging.DEBUG):
        for cfg in configs:
            ts.run_step(repo.root, cfg, T, T, 2, LOG, now=clock("07:26:30"), status="already_submitted")
            ts.score_step(repo.root, cfg, LOG)
    assert calls == [] and caplog.records == []
    assert not (repo.dir / "cache").exists() and not (repo.sub / "tsfm").exists()


def test_the_real_config_keeps_wrap_up_exactly_as_before(monkeypatch):
    """真的 config、只有 enabled 是 false 時，收尾的順序和以前一模一樣，也不多叫任何子程序或 git。"""
    rd.import_src()
    cfg = copy.deepcopy(utils.load_config())
    cfg["daily_model"]["tsfm"]["enabled"] = False
    monkeypatch.setattr(rd.utils, "load_config", lambda: cfg)
    steps, calls = [], []
    for name in ("fill_today_open", "merge_raw_data"):
        monkeypatch.setattr(rd, name, lambda *args, _name=name, **kwargs: steps.append(_name))
    monkeypatch.setattr(rd, "run_n1", lambda t, today, phase, log: steps.append("n1"))
    monkeypatch.setattr(rd, "commit_data", lambda message: steps.append(("commit", message)) or True)
    monkeypatch.setattr(rd, "push", lambda log: steps.append("push") or True)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: calls.append(a))
    assert rd.wrap_up(rd.parse_args(["--sync"]), T, T, 2, "done", False, True, LOG) is True
    assert steps == ["fill_today_open", "merge_raw_data", "n1", ("commit", f"Daily run {T} (Phase 2): done"), "push"]
    steps.clear()
    assert rd.wrap_up(rd.parse_args(["--sync", "--evening"]), T, T, 2, "scored", False, True, LOG) is True
    assert steps == [("commit", f"Evening score {T} (Phase 2): scored"), "push"]
    assert calls == []


# ---------------------------------------------------------------- 什麼時候開子程序


def test_each_condition_must_hold(repo, monkeypatch, caplog):
    assert repo.step() is not None   # 全部成立
    assert repo.step(phase=1) is None
    assert repo.step(today="2026-12-09") is None   # t 不是今天
    repo.conf["first_day"] = "2026-12-09"
    assert repo.step() is None
    repo.conf.update(first_day="2026-12-07", last_day="2026-12-07")
    assert repo.step() is None
    repo.conf["last_day"] = "2026-12-24"
    with caplog.at_level(logging.INFO):
        assert repo.step("08:45") is None
    assert "已經過了 08:45" in caplog.text
    assert repo.step("08:44:59") is not None
    caplog.clear()
    with caplog.at_level(logging.INFO):
        assert repo.step("07:17:00") is None   # 到 07:25 扣掉 210 秒只剩 270 秒，不到 300 秒
    assert "下一個排程時段 07:25" in caplog.text and "這次不算" in caplog.text


@pytest.mark.parametrize("status", ["done", "not_open", "same", "dry_run", "not_sent", None])
def test_only_a_run_that_neither_uploaded_nor_redid_starts_it(repo, caplog, status):
    """這次剛交、還沒開放（not_open，之後的時段還會交）或沒交成的，都等下一個時段：之後可能還會交或重做，
    shadow_<t>.csv 會被重寫。只有 already_submitted（網站上已經有那天的檔）才算。"""
    with caplog.at_level(logging.INFO):
        assert repo.step(status=status) is None
    assert f"這次的結果是 {status}" in caplog.text
    assert repo.step(status="already_submitted") is not None


def test_once_a_day(repo, monkeypatch):
    monkeypatch.setenv("TSFM_TEST_MODE", "ok")
    assert repo.step() is not None
    assert (repo.sub / "tsfm" / f"tsfm_{T}.csv").exists()
    assert repo.step("07:41:00") is None   # 已經算好了：安靜跳過


def test_only_a_shadow_file_that_is_committed_pushed_and_unchanged(repo, caplog):
    t2 = "2026-12-09"
    shadow = repo.sub / f"shadow_{t2}.csv"
    with caplog.at_level(logging.INFO):
        assert repo.step(t=t2) is None
    assert f"還沒有 shadow_{t2}.csv" in caplog.text
    shadow.write_text(f"date,stock_id\n{t2},2330\n")
    caplog.clear()
    with caplog.at_level(logging.INFO):
        assert repo.step(t=t2) is None   # 還沒 commit（07:10 那次寫的，還沒推）
    assert "還沒 commit" in caplog.text
    sh(repo.root, "add", "-A")
    sh(repo.root, "commit", "-q", "-m", "local only")
    caplog.clear()
    with caplog.at_level(logging.INFO):
        assert repo.step(t=t2) is None   # 只在本機
    assert "還沒推上 GitHub" in caplog.text
    sh(repo.root, "push", "-q", "origin", rd.BRANCH)
    got = repo.step(t=t2)
    pairs = dict(zip(got["args"][2::2], got["args"][3::2]))
    assert pairs["--repo-sha"] == sh(repo.root, "rev-parse", "HEAD").strip()
    assert got["shadow"] == shadow.read_text()
    shadow.write_text(f"date,stock_id\n{t2},2317\n")   # 重做改寫了，還沒 commit
    caplog.clear()
    with caplog.at_level(logging.INFO):
        assert repo.step(t=t2) is None
    assert "不一樣" in caplog.text


def test_the_sha_is_the_last_commit_that_touched_the_shadow_file(repo):
    first = sh(repo.root, "rev-parse", "HEAD").strip()
    (repo.sub / "other.csv").write_text("x\n")   # 之後的 commit 沒動 shadow 檔
    sh(repo.root, "add", "-A")
    sh(repo.root, "commit", "-q", "-m", "later")
    sh(repo.root, "push", "-q", "origin", rd.BRANCH)
    got = repo.step()
    assert dict(zip(got["args"][2::2], got["args"][3::2]))["--repo-sha"] == first


def test_waits_while_a_redo_can_still_follow(repo, caplog):
    record = repo.sub / f"complete_{T}.json"
    record.write_text(json.dumps({"t": T, "complete": False, "site_id": 7}))
    with caplog.at_level(logging.INFO):
        assert repo.step("07:26:30") is None
    assert "07:40 的排程可能重做" in caplog.text
    assert repo.step("08:26:00") is not None   # 08:25 那次：之後沒有會重做的時段
    repo.cfg["submit"]["redo_latest"] = "08:00"
    assert repo.step("07:56:00") is not None   # 08:05 已經過了 redo_latest
    repo.cfg["submit"]["redo_latest"] = "08:44"
    for content in [{"complete": True}, {"complete": False, "replaced_site_id": 7}, "壞掉的 JSON"]:
        record.write_text(content if isinstance(content, str) else json.dumps(content))
        assert repo.step() is not None, content
    record.write_text(json.dumps({"complete": False}))
    repo.cfg["submit"]["redo_incomplete"] = False
    assert repo.step() is not None
    record.unlink()
    repo.cfg["submit"]["redo_incomplete"] = True
    assert repo.step() is not None   # 沒有紀錄（組員先交的日子）：不會重做


def test_missing_environment_only_warns(repo, caplog):
    stage = repo.conf["stage_dir"]
    repo.conf["python"] = "/沒有這個/python"
    with caplog.at_level(logging.WARNING):
        assert repo.step() is None
    assert "deploy/tsfm_setup.md" in caplog.text and "python" in caplog.text
    repo.conf["python"] = str(repo.dir / "fake" / "python")
    repo.conf["stage_dir"] = str(repo.dir / "沒有的stage")
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert repo.step() is None
    assert "stage_dir" in caplog.text
    repo.conf["stage_dir"] = stage
    assert repo.step() is not None


# ---------------------------------------------------------------- 可以跑多久


def test_window_equals_n1_timeout_at_every_slot():
    """和 run_daily.n1_timeout 一樣算（這支不能 import run_daily），每個時段前後都比。"""
    rd.import_src()
    block = utils.load_config()["daily_model"]["tsfm"]
    for slot in SLOTS + ["08:44", "08:50", "08:57"]:
        for offset in (-90, -1, 0, 1, 30, 90, 330, 400, 599, 600, 601, 900):
            now = clock(slot) + timedelta(seconds=offset)
            assert ts.window(block, T, now) == rd.n1_timeout(block, T, now), (slot, offset)


@pytest.mark.parametrize("hhmm, seconds", [
    ("07:10:00", 690.0), ("07:16:00", 330.0), ("07:17:00", 270.0), ("07:17:30", 240.0),
    ("07:26:30", 600.0), ("07:27:00", 570.0), ("07:31:30", 300.0), ("07:32:00", 270.0),
    ("07:32:30", 240.0), ("08:06:00", 930.0), ("08:18:00", 210.0), ("08:26:00", 1920.0), ("08:50:00", 480.0)])
def test_window_at_each_slot(hhmm, seconds):
    """seconds 是到下一個時段扣 210 秒、或到 08:58 的秒數（沒算 timeout_seconds）。min_window_seconds、
    timeout_seconds 照 oop 實測調（deploy/tsfm_setup.md 第 5 步），這裡從 config 讀，不釘死。"""
    block = utils.load_config()["daily_model"]["tsfm"]
    got, _ = ts.window(block, T, clock(hhmm))
    assert block["slot_margin_seconds"] == 210 and block["finish_by"] == "08:58"
    assert got == pytest.approx(min(seconds, block["timeout_seconds"]))
    starts = min(seconds, block["timeout_seconds"]) >= block["min_window_seconds"]
    assert (got >= block["min_window_seconds"]) is starts


def test_the_child_timeout_is_the_window(repo, monkeypatch):
    seen = []
    real = ts.call
    monkeypatch.setattr(ts, "call", lambda command, cwd, env, timeout: seen.append(timeout) or real(command, cwd, env, 5))
    repo.step("07:27:00")
    repo.conf["finish_by"] = "08:52"
    repo.step("08:44:00")
    assert seen[0] == pytest.approx(570.0, abs=2) and seen[1] == pytest.approx(480.0, abs=2)


# ---------------------------------------------------------------- 子程序


def test_the_child_gets_the_cli_and_env_without_secrets(repo):
    got = repo.step()
    args = got["args"]
    assert args[:2] == ["-m", "src.models.m8_tsfm_rp43"]
    assert args[2::2] == CLI_KEYS
    pairs = dict(zip(args[2::2], args[3::2]))
    stage = Path(repo.conf["stage_dir"])
    assert pairs["--date"] == T
    assert pairs["--repo-sha"] == sh(repo.root, "rev-parse", "HEAD").strip() and len(pairs["--repo-sha"]) == 40
    assert pairs["--submission-dir"] == str(repo.root / "data" / "submission")
    assert pairs["--stage-dir"] == str(stage) and pairs["--cache-dir"] == repo.conf["cache_dir"]
    assert pairs["--template"] == str(repo.root / "models/tsfm_rp43/rp43f_live_cpu.ipynb")
    assert pairs["--pins"] == str(repo.root / "models/tsfm_rp43/pins.json")
    assert pairs["--exchange-min-interval"] == "6.5" and pairs["--exchange-max-requests"] == "40"
    assert all(Path(pairs[k]).is_absolute() for k in CLI_KEYS[2:9])
    assert got["shadow"] == sh(repo.root, "show", f"HEAD:data/submission/shadow_{T}.csv")
    work = Path(pairs["--work-dir"])
    assert Path(got["cwd"]).resolve() == work.resolve() and work.parent.parent == repo.work
    assert not str(work.resolve()).startswith(str(repo.root.resolve()))
    env = got["env"]
    assert not any(k.startswith("COURSE_") for k in env) and "pw-不能給子程序" not in json.dumps(env)
    assert env["OMP_NUM_THREADS"] == env["MKL_NUM_THREADS"] == "2"
    assert env["HF_HUB_OFFLINE"] == env["TRANSFORMERS_OFFLINE"] == "1"
    assert env["HF_HOME"] == str(stage / "hf_home") and env["PYTHONPATH"] == str(repo.root)
    assert abs(float(env["TSFM_DEADLINE"]) - (time.time() + 600 + ts.DEADLINE_GRACE)) < 30   # 逾時 600 秒再加 30 秒
    assert list(repo.work.iterdir()) == []   # 這次的暫存資料夾刪掉了


def test_a_published_run_logs_done(repo, monkeypatch, caplog):
    monkeypatch.setenv("TSFM_TEST_MODE", "ok")
    with caplog.at_level(logging.INFO):
        repo.step()
    assert "TSFM 完成（" in caplog.text and f"TSFM {T} 寫好" in caplog.text
    assert sh(repo.root, "status", "--porcelain") == "?? data/submission/tsfm/\n"   # repo 裡只多了輸出


@pytest.mark.parametrize("mode, text", [("2", "TSFM 沒算（輸入還沒好"), ("3", "TSFM 沒算（範本、pins、stage 或套件版本對不上"),
                                        ("4", "TSFM 沒算（另一個 TSFM 子程序還在跑"), ("5", "TSFM 沒算（輸出沒通過檢查"),
                                        ("1", "TSFM 失敗（回傳碼 1")])
def test_child_failures_only_warn(repo, monkeypatch, caplog, mode, text):
    monkeypatch.setenv("TSFM_TEST_MODE", mode)
    with caplog.at_level(logging.INFO):
        assert repo.step() is not None
    assert text in caplog.text and "不影響交件" in caplog.text and f"停下：{mode}" in caplog.text
    assert all(r.levelno <= logging.WARNING for r in caplog.records)
    assert list(repo.work.iterdir()) == []


def test_a_child_past_its_timeout_is_killed_with_its_children(repo, monkeypatch, caplog):
    monkeypatch.setenv("TSFM_TEST_MODE", "sleep")
    repo.conf.update(timeout_seconds=2, min_window_seconds=1)
    started = time.monotonic()
    with caplog.at_level(logging.WARNING):
        repo.step()
    assert time.monotonic() - started < 30
    assert "子程序整組砍掉了" in caplog.text and "不影響交件" in caplog.text
    pids = [int(x) for x in (repo.dir / "pids").read_text().split()]
    deadline = time.monotonic() + 5
    while not all(gone(p) for p in pids) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert all(gone(p) for p in pids), pids   # 子程序和它開的孫程序都不在了
    assert list(repo.work.iterdir()) == []
    assert list((repo.sub / "tsfm").iterdir()) == []   # 改名前留下的暫存檔也刪了


def test_a_child_killed_after_publishing_is_logged_as_published(repo, monkeypatch, caplog):
    monkeypatch.setenv("TSFM_TEST_MODE", "published_then_sleep")
    repo.conf.update(timeout_seconds=2, min_window_seconds=1)
    with caplog.at_level(logging.WARNING):
        repo.step()
    assert "TSFM 已經寫好" in caplog.text and "下一個時段再試" not in caplog.text
    assert (repo.sub / "tsfm" / f"tsfm_{T}.csv").exists()


@pytest.mark.parametrize("mode, kept", [("4", True), ("2", False)])
def test_temp_files_of_a_child_that_still_runs_are_not_deleted(repo, monkeypatch, mode, kept):
    """回傳碼 4：另一個子程序還拿著鎖在跑（例如上一個 run_daily 被砍掉留下的），它的暫存檔不能刪。"""
    monkeypatch.setenv("TSFM_TEST_MODE", mode)
    tmp = repo.sub / "tsfm" / f".tsfm_{T}.csv.ab12.tmp"
    tmp.parent.mkdir(parents=True)
    tmp.write_text("x")
    repo.step()
    assert tmp.exists() is kept


def test_child_output_that_is_not_utf8_still_logs(repo, monkeypatch, caplog):
    monkeypatch.setenv("TSFM_TEST_MODE", "bytes")
    with caplog.at_level(logging.INFO):
        repo.step()
    assert "TSFM 完成" in caplog.text and "ok" in caplog.text and "沒做完" not in caplog.text


@pytest.mark.parametrize("code, text", [("0", "TSFM 完成"), ("2", "TSFM 沒算（輸入還沒好"), ("1", "TSFM 失敗（回傳碼 1")])
def test_child_output_never_puts_the_home_directory_in_the_log(repo, monkeypatch, caplog, code, text):
    monkeypatch.setenv("TSFM_TEST_MODE", "leak")
    monkeypatch.setenv("TSFM_TEST_ROOT", str(repo.root))
    monkeypatch.setenv("TSFM_TEST_CODE", code)
    with caplog.at_level(logging.INFO):
        repo.step()
    assert text in caplog.text
    assert "./src/models/m8_tsfm_rp43.py" in caplog.text and "~/x/.venv-tsfm" in caplog.text
    assert str(repo.root) not in caplog.text and str(Path.home()) not in caplog.text


def test_unexpected_errors_inside_the_step_only_warn(repo, monkeypatch, caplog):
    monkeypatch.setattr(ts, "committed_shadow", lambda *a: 1 / 0)
    with caplog.at_level(logging.WARNING):
        ts.run_step(repo.root, repo.cfg, T, T, 2, LOG, now=clock("07:26:30"), status="already_submitted")
    assert "TSFM 影子跑沒做完（ZeroDivisionError）" in caplog.text
    monkeypatch.setattr(ts, "score_table", lambda *a: 1 / 0)
    (repo.sub / "tsfm").mkdir()
    (repo.sub / "tsfm" / "runs.csv").write_text("t\n")
    with caplog.at_level(logging.WARNING):
        ts.score_step(repo.root, repo.cfg, LOG)
    assert "TSFM 打分沒做完（ZeroDivisionError）" in caplog.text


# ---------------------------------------------------------------- run_daily.wrap_up


@pytest.fixture
def wrap(monkeypatch):
    """收尾的外圍換成只記錄的假函式。tsfm_step、tsfm_score 也換掉（不記）：真的那兩個用這個 repo 的 config，
    打開之後會寫 data/submission/tsfm/。要測它們的測試自己從 REAL 換回來。"""
    rd.import_src()
    steps = []
    for name in ("fill_today_open", "merge_raw_data"):
        monkeypatch.setattr(rd, name, lambda *args, _name=name, **kwargs: steps.append(_name))
    monkeypatch.setattr(rd, "run_n1", lambda t, today, phase, log: steps.append("n1"))
    monkeypatch.setattr(rd, "commit_data", lambda message: steps.append(("commit", message)) or True)
    monkeypatch.setattr(rd, "push", lambda log: steps.append("push") or True)
    monkeypatch.setattr(rd, "tsfm_step", lambda *args, **kwargs: None)
    monkeypatch.setattr(rd, "tsfm_score", lambda *args, **kwargs: None)
    return steps


def test_wrap_up_runs_tsfm_after_n1_and_before_the_single_commit(wrap, monkeypatch):
    statuses = []
    monkeypatch.setattr(rd, "tsfm_step", lambda t, today, phase, status, log: statuses.append(status) or wrap.append("tsfm"))
    monkeypatch.setattr(rd, "tsfm_score", lambda log: wrap.append("tsfm_score"))
    assert rd.wrap_up(rd.parse_args(["--sync"]), T, T, 2, "already_submitted", False, True, LOG) is True
    assert wrap == ["fill_today_open", "merge_raw_data", "n1", "tsfm",
                    ("commit", f"Daily run {T} (Phase 2): already_submitted"), "push"]
    assert statuses == ["already_submitted"]   # 這次的結果傳給 tsfm_step（只有 already_submitted 才算）
    for args, status, interrupted in [(["--sync"], "failed", False), (["--sync", "--dry-run"], "done", False),
                                      (["--sync"], "closed", False), (["--sync"], "done", True)]:
        wrap.clear()
        rd.wrap_up(rd.parse_args(args), T, T, 2, status, interrupted, True, LOG)
        assert "tsfm" not in wrap and "tsfm_score" not in wrap, (args, status, interrupted)
        assert "push" in wrap
    wrap.clear()
    assert rd.wrap_up(rd.parse_args(["--sync", "--evening"]), T, T, 2, "scored", False, True, LOG) is True
    assert wrap == ["tsfm_score", ("commit", f"Evening score {T} (Phase 2): scored"), "push"]
    wrap.clear()
    rd.wrap_up(rd.parse_args(["--sync", "--evening"]), T, T, 2, "scored", True, True, LOG)
    assert "tsfm_score" not in wrap
    wrap.clear()
    rd.wrap_up(rd.parse_args(["--evening", "--date", T]), T, T, 2, "scored", False, False, LOG)
    assert wrap == ["tsfm_score"]   # 沒有 --sync 也打分（commit 由排程那份做）


@pytest.mark.parametrize("broken", ["run_step", "score_step", "import", "config"])
def test_errors_in_the_tsfm_step_never_reach_wrap_up(wrap, monkeypatch, caplog, broken):
    def boom(*args, **kwargs):
        raise RuntimeError("子程序當掉")

    # 被測的那一半用真的 run_daily 函式；另一半留著 wrap 的假函式，不用這個 repo 的 config 跑真的 TSFM
    for name, half in (("tsfm_step", "run_step"), ("tsfm_score", "score_step")):
        if broken in (half, "import", "config"):
            monkeypatch.setattr(rd, name, REAL[name])
    if broken in ("run_step", "score_step"):
        monkeypatch.setattr(ts, broken, boom)
    elif broken == "import":
        monkeypatch.delattr(pipeline_pkg, "tsfm_shadow", raising=False)
        monkeypatch.setitem(sys.modules, "src.pipeline.tsfm_shadow", None)
    else:
        monkeypatch.setattr(rd.utils, "load_config", boom)
    with caplog.at_level(logging.WARNING):
        assert rd.wrap_up(rd.parse_args(["--sync"]), T, T, 2, "done", False, True, LOG) is True
        assert rd.wrap_up(rd.parse_args(["--sync", "--evening"]), T, T, 2, "scored", False, True, LOG) is True
    assert wrap == ["fill_today_open", "merge_raw_data", "n1", ("commit", f"Daily run {T} (Phase 2): done"), "push",
                    ("commit", f"Evening score {T} (Phase 2): scored"), "push"]
    if broken != "score_step":
        assert "TSFM 影子跑沒做完" in caplog.text
    if broken != "run_step":
        assert "TSFM 打分沒做完" in caplog.text
    assert not [r for r in caplog.records if r.levelno > logging.WARNING]


def test_wrap_up_with_a_real_fake_child_end_to_end(repo, wrap, monkeypatch, caplog):
    """wrap_up 經過 run_daily.tsfm_step 叫到假的子程序：輸出在 commit 之前寫好。"""
    monkeypatch.setenv("TSFM_TEST_MODE", "ok")
    monkeypatch.setattr(rd, "tsfm_step", REAL["tsfm_step"])
    monkeypatch.setattr(rd, "ROOT", repo.root)
    monkeypatch.setattr(rd.utils, "load_config", lambda: repo.cfg)
    monkeypatch.setattr(rd.utils, "taipei_now", lambda now=None: clock("07:26:30") if now is None else now)
    out = repo.sub / "tsfm" / f"tsfm_{T}.csv"
    monkeypatch.setattr(rd, "commit_data", lambda message: wrap.append(("commit", out.exists())) or True)
    with caplog.at_level(logging.INFO):
        assert rd.wrap_up(rd.parse_args(["--sync"]), T, T, 2, "already_submitted", False, True, LOG) is True
    assert wrap == ["fill_today_open", "merge_raw_data", "n1", ("commit", True), "push"]
    assert "TSFM 完成" in caplog.text


# ---------------------------------------------------------------- 傍晚打分


def write_csv(path: Path, fields: list, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


OLD_RUNS = ["t", "i", "run_start_utc", "made_before_open", "kernel_version", "mode", "path", "repo_sha", "k_fixed25",
            "k_posterior", "k_h3", "flags"]


def scoring_repo(root: Path, runs_fields: list) -> None:
    """兩天：2026-12-08 有 50 檔的答案（前 25 檔漲 2%、後 25 檔跌 1%），2026-12-09 只有 40 檔有答案（不打）。"""
    stocks = [f"S{j:02d}" for j in range(50)]
    sub, market = root / "data" / "submission", root / "data" / "raw" / "teacher" / "live" / "market"
    extra = {"runner": "oop", "wall_s": "250"} if "runner" in runs_fields else {}
    write_csv(sub / "tsfm" / "runs.csv", runs_fields,
              [{**{f: "" for f in runs_fields}, "t": "2026-12-08", "made_before_open": "True", **extra},
               {**{f: "" for f in runs_fields}, "t": "2026-12-09", "made_before_open": "True", **extra}])
    for t in ("2026-12-08", "2026-12-09"):
        write_csv(sub / "tsfm" / f"tsfm_{t}.csv", ["date", "stock_id", *ts.COLUMNS],
                  [{"date": t, "stock_id": s, ts.COLUMNS[0]: int(j < 25), ts.COLUMNS[1]: 1, ts.COLUMNS[2]: 0}
                   for j, s in enumerate(stocks)])
    for j, s in enumerate(stocks):
        rows = [{"date": "2026-12-08", "etl:adj_close": 102 if j < 25 else 49.5, "etl:adj_open": 100 if j < 25 else 50}]
        if j < 40:
            rows.append({"date": "2026-12-09", "etl:adj_close": 101, "etl:adj_open": 100 if j else ""})
        write_csv(market / f"{s}.csv", ["date", "etl:adj_close", "etl:adj_open"], rows)
    write_csv(sub / "shadow_scores.csv", ["date", "model", "cells", "score", "accuracy", "pred_up", "source"],
              [{"date": "2026-12-08", "model": "c2v2d", "cells": 50, "score": "0.0999", "accuracy": 0.5,
                "pred_up": 0.5, "source": "features"},
               {"date": "2026-12-08", "model": "rank_ensemble", "cells": 50, "score": "0.5", "accuracy": 0.5,
                "pred_up": 0.5, "source": "live"},
               {"date": "2026-12-08", "model": "c2v2d", "cells": 50, "score": "0.0123", "accuracy": 0.52,
                "pred_up": 0.48, "source": "live"}])


@pytest.mark.parametrize("runs_fields", [OLD_RUNS, OLD_RUNS + ["runner", "wall_s"]])
def test_evening_scores_equal_a_hand_computed_example(tmp_path, caplog, runs_fields):
    scoring_repo(tmp_path, runs_fields)
    cfg = {"data": {"submission_dir": "data/submission", "raw_dir": "data/raw"}, "daily_model": {"tsfm": {"enabled": True}}}
    with caplog.at_level(logging.INFO):
        ts.score_step(tmp_path, cfg, LOG)
    path = tmp_path / "data" / "submission" / "tsfm" / "scores.csv"
    raw = path.read_bytes()
    assert raw.startswith(b"t,model,cells,score,pred_up,made_before_open\r\n")   # 和 rp-43 的工具一樣是 CRLF
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    # 手算：前 25 檔 r = 0.02、後 25 檔 r = −0.01；12-09 只有 39 檔有效答案（一檔 adj_open 空白），不到 45 檔不打
    want = [("TSFM_ONLY_NOM_WF_25", 0.015, "25", "True"), ("TSFM_ONLY_POSTERIOR_NOM_WF", 0.005, "50", "True"),
            ("H3_CONVICTION_K_NOM_WF", -0.005, "0", "True"), ("all_down", -0.005, "0", "")]
    assert [r["t"] for r in rows] == ["2026-12-08"] * 5
    for row, (model, score, up, before) in zip(rows, want):
        assert (row["model"], row["cells"], row["pred_up"], row["made_before_open"]) == (model, "50", up, before)
        assert float(row["score"]) == pytest.approx(score, abs=1e-15)
    assert rows[4] == {"t": "2026-12-08", "model": "c2v2d", "cells": "50", "score": "0.0123", "pred_up": "24",
                       "made_before_open": "True"}   # shadow_scores.csv 同一天兩列 c2v2d 用後面那列
    assert "TSFM 打分：1 天" in caplog.text
    before = path.stat().st_mtime_ns
    caplog.clear()
    with caplog.at_level(logging.INFO):
        ts.score_step(tmp_path, cfg, LOG)   # 內容沒變：不重寫
    assert path.stat().st_mtime_ns == before and "TSFM 打分" not in caplog.text
    assert not [p for p in path.parent.iterdir() if p.name.endswith(".tmp")]


def test_scoring_is_off_when_disabled_or_nothing_ran(tmp_path):
    scoring_repo(tmp_path, OLD_RUNS)
    ts.score_step(tmp_path, {"data": {"submission_dir": "data/submission", "raw_dir": "data/raw"},
                             "daily_model": {"tsfm": {"enabled": False}}}, LOG)
    assert not (tmp_path / "data" / "submission" / "tsfm" / "scores.csv").exists()
    ts.score_step(tmp_path / "空的", {"daily_model": {"tsfm": {"enabled": True}}}, LOG)   # 沒有 runs.csv
    assert not (tmp_path / "空的").exists()


# ---------------------------------------------------------------- config、crontab、.gitignore、import


def test_the_tsfm_config_block():
    cfg = utils.load_config()
    conf = cfg["daily_model"]["tsfm"]
    assert isinstance(conf["enabled"], bool)   # 打開只改這一行（deploy/tsfm_setup.md）；關著時的行為由其他測試換 enabled 測
    assert conf["python"] == ".venv-tsfm/bin/python"
    assert conf["stage_dir"] == ".cache/tsfm/stage" and conf["cache_dir"] == ".cache/tsfm"
    assert conf["template"] == "models/tsfm_rp43/rp43f_live_cpu.ipynb" and conf["pins"] == "models/tsfm_rp43/pins.json"
    assert isinstance(conf["first_day"], str) and isinstance(conf["last_day"], str)
    assert date.fromisoformat(conf["first_day"]) <= date.fromisoformat(conf["last_day"]) <= date(2026, 12, 31)
    assert 60 <= conf["min_window_seconds"] <= conf["timeout_seconds"] <= 900   # 照 oop 實測秒數調，不釘死
    assert conf["start_before"] == "08:45" and conf["finish_by"] == "08:58"
    assert conf["threads"] == 2   # 2 才和 Kaggle 逐位元一樣
    assert conf["exchange_min_interval_seconds"] >= cfg["exchange"]["min_interval_seconds"]
    assert 1 <= conf["exchange_max_requests_per_host"] <= 40
    assert "tsfm" not in MODEL_KINDS and "tsfm" not in SHADOW_ONLY and "tsfm" not in tp.shadow_models(cfg)
    assert cfg["daily_model"]["kind"] != "tsfm" and "tsfm" not in cfg["daily_model"]["fallback"]


def test_next_slots_are_the_morning_cron_times_and_n1s():
    cfg = utils.load_config()["daily_model"]
    morning = []
    for line in (ROOT / "deploy" / "crontab.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) > 5 and parts[0].isdigit() and "run_daily.py" in line and "--evening" not in line:
            morning.append(f"{int(parts[1]):02d}:{int(parts[0]):02d}")
    assert cfg["tsfm"]["next_slots"] == cfg["n1"]["next_slots"] == sorted(morning) == SLOTS
    assert cfg["tsfm"]["slot_margin_seconds"] >= inspect.signature(rd.git).parameters["timeout"].default + rd.PUSH_WAIT


def test_tsfm_files_are_committed_and_its_environment_is_not():
    def ignored(rel):
        return subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT, capture_output=True).returncode == 0

    for rel in (".venv-tsfm/bin/python", ".cache/tsfm/stage/hf_home/x.bin", ".cache/tsfm/http/x.json",
                ".cache/tsfm/work/2026-12-08_ab/work/x", ".cache/tsfm/last_error.txt",
                "data/submission/tsfm/.tsfm_2026-12-08.csv.a1b2.tmp", "data/submission/tsfm/.scores.csv.x9.tmp"):
        assert ignored(rel), rel
    for rel in ("data/submission/tsfm/tsfm_2026-12-08.csv", "data/submission/tsfm/inputs_2026-12-08.json",
                "data/submission/tsfm/runs.csv", "data/submission/tsfm/scores.csv"):
        assert not ignored(rel), rel
    assert "data/submission" in rd.DATA_PATHS   # commit_data 用 git add DATA_PATHS，帶得到 data/submission/tsfm/
    assert rd.data_only(["data/submission/tsfm/tsfm_2026-12-08.csv", "data/submission/tsfm/runs.csv"])   # git_start 也當資料


def test_the_parent_module_is_stdlib_only_and_loaded_lazily():
    names = set()
    for node in ast.walk(ast.parse((ROOT / "src" / "pipeline" / "tsfm_shadow.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
    assert {n.split(".")[0] for n in names} <= set(sys.stdlib_module_names), names
    code = ("import sys, run_daily as rd; rd.import_src(); a = 'src.pipeline.tsfm_shadow' in sys.modules; "
            "from src.pipeline import tsfm_shadow; "
            "print(a, 'torch' in sys.modules, any('m8_tsfm' in m for m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-500:]
    assert out.stdout.split() == ["False", "False", "False"]
