"""TSFM 影子跑在排程這一側（使用者 2026-12-04）：交件之後用大型時序模型（rp-43f）算三欄，只記不交。

run_daily.wrap_up 在 n1 之後、commit 之前叫 run_step；傍晚打分（--evening）在 commit 之前叫 score_step。
三欄的輸出和這次的資料同一個 commit 推上去，不另外 commit、push。

子程序是 src/models/m8_tsfm_rp43.py，用 daily_model.tsfm.python（.venv-tsfm）開，這支只開子程序、不 import 它。
這支只用標準函式庫，也不 import run_daily（排程時它是 __main__）和 src.pipeline.utils：載入失敗只少了 TSFM。
兩個入口都不丟錯，出事只記 WARNING。config 都用 .get() 讀；enabled 不是 true 時不開子程序、不叫 git。

run_step 全部成立才開子程序：
    enabled；Phase 2；t 是台北今天；first_day <= t <= last_day；這次的狀態是 already_submitted（這次沒有上傳也沒有
    重交：網站上已經有那天的檔，shadow_<t>.csv 是之前的時段寫的）；台北時間早於 start_before；
    tsfm/tsfm_<t>.csv 還沒有（一天一次）；shadow_<t>.csv 有，而且之後不會重做（redo_may_follow）；
    可以跑的時間（window）不少於 min_window_seconds；最後動到 shadow_<t>.csv 的 commit 已經在 origin/<分支>
    （本機的追蹤分支），工作目錄的檔和那個 commit 的內容逐位元組一樣（committed_shadow）。那個 commit 就是 --repo-sha。
實際上是寫出 shadow_<t>.csv 的下一個時段（通常 07:25），結果大約 07:30 出來。
"""

import csv
import io
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from datetime import date, datetime, time as clock_time
from pathlib import Path
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
BRANCH = "claude/stock-market-challenger"   # run_daily 會傳自己的 BRANCH 進來
MODULE = "src.models.m8_tsfm_rp43"   # 只用子程序叫（它跑的程式會 import torch）
GIT_TIMEOUT = 60   # 這裡的 git 都只讀本機，不連網
DEADLINE_ENV = "TSFM_DEADLINE"   # 和 m8 的 DEADLINE_ENV 一樣：父程序（run_daily）被砍掉時子程序到這個時間自己停
DEADLINE_GRACE = 30   # 比父程序的逾時晚這麼多秒：父程序還在時由它砍、記 log
# 子程序的回傳碼：意思、下一步
CODES = {2: ("輸入還沒好", "下一個時段再試"), 3: ("範本、pins、stage 或套件版本對不上", "要人看 deploy/tsfm_setup.md"),
         4: ("另一個 TSFM 子程序還在跑", "下一個時段再試"), 5: ("輸出沒通過檢查", "要人看 deploy/tsfm_setup.md")}
COLUMNS = ("TSFM_ONLY_NOM_WF_25", "TSFM_ONLY_POSTERIOR_NOM_WF", "H3_CONVICTION_K_NOM_WF")
SCORE_FIELDS = ["t", "model", "cells", "score", "pred_up", "made_before_open"]
MIN_CELLS = 45   # 有答案的股票不到這麼多就先不打分（和 rp-43 的打分工具一樣）


# ================================================================ 早上：開子程序


def run_step(root, cfg: dict, t: str, today: str, phase, log, *, now=None, branch: str = BRANCH,
             status=None) -> None:
    """TSFM 影子跑的一次嘗試。status 是這次 run_daily 的結果（submit_today 回傳的）。條件見檔頭；
    不成立的大多安靜跳過或記一行 INFO。不丟錯。"""
    try:
        conf = tsfm_conf(cfg)
        if not conf.get("enabled"):
            return
        if phase != 2 or t != today:
            return
        if not str(conf.get("first_day", "")) <= t <= str(conf.get("last_day", "")):
            return
        if status != "already_submitted":   # done、not_open、same…：這次剛交或還沒交，之後可能還會交或重做
            log.info("TSFM：這次的結果是 %s，不是 already_submitted，下一個時段再算", status)
            return
        root = Path(root)
        now = now or datetime.now(TAIPEI)
        start_before = str(conf.get("start_before", "08:45"))
        if now >= clock_on(t, start_before):
            log.info("TSFM：已經過了 %s，今天不再開始", start_before)
            return
        sub = submission_dir(root, cfg)
        if (sub / "tsfm" / f"tsfm_{t}.csv").exists():
            return   # 今天已經算好了
        shadow = sub / f"shadow_{t}.csv"
        if not shadow.exists():
            log.info("TSFM：還沒有 shadow_%s.csv，這次不算", t)
            return
        why = redo_may_follow(cfg, conf, sub, t, now)
        if why:
            log.info("TSFM：%s，等重做的機會過了再算", why)
            return
        python = root / str(conf.get("python", ".venv-tsfm/bin/python"))
        stage = root / str(conf.get("stage_dir", ".cache/tsfm/stage"))
        for path, name in ((python, "python"), (stage, "stage_dir")):
            if not path.exists():
                log.warning("TSFM：沒有 %s（%s，裝法見 deploy/tsfm_setup.md），今天不算", conf.get(name), name)
                return
        floor = float(conf.get("min_window_seconds", 300))
        timeout, limit = window(conf, t, now)
        if timeout < floor:
            log.info("TSFM：可以跑的時間只有 %.0f 秒（%s），不到 %.0f 秒，這次不算", max(timeout, 0), limit, floor)
            return
        checked = time.monotonic()
        found = committed_shadow(root, shadow, branch, log)
        if found is None:
            return
        timeout -= time.monotonic() - checked   # 上面的 git 用掉的時間也算
        if timeout < floor:
            log.info("TSFM：可以跑的時間只剩 %.0f 秒，不到 %.0f 秒，這次不算", max(timeout, 0), floor)
            return
        run_child(root, cfg, conf, t, found, stage, python, timeout, log)
    except Exception as e:
        log.warning("TSFM 影子跑沒做完（%s）：不影響交件", describe(e))


def run_child(root: Path, cfg: dict, conf: dict, t: str, found: tuple, stage: Path, python: Path, timeout: float,
              log) -> None:
    """在新的暫存資料夾（cache_dir/work/ 底下，跑完就刪）開子程序。cwd 是這次的 work，不是 repo。
    shadow_<t>.csv 從 commit 裡的內容另存一份給子程序（--shadow-csv），子程序用它回應 raw GitHub 的那個網址。"""
    sha, blob = found
    cache = root / str(conf.get("cache_dir", ".cache/tsfm"))
    (cache / "work").mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix=f"{t}_", dir=cache / "work"))
    try:
        work = run_dir / "work"
        work.mkdir()
        shadow_copy = run_dir / f"shadow_{t}.csv"
        shadow_copy.write_bytes(blob)
        command = child_command(root, cfg, conf, t, sha, shadow_copy, stage, work, cache, python)
        env = child_env(root, conf, stage)
        env[DEADLINE_ENV] = f"{time.time() + timeout + DEADLINE_GRACE:.0f}"
        started = time.monotonic()
        code, out, err = call(command, work, env, timeout)
        seconds = time.monotonic() - started
        if code not in (0, 4):   # 逾時或被砍（例如記憶體不夠）在寫檔和改名之間時留下的暫存檔；
            for tmp in (submission_dir(root, cfg) / "tsfm").glob(".*.tmp"):   # 4 是另一個子程序還在跑，不能刪它的
                tmp.unlink(missing_ok=True)
        if code is None and (submission_dir(root, cfg) / "tsfm" / f"tsfm_{t}.csv").exists():
            log.warning("TSFM 已經寫好，在存快取或收尾時超過 %.0f 秒被砍；不影響交件，這次的回應沒存進快取", timeout)
        elif code is None:
            log.warning("TSFM 超過 %.0f 秒，子程序整組砍掉了；不影響交件，下一個時段再試", timeout)
        elif code == 0:
            log.info("TSFM 完成（%.0f 秒）：%s", seconds, redact(out, root) or "沒有輸出")
        elif code in CODES:
            meaning, hint = CODES[code]
            log.warning("TSFM 沒算（%s，%.0f 秒）：%s；不影響交件，%s", meaning, seconds, redact(err or out, root), hint)
        else:
            log.warning("TSFM 失敗（回傳碼 %d，%.0f 秒）：%s；不影響交件", code, seconds, redact(err or out, root))
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def child_command(root: Path, cfg: dict, conf: dict, t: str, sha: str, shadow_copy: Path, stage: Path, work: Path,
                  cache: Path, python: Path) -> list:
    """子程序的命令列（和 m8 約定的介面，不能改）。cwd 不是 repo，所以路徑都是絕對的。"""
    return [str(python), "-m", MODULE, "--date", t, "--repo-sha", sha, "--shadow-csv", str(shadow_copy),
            "--submission-dir", str(submission_dir(root, cfg)), "--stage-dir", str(stage), "--work-dir", str(work),
            "--cache-dir", str(cache),
            "--template", str(root / str(conf.get("template", "models/tsfm_rp43/rp43f_live_cpu.ipynb"))),
            "--pins", str(root / str(conf.get("pins", "models/tsfm_rp43/pins.json"))),
            "--exchange-min-interval", f"{float(conf.get('exchange_min_interval_seconds', 6.5)):g}",
            "--exchange-max-requests", str(int(conf.get("exchange_max_requests_per_host", 40)))]


def child_env(root: Path, conf: dict, stage: Path) -> dict:
    """子程序的環境變數：拿掉帳密（COURSE_*），執行緒固定（2 才和 Kaggle 逐位元一樣），Hugging Face 不連網。"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("COURSE_")}
    threads = str(int(conf.get("threads", 2)))
    env.update(PYTHONPATH=str(root), OMP_NUM_THREADS=threads, MKL_NUM_THREADS=threads,
               HF_HOME=str(stage / "hf_home"), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    return env


def call(command: list, cwd: Path, env: dict, timeout: float) -> tuple:
    """開子程序等它結束，回傳 (回傳碼, stdout, stderr)；逾時回傳 (None, "", "")。
    子程序自成一個 process group：逾時或被中斷時整組砍掉，它開的孫程序也不會留下來。
    輸出用 UTF-8 解碼，解不開的換成替代字元（不照 cron 的語系）。"""
    proc = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_group(proc)
        return None, "", ""
    except BaseException:
        kill_group(proc)
        raise
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def kill_group(proc) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()
    try:
        proc.communicate(timeout=10)
    except Exception:
        pass


# ================================================================ 開子程序之前的檢查


def tsfm_conf(cfg) -> dict:
    conf = ((cfg or {}).get("daily_model") or {}).get("tsfm")
    return conf if isinstance(conf, dict) else {}


def submission_dir(root: Path, cfg: dict) -> Path:
    return Path(root) / str((cfg.get("data") or {}).get("submission_dir", "data/submission"))


def redo_may_follow(cfg: dict, conf: dict, sub: Path, t: str, now: datetime):
    """之後的排程可能重做（run_daily.redo_wanted）時回傳原因，不會時回傳 None。
    重做會重寫 shadow_<t>.csv，TSFM 要等它定下來。不會重做的：submit.redo_incomplete 不是 true；
    complete_<t>.json 沒有或讀不了；complete 不是 false；已經重交過（replaced_site_id）；
    現在之後、submit.redo_latest（08:44）之前沒有排程時段了（例如 08:25 那次）。"""
    submit = cfg.get("submit") or {}
    if not submit.get("redo_incomplete", False):
        return None
    try:
        record = json.loads((sub / f"complete_{t}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("complete") is not False or record.get("replaced_site_id") is not None:
        return None
    latest = clock_on(t, submit.get("redo_latest", "08:44"))
    later = [slot for slot in slots(conf, t) if now < slot < latest]
    if not later:
        return None
    return f"排程交的那份資料不完整，{later[0]:%H:%M} 的排程可能重做"


def window(conf: dict, t: str, now: datetime) -> tuple:
    """可以跑的秒數和決定它的那一項（給 log）。和 run_daily.n1_timeout 一樣：timeout_seconds、到 finish_by 的秒數、
    到 next_slots 裡晚於現在的第一個時段的秒數減 slot_margin_seconds（留給 commit、push），取最小的。
    run_daily 的鎖在子程序跑的時候還拿著，所以不能佔到下一個時段。"""
    finish_by = conf.get("finish_by", "08:58")
    limits = [(float(conf.get("timeout_seconds", 600)), "timeout_seconds"),
              ((clock_on(t, finish_by) - now).total_seconds(), f"到 {finish_by}")]
    later = sorted(slot for slot in slots(conf, t) if slot > now)
    if later:
        margin = float(conf.get("slot_margin_seconds", 210))
        limits.append(((later[0] - now).total_seconds() - margin,
                       f"到下一個排程時段 {later[0]:%H:%M}，扣掉留給 commit、push 的 {margin:.0f} 秒"))
    return min(limits, key=lambda item: item[0])


def slots(conf: dict, t: str) -> list:
    return [clock_on(t, s) for s in conf.get("next_slots") or []]


def clock_on(t: str, hhmm) -> datetime:
    hour, minute = (int(x) for x in str(hhmm).split(":"))
    return datetime.combine(date.fromisoformat(t), clock_time(hour, minute), TAIPEI)


def committed_shadow(root: Path, shadow: Path, branch: str, log):
    """最後動到 shadow_<t>.csv 的 commit 和那個 commit 裡的內容：(sha, bytes)。
    還沒 commit、那個 commit 還沒推上 origin/<branch>（本機的追蹤分支）、或工作目錄的檔和它不一樣時回傳 None。"""
    rel = shadow.resolve().relative_to(root.resolve()).as_posix()
    r = git(root, "log", "-1", "--format=%H", "--", rel)
    sha = r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""
    if not sha:
        log.info("TSFM：%s 還沒 commit，下一個時段再算", shadow.name)
        return None
    if git(root, "merge-base", "--is-ancestor", sha, f"refs/remotes/origin/{branch}").returncode != 0:
        log.info("TSFM：%s 那個 commit（%s）還沒推上 GitHub，下一個時段再算", shadow.name, sha[:8])
        return None
    blob = git(root, "show", f"{sha}:{rel}")
    if blob.returncode != 0 or blob.stdout != shadow.read_bytes():
        log.info("TSFM：%s 和 commit %s 裡的不一樣（之後的 commit 會帶上），下一個時段再算", shadow.name, sha[:8])
        return None
    return sha, blob.stdout


def git(root: Path, *args):
    """跑 git（只讀本機），輸出是 bytes。逾時回傳 returncode 124，不丟錯。"""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=GIT_TIMEOUT, env=env)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(["git", *args], 124, b"", b"")


# ================================================================ 傍晚：打分


def score_step(root, cfg: dict, log) -> None:
    """傍晚打分（--evening）：照官方的算法替每天的三欄打分，寫 data/submission/tsfm/scores.csv。
    score = mean((2·pred − 1)·r)，r = adj_close ÷ adj_open − 1，答案讀 data/raw/teacher/live/market/。
    另記 all_down（全猜跌）和 shadow_scores.csv 裡 c2v2d 那天的分數。有答案的股票不到 MIN_CELLS 檔的日子先不打。
    和 rp-43 的打分工具（score_rp43f_shadow.py）一樣的欄位和算法。內容沒變就不重寫。不丟錯。"""
    try:
        conf = tsfm_conf(cfg)
        if not conf.get("enabled"):
            return
        root = Path(root)
        sub = submission_dir(root, cfg)
        if not (sub / "tsfm" / "runs.csv").exists():
            return
        market = root / str((cfg.get("data") or {}).get("raw_dir", "data/raw")) / "teacher" / "live" / "market"
        table = score_table(sub, market)
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=SCORE_FIELDS)
        writer.writeheader()
        writer.writerows(table)
        text = buffer.getvalue().encode("utf-8")
        path = sub / "tsfm" / "scores.csv"
        if path.exists() and path.read_bytes() == text:
            return
        write_atomic(path, text)
        log.info("TSFM 打分：%d 天，寫好 tsfm/scores.csv", len({row["t"] for row in table}))
    except Exception as e:
        log.warning("TSFM 打分沒做完（%s）：只影響 data/submission/tsfm/scores.csv", describe(e))


def score_table(sub: Path, market: Path) -> list:
    """scores.csv 的每一列（runs.csv 的順序，每天三欄、all_down、c2v2d）。"""
    prod = {}
    ledger = sub / "shadow_scores.csv"
    if ledger.exists():
        for r in rows_of(ledger):
            if r.get("model") == "c2v2d":
                prod[r.get("date")] = r   # 同一天有兩列時用後面那列
    answers = {}
    table = []
    for run in rows_of(sub / "tsfm" / "runs.csv"):
        t = run.get("t")
        path = sub / "tsfm" / f"tsfm_{t}.csv"
        if not path.exists():
            continue
        preds = rows_of(path)
        r = {p["stock_id"]: day_return(market, answers, t, p["stock_id"]) for p in preds}
        have = [p for p in preds if r[p["stock_id"]] is not None]
        if len(have) < MIN_CELLS:
            continue
        n = len(have)
        for c in COLUMNS:
            s = sum((2 * int(p[c]) - 1) * r[p["stock_id"]] for p in have) / n
            table.append({"t": t, "model": c, "cells": n, "score": repr(s), "pred_up": sum(int(p[c]) for p in have),
                          "made_before_open": run.get("made_before_open", "")})
        down = -sum(r[p["stock_id"]] for p in have) / n
        table.append({"t": t, "model": "all_down", "cells": n, "score": repr(down), "pred_up": 0, "made_before_open": ""})
        if t in prod:
            table.append({"t": t, "model": "c2v2d", "cells": prod[t]["cells"], "score": prod[t]["score"],
                          "pred_up": round(float(prod[t]["pred_up"]) * float(prod[t]["cells"])),
                          "made_before_open": "True"})
    return table


def day_return(market: Path, answers: dict, t: str, stock: str):
    """老師 Live 裡這檔 t 那天的 adj_close ÷ adj_open − 1；沒有那天、值是空的或不是正數回傳 None。"""
    if stock not in answers:
        path = market / f"{stock}.csv"
        answers[stock] = {r.get("date"): r for r in rows_of(path)} if path.exists() else {}
    row = answers[stock].get(t)
    if row is None:
        return None
    try:
        o, c = float(row["etl:adj_open"]), float(row["etl:adj_close"])
    except (KeyError, TypeError, ValueError):
        return None
    return c / o - 1 if o > 0 and c > 0 else None


def rows_of(path: Path) -> list:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# ================================================================ 小工具


def write_atomic(path: Path, data: bytes) -> None:
    """先寫 .<檔名>.<亂碼>.tmp 再換名（.gitignore 的 data/submission/**/.*.tmp 不會被 commit）。"""
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def redact(text: str, root: Path) -> str:
    """子程序的輸出寫進 log 前先把路徑換成相對的（和 run_daily.n1_output 一樣）：log 會推上 GitHub，
    不寫出主機的家目錄。先換 repo 根目錄，再換家目錄，最後才截短。"""
    text = (text or "").replace(str(root), ".")
    for home in sorted({str(Path.home()), str(Path.home().resolve())}, key=len, reverse=True):
        text = text.replace(home, "~")
    return " ".join(text.split())[-300:]


def describe(e: BaseException) -> str:
    """和 run_daily.describe 一樣：RuntimeError、ValueError 印出訊息，其他只寫類別。"""
    return f"{type(e).__name__}: {str(e)[:300]}" if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
