"""TSFM 影子跑的子程序（使用者 2026-12-04）：在 oop 用凍結的 rp-43f live CPU cells 算三個大模型欄，只記不交。

三個欄：TSFM_ONLY_NOM_WF_25、TSFM_ONLY_POSTERIOR_NOM_WF、H3_CONVICTION_K_NOM_WF。cells 是 Kaggle rp-43f
（gen_rp43f.py --mode live --cpu-only）產生的 notebook，模板在 models/tsfm_rp43/rp43f_live_cpu.ipynb，t 和 commit
換成兩個哨兵字串。這支程式只換哨兵、換路徑、接網路，cells 的程式一個字都不改。

怎麼跑：run_daily.py 收尾時（N1 之後、commit 之前）用 .venv-tsfm 的 Python 以子程序執行，cwd 是這次專用的工作資料夾：
    .venv-tsfm/bin/python -m src.models.m8_tsfm_rp43 --date T --repo-sha SHA --shadow-csv PATH \\
      --submission-dir DIR --stage-dir DIR --work-dir DIR --cache-dir DIR \\
      --template PATH --pins PATH --exchange-min-interval 6.5 --exchange-max-requests 40
不在 src/models/__init__.py 的 MODEL_KINDS（不能填在 kind、fallback、shadow）。最上層只 import 標準函式庫；
torch 等套件由 cells 自己 import。相對路徑都從 repo 根目錄算（cwd 是工作資料夾）。

步驟：
    1. 拿 stage_dir/.tsfm.lock（拿不到回傳 4）。
    2. 模板的 sha256、code cell 數、哨兵次數要等於 pins.json，驗證過那組渲染出來的雜湊也要對；stage 的檔案大小、
       兩個程式 clone 的 commit、套件版本、執行緒數，和 --verify-stage 留下的 stamp 也要對（回傳 3）。
    3. 換哨兵（t、commit），再換路徑：/tmp/Kronos、/tmp/timesfm、/tmp/hf/ 指到 stage（只讀），
       /tmp/rp43f_cache/ 指到工作資料夾；TW_WORK 是工作資料夾、TW_INPUT 是 stage/input、HF_HOME 是 stage/hf_home。
    4. 在同一個 globals 依序執行 code cells。cells 的 `python -m pip` 跳過（套件已裝好），git clone 一律擋下。
       網路（只換 urllib，cells 本身不改）：
       - 證交所、櫃買：t 之前的單日資料先查 <cache-dir>/http/ 的重播快取，有就不連線也不等。
         真的連線時每個主機間隔至少 --exchange-min-interval 秒（第一次之前也等），每個主機最多
         --exchange-max-requests 次，超過就回傳 2。cells 的 get_json 自己的 1.5 秒等待改成 0（定義它的 cell 跑完後改預設值）。
       - raw GitHub 的 shadow_<t>.csv：直接給 --shadow-csv 的內容（父程序從 git 物件寫出），不連線。
       - Yahoo：不動（cells 的 PacedSession 每個請求間隔至少 2 秒）。其他用 urllib 的主機一律擋下。
    5. 檢查輸出（同 check_rp43f_output.py）：50 列、date 欄是 t、三欄只有 0/1、固定 25 檔那欄剛好 25、mode live、
       repo_sha 對、no_label_read 有寫、shadow csv 有讀到（不對回傳 5）。
    6. 寫進 <submission-dir>/tsfm/：inputs_<t>.json（路徑換掉）、runs.csv（t 那列，多 runner、wall_s 兩欄）、
       最後才是 tsfm_<t>.csv（父程序用它判斷今天做完了）。都先寫暫存檔再改名。
    7. 這次新抓、而且能存的回應才搬進重播快取，然後 os._exit(0)（不等直譯器收尾）。
父程序給了環境變數 TSFM_DEADLINE 時，另開一個 thread 看著：過了截止時間或父程序不在了（run_daily 被砍），
子程序整組自己砍掉，不會留著佔記憶體和鎖。證交所、櫃買的 3xx 轉址不跟（同 step1_crawler），當成資料還沒好。

快取的規則：只存六個單日端點（MI_INDEX、T86、MI_MARGN、櫃買 otc、insti、margin），日期早於 t，
stat 是 ok、回應的 date 等於要的那天、資料列不是空的；那天有 chips_incomplete 旗標就整天不存。
除權息區間（TWT49U、exDailyQ）和休市日程表每次都連線。

回傳碼：0 寫好了；2 資料還沒好（下一個時段再試）；3 模板、pins、stage、套件版本對不上；4 另一個子程序拿著鎖；
5 輸出沒通過檢查；其他（1）是程式出錯。原因寫在 stderr 的最後一行，細節在 <cache-dir>/last_error.txt（路徑已換掉）。

另外兩個模式（不寫 data/）：
    --verify-stage    stage 每個檔重算 sha256、clone 的 commit 和 git status、套件版本、模板和驗證過那組的渲染雜湊；
                      都對時寫 stage/.tsfm.stamp.json（每個檔的 inode、修改時間、大小），之後每次跑都比
    --print-manifest  印出 stage 的清單（重做 pins.json 用）
"""

import argparse
import builtins
import contextlib
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import resource
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]   # repo 根目錄（這個檔在 src/models/）
TAIPEI = ZoneInfo("Asia/Taipei")
CODE_OK, CODE_CRASH, CODE_INPUTS, CODE_PINS, CODE_BUSY, CODE_INVALID = 0, 1, 2, 3, 4, 5
CODE_MEANING = {CODE_INPUTS: "資料還沒好", CODE_PINS: "模板、pins、stage 或套件版本對不上",
                CODE_BUSY: "另一個子程序拿著鎖", CODE_INVALID: "輸出沒通過檢查"}
DEFAULT_TEMPLATE = "models/tsfm_rp43/rp43f_live_cpu.ipynb"
DEFAULT_PINS = "models/tsfm_rp43/pins.json"
LOCK_NAME = ".tsfm.lock"
STAMP_NAME = ".tsfm.stamp.json"   # --verify-stage 通過時寫：清單上每個檔的 (inode, mtime_ns, 大小)，每次跑都比
DEADLINE_ENV = "TSFM_DEADLINE"   # 父程序給的截止時間（Unix 秒）：父程序被砍掉時子程序靠它自己停（命令列不變）
OUTDIR = "rp43f"   # cells 的 OUT = TW_WORK / "rp43f"
COLS3 = ("TSFM_ONLY_NOM_WF_25", "TSFM_ONLY_POSTERIOR_NOM_WF", "H3_CONVICTION_K_NOM_WF")
RUN_FIELDS_OLD = ["t", "i", "run_start_utc", "made_before_open", "kernel_version", "mode", "path",
                  "repo_sha", "k_fixed25", "k_posterior", "k_h3", "flags"]
RUN_FIELDS = RUN_FIELDS_OLD + ["runner", "wall_s"]
REPO_RAW = "https://raw.githubusercontent.com/jiangjiangian/ml-final-2026-fall"   # cells 的 __REPO_RAW__

# cells 裡固定的 /tmp 路徑 → (換到哪裡, 全部 code cells 裡應該出現的次數)。stage 只讀，rp43f_cache 每次重建。
REMAPS = {'"/tmp/Kronos"': ("stage", 1), '"/tmp/timesfm"': ("stage", 1),
          'f"/tmp/hf/': ("stage", 1), 'f"/tmp/rp43f_cache/': ("work", 1)}
ALLOWED_KAGGLE = ('"/kaggle/working"', '"/kaggle/input"')   # setup cell 的預設值，TW_WORK、TW_INPUT 蓋過
# 用文字找 cell（不靠編號）：每個記號要剛好在一個 code cell 裡
GET_JSON_MARK = "def get_json(url, gap=1.5):"
INPUT_FIRST_MARK = "CANDS = pd.bdate_range("   # 從這個 cell 到 INPUT_LAST_MARK 的 cell 是抓資料的階段，出錯算資料還沒好
INPUT_LAST_MARK = 'SYMS = ("^SOX"'

# stage 的內容（相對 stage_dir）。pins.json 的 stage.files 是這五個地方的清單。
STAGE_LAYOUT = {
    "hf_home": "HF_HOME：TimesFM 2.5、TTM r2.1 的 Hugging Face 快取（download_pinned 讀）",
    "tmp/hf": "cells 的 /tmp/hf/：Kronos-small、Kronos-Tokenizer-base（snapshot_download 的 local_dir）",
    "tmp/Kronos": "cells 的 /tmp/Kronos：Kronos 程式碼的 git clone",
    "tmp/timesfm": "cells 的 /tmp/timesfm：TimesFM 程式碼的 git clone",
    "input": "TW_INPUT（Kaggle 的 /kaggle/input）：notebooks/modelnovice/<slug>/<outdir>/，live 用到的五個來源",
}
EXCHANGE_HOSTS = ("www.twse.com.tw", "www.tpex.org.tw")
# 可以進重播快取的單日端點（主機, 路徑）→ 名字。其他證交所、櫃買網址每次都連線。
DAY_ENDPOINTS = {
    ("www.twse.com.tw", "/rwd/zh/afterTrading/MI_INDEX"): "twse_mi_index",
    ("www.twse.com.tw", "/rwd/zh/fund/T86"): "twse_t86",
    ("www.twse.com.tw", "/rwd/zh/marginTrading/MI_MARGN"): "twse_mi_margn",
    ("www.tpex.org.tw", "/www/zh-tw/afterTrading/otc"): "tpex_otc",
    ("www.tpex.org.tw", "/www/zh-tw/insti/dailyTrade"): "tpex_insti",
    ("www.tpex.org.tw", "/www/zh-tw/margin/balance"): "tpex_margin",
}


class TsfmStop(Exception):
    """這次不算。code 是回傳碼，訊息是自己寫的短句。"""

    def __init__(self, message: str, code: int = CODE_CRASH):
        super().__init__(message)
        self.code = code


class InputsNotReady(BaseException):
    """在 cells 裡丟的：連線次數超過上限。繼承 BaseException，get_json 的 except Exception 不會接住重試。"""


class ShimRefused(BaseException):
    """在 cells 裡丟的：不該有的連線或 git clone（stage 不完整、渲染錯）。shadow cell 的 except Exception 也接不住。"""


# ================================================================ 小工具


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 22), b""):
            digest.update(block)
    return digest.hexdigest()


def repo_path(value: str) -> Path:
    """相對路徑從 repo 根目錄算（子程序的 cwd 是工作資料夾，不是 repo）。"""
    path = Path(value).expanduser()
    return (path if path.is_absolute() else ROOT / path).resolve()


def write_tmp(path: Path, data: bytes) -> str:
    """在同一個資料夾寫暫存檔（.<檔名>.<亂碼>.tmp，.gitignore 的 data/submission/**/.*.tmp），回傳暫存檔路徑。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp, 0o644)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return tmp


def write_atomic(path: Path, data: bytes) -> None:
    tmp = write_tmp(path, data)
    try:
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def taipei_day(text: str):
    """YYYY-MM-DD → date；格式不對回 None。"""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


class Redactor:
    """寫出去的文字和 JSON：工作資料夾、stage、快取、repo 根目錄、家目錄（和它們的實際路徑）換成代號。
    長的先換，免得家目錄先換掉後其他路徑對不上。"""

    def __init__(self, pairs):
        table = {}
        for path, label in pairs:
            if path is None:
                continue
            for form in {str(path), os.path.realpath(str(path))}:
                if form and form != "/":
                    table.setdefault(form, label)
        self.pairs = sorted(table.items(), key=lambda kv: len(kv[0]), reverse=True)

    def text(self, value: str) -> str:
        for old, new in self.pairs:
            value = value.replace(old, new)
        return value

    def obj(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.obj(v) for v in value]
        if isinstance(value, dict):
            return {self.text(k) if isinstance(k, str) else k: self.obj(v) for k, v in value.items()}
        return value


def default_redactor(*paths) -> Redactor:
    labels = ("<work>", "<stage>", "<cache>")
    pairs = list(zip(paths, labels)) + [(ROOT, "<repo>"), (Path.home(), "~")]
    return Redactor(pairs)


# ================================================================ 模板、pins、渲染


def load_pins(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise TsfmStop(f"讀不到 pins.json：{e}", CODE_PINS)


def code_cells(template_bytes: bytes) -> list:
    nb = json.loads(template_bytes.decode("utf-8"))
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]


def load_template(path: Path, pins: dict) -> list:
    """模板的 sha256 和 code cell 數要等於 pins，回傳 code cells（還有哨兵）。"""
    try:
        data = path.read_bytes()
    except OSError as e:
        raise TsfmStop(f"讀不到模板：{e}", CODE_PINS)
    want = (pins.get("template") or {}).get("sha256")
    if sha256_bytes(data) != want:
        raise TsfmStop(f"模板的 sha256 {sha256_bytes(data)[:12]} 不是 pins 記的 {str(want)[:12]}", CODE_PINS)
    cells = code_cells(data)
    if len(cells) != pins["template"].get("code_cells"):
        raise TsfmStop(f"模板有 {len(cells)} 個 code cell，pins 記 {pins['template'].get('code_cells')}", CODE_PINS)
    return cells


def render(cells: list, pins: dict, t: str, repo_sha: str) -> list:
    """把兩個哨兵換成 t 和 commit。只換 code cells 裡加引號的字串，次數要等於 pins。"""
    day = taipei_day(t)
    if not (re.fullmatch(r"2026-12-\d{2}", t or "") and day and day.weekday() < 5):
        raise TsfmStop(f"t 要是 2026 年 12 月的平日（YYYY-MM-DD），拿到 {t!r}", CODE_PINS)
    if not re.fullmatch(r"[0-9a-f]{40}", repo_sha or ""):
        raise TsfmStop("commit 要是 40 個小寫十六進位字", CODE_PINS)
    joined = "\n".join(cells)
    out = list(cells)
    for key, value in (("t", t), ("repo_sha", repo_sha)):
        ent = pins["sentinels"][key]
        quoted = f'"{ent["literal"]}"'
        if joined.count(quoted) != ent["count"]:
            raise TsfmStop(f"哨兵 {key} 在 code cells 出現 {joined.count(quoted)} 次，pins 記 {ent['count']}", CODE_PINS)
        out = [c.replace(quoted, f'"{value}"') for c in out]
    return out


def rendered_sha256(cells: list) -> str:
    """渲染後（換完哨兵、還沒換路徑）的 code cells 用換行接起來的 sha256（pins.json 的 validated.rendered_code_sha256）。"""
    return sha256_bytes("\n".join(cells).encode("utf-8"))


def remap(cells: list, stage: Path, work: Path) -> list:
    """換 /tmp 路徑。次數在換之前的文字上數：/tmp/ 和 /kaggle/ 的總次數要剛好等於要換的和允許的，
    所以不會漏掉別的 /tmp 路徑（測試時 tmp_path 本身在 /tmp 底下，不能在換完的文字上找）。"""
    base = {"stage": str(stage), "work": str(work)}
    for path in base.values():
        if any(ch in path for ch in '{}"\\\n\''):
            raise TsfmStop(f"路徑有不能放進 f-string 的字元：{path}", CODE_PINS)
    joined = "\n".join(cells)
    for old, (_, n) in REMAPS.items():
        if joined.count(old) != n:
            raise TsfmStop(f"{old} 出現 {joined.count(old)} 次，應該 {n} 次", CODE_PINS)
    if joined.count("/tmp/") != sum(n for _, n in REMAPS.values()):
        raise TsfmStop("cells 裡有沒換到的 /tmp 路徑", CODE_PINS)
    if joined.count("/kaggle/") != sum(joined.count(a) for a in ALLOWED_KAGGLE):
        raise TsfmStop("cells 裡有沒換到的 /kaggle 路徑", CODE_PINS)
    out = []
    for src in cells:
        for old, (where, _) in REMAPS.items():
            src = src.replace(old, old.replace("/tmp/", f"{base[where]}/tmp/", 1))
        out.append(src)
    return out


def find_cell(cells: list, mark: str) -> int:
    hits = [i for i, c in enumerate(cells) if mark in c]
    if len(hits) != 1:
        raise TsfmStop(f"記號 {mark!r} 在 {len(hits)} 個 cell 裡，應該 1 個", CODE_PINS)
    return hits[0]


# ================================================================ stage、版本


def _skipped(rel: str) -> bool:
    """清單不收的：鎖檔、__pycache__、.git 內部、Hugging Face 的 .lock 和 xet 紀錄（下載時留下的，不影響計算）。"""
    parts = rel.split("/")
    return (rel in (LOCK_NAME, STAMP_NAME) or "__pycache__" in parts or ".git" in parts or rel.endswith(".lock")
            or rel.startswith("hf_home/xet/"))


def stage_manifest(stage: Path, with_sha: bool = True) -> dict:
    """STAGE_LAYOUT 五個地方的清單：一般檔記 bytes、sha256，符號連結記指到哪裡（HF 的 snapshots 是連結）。"""
    files, links = {}, {}
    for top in STAGE_LAYOUT:
        base = stage / top
        if not base.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            for name in list(dirnames) + filenames:
                full = Path(dirpath) / name
                rel = full.relative_to(stage).as_posix()
                if _skipped(rel):
                    continue
                if full.is_symlink():
                    links[rel] = os.readlink(full)
                elif full.is_file():
                    ent = {"bytes": full.stat().st_size}
                    if with_sha:
                        ent["sha256"] = sha256_file(full)
                    files[rel] = ent
            dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()
                           and not _skipped((Path(dirpath) / d).relative_to(stage).as_posix())]
    return {"files": dict(sorted(files.items())), "links": dict(sorted(links.items()))}


def clone_head(clone: Path) -> str:
    """clone 現在的 commit（讀 .git/HEAD，不叫 git）。"""
    head = (clone / ".git" / "HEAD").read_text().strip()
    if not head.startswith("ref: "):
        return head
    ref = head[5:]
    if (clone / ".git" / ref).is_file():
        return (clone / ".git" / ref).read_text().strip()
    packed = clone / ".git" / "packed-refs"
    for line in packed.read_text().splitlines() if packed.is_file() else []:
        if line.endswith(" " + ref):
            return line.split()[0]
    return ""


def check_stage(stage: Path, pins: dict, full: bool = False) -> list:
    """stage 和 pins 不同的地方（空的 list 是對）。每次跑只看大小、連結、clone 的 commit；full 再重算 sha256、
    看 clone 的 git status。清單外多出來的檔不算錯（見 stage_extras）。"""
    problems = []
    spec = pins.get("stage") or {}
    for rel, ent in (spec.get("files") or {}).items():
        path = stage / rel
        if path.is_symlink() or not path.is_file():
            problems.append(f"缺 {rel}")
        elif path.stat().st_size != ent["bytes"]:
            problems.append(f"{rel} 大小 {path.stat().st_size}，應該 {ent['bytes']}")
        elif full and sha256_file(path) != ent["sha256"]:
            problems.append(f"{rel} 的 sha256 不對")
    for rel, target in (spec.get("links") or {}).items():
        path = stage / rel
        if not path.is_symlink() or os.readlink(path) != target or not path.exists():
            problems.append(f"連結 {rel} 不對")
    for rel, commit in (spec.get("clones") or {}).items():
        try:
            head = clone_head(stage / rel)
        except OSError:
            head = ""
        if head != commit:
            problems.append(f"{rel} 在 {head[:12] or '（沒有）'}，應該 {commit[:12]}")
        elif full:
            out = subprocess.run(["git", "-C", str(stage / rel), "status", "--porcelain"], capture_output=True,
                                 text=True, timeout=120, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})   # 不改 index
            if out.returncode != 0 or out.stdout.strip():
                problems.append(f"{rel} 的 git status 不乾淨")
    return problems


def stage_extras(stage: Path, pins: dict) -> list:
    """清單外多出來的檔（例如整份複製 ~/tsfm-bench/input 時多的 rp-43c、rp-43d，live 不讀）。只列出來，不算錯。"""
    spec = pins.get("stage") or {}
    now = stage_manifest(stage, with_sha=False)
    return sorted(set(now["files"]) - set(spec.get("files") or {})) + \
        sorted(set(now["links"]) - set(spec.get("links") or {}))


def stage_stamp(stage: Path, pins: dict) -> dict:
    """清單上每個檔現在的 [inode, mtime_ns, 大小]。硬連結的另一邊（~/tsfm-bench）在原地改寫時 inode 一樣、
    時間會變；整個換掉時 inode 會變。"""
    out = {}
    for rel in sorted((pins.get("stage") or {}).get("files") or {}):
        st = os.stat(stage / rel)
        out[rel] = [st.st_ino, st.st_mtime_ns, st.st_size]
    return out


def write_stamp(stage: Path, pins: dict) -> None:
    write_atomic(stage / STAMP_NAME, (json.dumps(stage_stamp(stage, pins), indent=0) + "\n").encode("utf-8"))


def check_stamp(stage: Path, pins: dict) -> list:
    """每次跑時看 stage 從上次 --verify-stage（逐檔重算 sha256）之後有沒有被改過。大小一樣的原地改寫，
    check_stage 只看大小看不出來，這裡看得出來。清單是空的（測試用的 pins）就不看。"""
    if not (pins.get("stage") or {}).get("files"):
        return []
    try:
        saved = json.loads((stage / STAMP_NAME).read_text(encoding="utf-8"))
        now = stage_stamp(stage, pins)
    except (OSError, ValueError):
        return [f"stage 沒有 {STAMP_NAME} 或讀不到：先跑 --verify-stage（deploy/tsfm_setup.md 第 3 步）"]
    changed = [rel for rel in now if saved.get(rel) != now[rel]]
    if not changed:
        return []
    return [f"{len(changed)} 個檔在上次 --verify-stage 之後改過（例如 {changed[0]}），重做第 2、3 步"]


def check_versions(pins: dict) -> list:
    """Python 的大小版本和每個套件的版本要等於 pins（importlib.metadata，不 import 套件）。"""
    import importlib.metadata as md

    problems = []
    py = f"{sys.version_info.major}.{sys.version_info.minor}"
    if py != pins.get("python"):
        problems.append(f"Python {py}，應該 {pins.get('python')}")
    for name, want in (pins.get("packages") or {}).items():
        try:
            have = md.version(name)
        except md.PackageNotFoundError:
            have = None
        if have != want:
            problems.append(f"{name} {have}，應該 {want}")
    return problems


# ================================================================ 網路


def norm_day(value) -> str:
    """回應裡的日期（20261202、2026/12/02、民國 115/12/02）→ YYYY-MM-DD；認不得回空字串。"""
    s = str(value or "").strip()
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s) or re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", s)
    if m:
        year = int(m[1])
    else:
        m = re.fullmatch(r"(\d{2,3})/(\d{1,2})/(\d{1,2})", s)
        if not m:
            return ""
        year = int(m[1]) + 1911
    try:
        return datetime(year, int(m[2]), int(m[3])).strftime("%Y-%m-%d")
    except ValueError:
        return ""


def url_day(url: str):
    """六個單日端點的網址 → (端點名, YYYY-MM-DD)；其他網址（區間、休市日程表）回 None。"""
    parts = urllib.parse.urlsplit(url)
    kind = DAY_ENDPOINTS.get((parts.hostname, parts.path))
    if not kind:
        return None
    query = urllib.parse.parse_qs(parts.query)
    if "startDate" in query or "endDate" in query or len(query.get("date", [])) != 1:
        return None
    day = norm_day(query["date"][0])
    return (kind, day) if day else None


def response_rows(kind: str, payload: dict) -> list:
    """cells 讀的那張表的資料列（fetch_px、fetch_chips 讀的位置）。"""
    tables = payload.get("tables") or []
    if kind == "twse_mi_index":
        hits = [t for t in tables if isinstance(t, dict) and any("最後揭示買價" in str(x) for x in (t.get("fields") or []))]
        return (hits[0].get("data") or []) if hits else []
    if kind == "twse_t86":
        return payload.get("data") or []
    if kind == "twse_mi_margn":
        return ((tables[1] if len(tables) > 1 and isinstance(tables[1], dict) else {}).get("data") or [])
    first = tables[0] if tables and isinstance(tables[0], dict) else {}
    return first.get("data") or []


def cacheable(kind: str, day: str, t: str, raw: bytes) -> bool:
    """能不能存進重播快取：日期早於 t、JSON、stat 是 ok、回應的 date 等於那天、cells 讀的表有資料。
    休市日（櫃買回 stat ok 但沒有資料）、還沒公布、錯誤訊息、別天的資料都不存。"""
    if not day or not day < t:
        return False
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return False
    if not isinstance(payload, dict) or str(payload.get("stat", "")).strip().lower() != "ok":
        return False
    if norm_day(payload.get("date")) != day:
        return False
    return bool(response_rows(kind, payload))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """證交所、櫃買的 3xx 不跟，變成 HTTPError（同 step1_crawler 的 max_redirects 0）。跟了的話，轉址那一次
    不經過 NetShim：不等間隔、不算次數，也可能連到別的主機。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def exchange_opener():
    """NetShim 真的連線用的 opener：和 urllib.request.urlopen 一樣的處理器，只有轉址不跟。"""
    return urllib.request.build_opener(NoRedirect).open


class Body(io.BytesIO):
    """給 cells 的回應：`with urlopen(...) as resp: resp.read()` 用得到的部分。"""


class NetShim:
    """換掉 urllib.request.urlopen。clock、sleep、opener 可以換（測試用假時鐘、假回應）。

    重播快取一筆兩個檔：<sha256(網址)>.bin 是回應的原始位元組，.json 記網址、端點、日期、sha256。
    這次新抓、能存的先放記憶體，檢查過輸出才由 promote 寫進快取。"""

    def __init__(self, t: str, cache_http: Path, min_interval: float, max_requests: int, shadow_url: str,
                 shadow_bytes: bytes, opener, clock=time.monotonic, sleep=time.sleep):
        self.t, self.cache = t, Path(cache_http)
        self.min_interval, self.max_requests = float(min_interval), int(max_requests)
        self.shadow_url, self.shadow_bytes = shadow_url, shadow_bytes
        self.opener, self.clock, self.sleep = opener, clock, sleep
        self.pending = {}   # 網址 → ((端點, 日期), 原始位元組)
        self.last_end = {}
        self.stats = {h: {"live": 0, "replay": 0, "min_gap_s": None, "slept_s": 0.0} for h in EXCHANGE_HOSTS}
        self.shadow_served = 0

    def urlopen(self, req, *args, **kwargs):
        url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
        host = urllib.parse.urlsplit(url).hostname
        if host == "raw.githubusercontent.com":
            if url != self.shadow_url:
                raise ShimRefused(f"不是這次的 shadow csv 網址：{url}")
            self.shadow_served += 1
            return Body(self.shadow_bytes)
        if host in EXCHANGE_HOSTS:
            return self._exchange(url, host, req, args, kwargs)
        raise ShimRefused(f"cells 不該用 urllib 連 {host}")

    def _paths(self, url: str):
        key = sha256_bytes(url.encode("utf-8"))
        return self.cache / f"{key}.bin", self.cache / f"{key}.json"

    def replay(self, url: str):
        """快取裡這個網址的回應（只給 t 之前的單日端點；內容的 sha256 對不上當作沒有）。"""
        info = url_day(url)
        if not info or not info[1] < self.t:
            return None
        body, meta = self._paths(url)
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
            raw = body.read_bytes()
        except (OSError, ValueError):
            return None
        if m.get("url") != url or m.get("sha256") != sha256_bytes(raw) or not cacheable(info[0], info[1], self.t, raw):
            return None
        return raw

    def _exchange(self, url, host, req, args, kwargs):
        st = self.stats[host]
        raw = self.replay(url)
        if raw is not None:
            st["replay"] += 1
            return Body(raw)
        if st["live"] >= self.max_requests:
            raise InputsNotReady(f"{host} 這次已經連線 {st['live']} 次，到上限 {self.max_requests}")
        last = self.last_end.get(host)
        wait = self.min_interval if last is None else last + self.min_interval - self.clock()
        if wait > 0:
            self.sleep(wait)
            st["slept_s"] = round(st["slept_s"] + wait, 3)
        start = self.clock()
        if last is not None:
            gap = start - last
            st["min_gap_s"] = gap if st["min_gap_s"] is None else min(st["min_gap_s"], gap)
        st["live"] += 1
        try:
            with self.opener(req, *args, **kwargs) as resp:
                raw = resp.read()
        finally:
            self.last_end[host] = self.clock()
        info = url_day(url)
        if info and cacheable(info[0], info[1], self.t, raw):
            self.pending[url] = (info, raw)
        return Body(raw)

    def promote(self, skip_days=()) -> int:
        """把這次新抓、能存的回應寫進快取（先寫內容再寫說明，replay 要兩個都在、sha256 對得上才用）。"""
        n = 0
        for url, ((kind, day), raw) in sorted(self.pending.items()):
            if day in skip_days:
                continue
            body, meta = self._paths(url)
            write_atomic(body, raw)
            write_atomic(meta, (json.dumps({"url": url, "kind": kind, "day": day, "bytes": len(raw),
                                            "sha256": sha256_bytes(raw),
                                            "stored_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
                                           ensure_ascii=False) + "\n").encode("utf-8"))
            n += 1
        return n

    def summary(self) -> dict:
        out = {h: dict(v) for h, v in self.stats.items()}
        for v in out.values():
            if v["min_gap_s"] is not None:
                v["min_gap_s"] = round(v["min_gap_s"], 3)
        return {"exchange": out, "pending": len(self.pending), "shadow_served": self.shadow_served}


def skip_days_from_flags(flags) -> set:
    """chips_incomplete_<日期> 的那幾天整天不存。"""
    return {m[1] for f in flags or [] for m in [re.match(r"chips_incomplete_(\d{4}-\d{2}-\d{2})", str(f))] if m}


def make_run_shim(real_run, skipped: list):
    """cells 的 subprocess.run：`python -m pip ...` 跳過（套件已裝好），git clone、checkout 擋下（stage 不完整）。"""
    def run_shim(args, *a, **kw):
        argv = [str(x) for x in args] if isinstance(args, (list, tuple)) else str(args).split()
        if len(argv) >= 3 and argv[1:3] == ["-m", "pip"]:
            skipped.append(" ".join(argv[1:]))
            return subprocess.CompletedProcess(args, 0, "", "")
        if argv and Path(argv[0]).name == "git" and ("clone" in argv or "checkout" in argv):
            raise ShimRefused("cells 要 git clone：stage 裡的程式 clone 不完整")
        return real_run(args, *a, **kw)
    return run_shim


# ================================================================ 檢查輸出、寫檔


def validate_outputs(out_dir: Path, t: str, repo_sha: str, shadow_url: str):
    """同 check_rp43f_output.py，再加 shadow csv 要讀到。回傳 (tsfm csv 的位元組, 各列, inputs)。"""
    pc, pj = out_dir / f"tsfm_{t}.csv", out_dir / f"inputs_{t}.json"

    def bad(msg):
        raise TsfmStop(f"輸出不對：{msg}", CODE_INVALID)

    if not (pc.is_file() and pj.is_file()):
        bad(f"沒有 tsfm_{t}.csv 或 inputs_{t}.json")
    inputs = json.loads(pj.read_text(encoding="utf-8"))
    if str(inputs.get("t")) != t:
        bad(f"inputs 的 t 是 {inputs.get('t')}")
    if inputs.get("mode") != "live":
        bad(f"mode 是 {inputs.get('mode')}")
    if inputs.get("repo_sha") != repo_sha:
        bad("repo_sha 不同")
    if not inputs.get("no_label_read"):
        bad("沒有 no_label_read")
    c2 = inputs.get("c2_inputs") or {}
    if c2.get("error") is not None or c2.get("source") != shadow_url or \
            any(str(f).startswith("shadow_csv_unavailable") for f in inputs.get("flags") or []):
        bad("shadow csv 沒讀到")
    data = pc.read_bytes()
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
    if len(rows) != 50 or len({r["stock_id"] for r in rows}) != 50:
        bad(f"{len(rows)} 列")
    if {r["date"] for r in rows} != {t}:
        bad("date 欄不是 t")
    for c in COLS3:
        vals = {r.get(c) for r in rows}
        if not vals <= {"0", "1"}:
            bad(f"{c} 有 {sorted(map(str, vals))[:4]}")
    if sum(int(r[COLS3[0]]) for r in rows) != 25:
        bad(f"{COLS3[0]} 有 {sum(int(r[COLS3[0]]) for r in rows)} 檔猜漲")
    return data, rows, inputs


def runs_row(t: str, rows: list, inputs: dict, runner: str, wall_s: float) -> dict:
    start = datetime.fromisoformat(str(inputs["run_start_utc"]))
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    local = start.astimezone(TAIPEI)
    made = local.date().isoformat() == t and local.hour < 9   # t 當天台北 09:00 前開始
    k = {c: sum(int(r[c]) for r in rows) for c in COLS3}
    row = {"t": t, "i": inputs.get("i"), "run_start_utc": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "made_before_open": made, "kernel_version": "", "mode": inputs.get("mode"),
           "path": "|".join(sorted({r["path"] for r in rows})), "repo_sha": inputs.get("repo_sha"),
           "k_fixed25": k[COLS3[0]], "k_posterior": k[COLS3[1]], "k_h3": k[COLS3[2]],
           "flags": "|".join(map(str, inputs.get("flags") or [])), "runner": runner, "wall_s": f"{wall_s:.1f}"}
    return {f: "" if row[f] is None else str(row[f]) for f in RUN_FIELDS}


def read_runs(path: Path) -> list:
    """runs.csv 的各列，都補成 14 欄（舊的 12 欄檔，runner、wall_s 留空）。表頭不是這兩種就停。"""
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        if header not in (RUN_FIELDS_OLD, RUN_FIELDS):
            raise TsfmStop(f"runs.csv 的表頭認不得：{header}", CODE_INVALID)
        return [{f: r.get(f) or "" for f in RUN_FIELDS} for r in reader]


def runs_bytes(old: list, row: dict) -> bytes:
    """換掉 t 那列（沒有就加），照 t 排，寫 14 欄的表頭（csv 預設的 \\r\\n 換行，和 Kaggle 那幾列一樣）。"""
    rows = [r for r in old if r["t"] != row["t"]] + [row]
    rows.sort(key=lambda r: r["t"])
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=RUN_FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def publish(submission_dir: Path, t: str, csv_data: bytes, inputs_data: bytes, runs_data: bytes) -> list:
    """三個檔都先寫成暫存檔，再依序改名：inputs、runs.csv，最後 tsfm_<t>.csv（它在就代表今天做完）。"""
    out = submission_dir / "tsfm"
    targets = [(out / f"inputs_{t}.json", inputs_data), (out / "runs.csv", runs_data), (out / f"tsfm_{t}.csv", csv_data)]
    tmps = []
    try:
        for path, data in targets:
            tmps.append((write_tmp(path, data), path))
        for tmp, path in tmps:
            os.replace(tmp, path)
    finally:
        for tmp, _ in tmps:
            Path(tmp).unlink(missing_ok=True)
    return [p.name for p, _ in targets]


# ================================================================ 執行 cells


def run_cells(cells: list, runner: dict, log_handle) -> dict:
    """在同一個 globals 依序執行。抓資料那幾個 cell 出錯算資料還沒好（回傳 2），其他 cell 出錯是程式錯（1）。"""
    gj, first, last = find_cell(cells, GET_JSON_MARK), find_cell(cells, INPUT_FIRST_MARK), find_cell(cells, INPUT_LAST_MARK)
    g = {"__name__": "__main__", "__builtins__": builtins}
    for i, src in enumerate(cells):
        head = next((ln for ln in src.splitlines() if ln.strip()), "")[:80]
        t0 = time.time()
        try:
            with contextlib.redirect_stdout(log_handle), contextlib.redirect_stderr(log_handle):
                print(f"\n[m8] ===== code cell {i}: {head}", flush=True)
                exec(compile(src, f"<rp43f cell {i}>", "exec"), g)
        except InputsNotReady as e:
            raise TsfmStop(f"cell {i}：{e}", CODE_INPUTS)
        except ShimRefused as e:
            raise TsfmStop(f"cell {i}：{e}", CODE_PINS)
        except BaseException as e:
            runner["cells"].append({"i": i, "s": round(time.time() - t0, 2), "error": repr(e)[:300]})
            if first <= i <= last:
                raise TsfmStop(f"cell {i}（抓資料）：{type(e).__name__}: {str(e)[:200]}", CODE_INPUTS) from e
            raise
        finally:
            log_handle.flush()
        runner["cells"].append({"i": i, "s": round(time.time() - t0, 2)})
        if i == gj:
            patch_get_json(g)
    return g


def patch_get_json(g: dict) -> None:
    """get_json(url, gap=1.5) 每次連線前先等 gap 秒，重播也等。cell 的文字不改，只把預設值改成 0：
    等待交給 NetShim（重播不等，真的連線每個主機等 --exchange-min-interval）。"""
    fn = g["get_json"]
    if fn.__defaults__ != (1.5,):
        raise TsfmStop(f"get_json 的預設等待是 {fn.__defaults__}，不是 (1.5,)", CODE_PINS)
    fn.__defaults__ = (0.0,)


def check_shadow_csv(path: Path, t: str) -> bytes:
    """父程序給的 shadow_<t>.csv：要有 date 欄、每列都是 t。"""
    try:
        data = path.read_bytes()
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise TsfmStop(f"讀不到 shadow csv：{e}", CODE_INPUTS)
    if not rows or {r.get("date") for r in rows} != {t}:
        raise TsfmStop(f"shadow csv 不是 {t} 的", CODE_INPUTS)
    return data


def prepare_env(stage: Path, work: Path, pins: dict) -> None:
    """cells 讀的環境變數。執行緒數沒設就用 pins 的（2 個才和 Kaggle 逐位元一樣），設了別的就停。"""
    threads = str(pins.get("threads", 2))
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        have = os.environ.setdefault(name, threads)
        if have != threads:
            raise TsfmStop(f"{name}={have}，pins 驗證的是 {threads}", CODE_PINS)
    for name in [k for k in os.environ if k.startswith("COURSE_")]:
        del os.environ[name]   # 子程序用不到帳密
    os.environ.update({"TW_WORK": str(work / "working"), "TW_INPUT": str(stage / "input"),
                       "HF_HOME": str(stage / "hf_home"), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                       "XDG_CACHE_HOME": str(work / "xdg_cache"),   # yfinance 的 cookie、時區快取每次重來（同 Kaggle）
                       "TMPDIR": str(work / "tmpdir")})   # 套件的暫存檔也放在這次的 work，父程序跑完一起刪
    (work / "tmpdir").mkdir(exist_ok=True)
    tempfile.tempdir = None   # 讓 tempfile 重讀 TMPDIR
    sys.dont_write_bytecode = True   # import stage 裡的 Kronos、TimesFM 時不寫 .pyc
    with contextlib.suppress(OSError):
        Path("/proc/self/oom_score_adj").write_text("1000")   # 記憶體不夠時先砍這個，不砍正在 push 的父程序


def taipei_now() -> datetime:
    return datetime.now(TAIPEI)


def start_watchdog(env=None, interval: float = 1.0):
    """父程序給了 TSFM_DEADLINE 時開一個 daemon thread：過了截止時間，或父程序不在了（getppid 變了，例如
    run_daily 被 SIGKILL），就砍掉自己。父程序用 start_new_session 開子程序，子程序是自己這組的組長，
    所以整組砍（cells 開的孫程序也一起）；不是組長時（例如手動在 shell 跑）只結束自己，不砍到 shell 的那組。
    沒給或格式不對就不開（手動跑、測試）。回傳 thread 或 None。"""
    raw = (os.environ if env is None else env).get(DEADLINE_ENV)
    try:
        deadline = float(raw)
    except (TypeError, ValueError):
        return None
    parent = os.getppid()

    def watch():
        while time.time() < deadline and os.getppid() == parent:
            time.sleep(interval)
        with contextlib.suppress(Exception):
            os.write(2, "tsfm 停下：過了父程序給的截止時間或父程序不在了，自己結束\n".encode("utf-8"))
        if os.getpgrp() == os.getpid():
            with contextlib.suppress(OSError):
                os.killpg(os.getpid(), signal.SIGKILL)
        os._exit(CODE_CRASH)

    thread = threading.Thread(target=watch, name="tsfm-watchdog", daemon=True)
    thread.start()
    return thread


def run(args) -> int:
    started = time.time()
    start_watchdog()
    stage, work, cache = repo_path(args.stage_dir), repo_path(args.work_dir), repo_path(args.cache_dir)
    submission = repo_path(args.submission_dir)
    red = default_redactor(work, stage, cache)
    if not stage.is_dir():
        print(f"tsfm 停下（{CODE_MEANING[CODE_PINS]}）：沒有 stage 資料夾 {red.text(str(stage))}", file=sys.stderr)
        return CODE_PINS
    cache.mkdir(parents=True, exist_ok=True)
    with open(stage / LOCK_NAME, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("另一個 TSFM 子程序拿著 stage 的鎖，這次不跑", file=sys.stderr)
            return CODE_BUSY
        log_path = work / "cells.log"
        try:
            pins = load_pins(repo_path(args.pins))
            template = load_template(repo_path(args.template), pins)
            v = pins.get("validated") or {}
            if rendered_sha256(render(template, pins, v.get("t", ""), v.get("repo_sha", ""))) != v.get("rendered_code_sha256"):
                raise TsfmStop("驗證過那組 (t, commit) 渲染出來的雜湊不是 pins 記的", CODE_PINS)
            cells = render(template, pins, args.date, args.repo_sha)
            rendered = rendered_sha256(cells)
            problems = check_stage(stage, pins) + check_versions(pins)
            problems = problems or check_stamp(stage, pins)
            if problems:
                raise TsfmStop("；".join(problems[:5]), CODE_PINS)
            now = taipei_now()
            t_day = taipei_day(args.date)
            if now.date() < t_day or now < datetime.combine(t_day, datetime.min.time(), TAIPEI) + timedelta(hours=6):
                raise TsfmStop(f"台北還沒到 {args.date} 06:00（cells 的 live 規則）", CODE_INPUTS)
            shadow = check_shadow_csv(repo_path(args.shadow_csv), args.date)
            if (work / "working").exists() or (work / "tmp").exists():
                raise TsfmStop("工作資料夾裡已經有上一次的 working/ 或 tmp/（父程序每次要給新的）")
            work.mkdir(parents=True, exist_ok=True)
            prepare_env(stage, work, pins)
            cells = remap(cells, stage, work)
            shadow_url = f"{REPO_RAW}/{args.repo_sha}/data/submission/shadow_{args.date}.csv"
            shim = NetShim(args.date, cache / "http", args.exchange_min_interval, args.exchange_max_requests,
                           shadow_url, shadow, exchange_opener())
            skipped = []
            real_urlopen, real_run = urllib.request.urlopen, subprocess.run
            urllib.request.urlopen = shim.urlopen
            subprocess.run = make_run_shim(real_run, skipped)
            runner = {"t": args.date, "repo_sha": args.repo_sha, "rendered_code_sha256": rendered, "cells": [],
                      "skipped_commands": skipped}
            try:
                with open(log_path, "w", encoding="utf-8", errors="replace") as log_handle:
                    run_cells(cells, runner, log_handle)
            finally:
                urllib.request.urlopen, subprocess.run = real_urlopen, real_run
                runner.update(shim.summary())
                runner["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
                runner["wall_s"] = round(time.time() - started, 1)
                write_atomic(work / "runner.json", json.dumps(red.obj(runner), ensure_ascii=False, indent=1).encode())
            out_dir = work / "working" / OUTDIR
            csv_data, rows, inputs = validate_outputs(out_dir, args.date, args.repo_sha, shadow_url)
            if shim.shadow_served != 1:
                raise TsfmStop(f"shadow csv 給了 {shim.shadow_served} 次，應該 1 次", CODE_INVALID)
            inputs_text = json.dumps(red.obj(inputs), indent=1, ensure_ascii=False, default=str)
            if str(Path.home()) in inputs_text or os.path.realpath(str(Path.home())) in inputs_text:
                raise TsfmStop("inputs 裡還有家目錄", CODE_INVALID)
            wall = time.time() - started
            row = runs_row(args.date, rows, red.obj(inputs), args.runner, wall)   # flags 可能帶例外訊息裡的路徑
            runs_data = runs_bytes(read_runs(submission / "tsfm" / "runs.csv"), row)
            names = publish(submission, args.date, csv_data, inputs_text.encode("utf-8"), runs_data)
            try:
                stored = shim.promote(skip_days_from_flags(inputs.get("flags")))
            except OSError as e:
                stored = f"沒存進快取：{e}"
            summary = {"t": args.date, "wall_s": round(wall, 1), "published": names, "stored": stored,
                       "k": {c: row[k] for c, k in zip(COLS3, ("k_fixed25", "k_posterior", "k_h3"))},
                       "rendered_code_sha256": rendered, "flags": inputs.get("flags"),
                       "torch_threads": (inputs.get("devices") or {}).get("torch_threads"), **shim.summary()}
            print("tsfm 完成：" + red.text(json.dumps(summary, ensure_ascii=False)), flush=True)
            sys.stderr.flush()
            if args.no_exit:
                return CODE_OK
            os._exit(CODE_OK)   # 不等直譯器收尾（釋放幾 GB 記憶體可能超過父程序的逾時）
        except TsfmStop as e:
            write_last_error(cache, red, f"{CODE_MEANING.get(e.code, '出錯')}：{e}\n{traceback.format_exc()[-6000:]}",
                             log_path)
            print(f"tsfm 停下（{CODE_MEANING.get(e.code, '出錯')}）：{red.text(str(e))[:400]}", file=sys.stderr)
            return e.code
        except Exception as e:
            write_last_error(cache, red, traceback.format_exc(), log_path)
            print(f"tsfm 出錯：{type(e).__name__}: {red.text(str(e))[:300]}（細節在 last_error.txt）", file=sys.stderr)
            return CODE_CRASH


def write_last_error(cache: Path, red: Redactor, text: str, log_path: Path) -> None:
    """短的錯誤紀錄：原因加 cells 輸出的最後 40 行，路徑都換掉。"""
    tail = ""
    with contextlib.suppress(OSError):
        tail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-40:])
    stamp = datetime.now(TAIPEI).strftime("%Y-%m-%d %H:%M:%S")
    with contextlib.suppress(OSError):
        write_atomic(cache / "last_error.txt",
                     red.text(f"{stamp}\n{text}\n--- cells 輸出的最後 40 行 ---\n{tail}\n")[-20000:].encode("utf-8"))


def verify_stage(args) -> int:
    """--verify-stage：stage 全部重算 sha256、clone 的 git status、套件版本、模板、驗證過那組的渲染雜湊。"""
    stage = repo_path(args.stage_dir)
    report = {"problems": []}
    try:
        pins = load_pins(repo_path(args.pins))
        tpl = load_template(repo_path(args.template), pins)
        v = pins.get("validated") or {}
        got = rendered_sha256(render(tpl, pins, v.get("t", ""), v.get("repo_sha", "")))
        report["rendered_code_sha256"] = got
        if got != v.get("rendered_code_sha256"):
            report["problems"].append("驗證過那組的渲染雜湊不對")
        remap(tpl, stage, stage / "work-check")
        report["problems"] += check_stage(stage, pins, full=True) + check_versions(pins)
        extra = stage_extras(stage, pins)
        report["extra_files"] = {"count": len(extra), "first": extra[:20]}   # 不影響結果
    except TsfmStop as e:
        report["problems"].append(str(e))
    report["ok"] = not report["problems"]
    if report["ok"]:   # 每次跑時拿這份比，看 stage 之後有沒有被改過（check_stamp）
        try:
            write_stamp(stage, pins)
            report["stamp"] = STAMP_NAME
        except OSError as e:
            report["ok"], report["problems"] = False, [f"寫不了 {STAMP_NAME}：{e}"]
    print(json.dumps(default_redactor(None, stage, None).obj(report), ensure_ascii=False, indent=1))
    return CODE_OK if report["ok"] else CODE_PINS


def print_manifest(args) -> int:
    stage = repo_path(args.stage_dir)
    man = stage_manifest(stage)
    man["clones"] = {rel: clone_head(stage / rel) for rel in ("tmp/Kronos", "tmp/timesfm") if (stage / rel / ".git").exists()}
    print(json.dumps(man, ensure_ascii=False, indent=1))
    return CODE_OK


# ================================================================ 命令列


class Parser(argparse.ArgumentParser):
    def error(self, message):   # argparse 預設回傳 2，會和「資料還沒好」混在一起
        self.print_usage(sys.stderr)
        print(f"參數不對：{message}", file=sys.stderr)
        sys.exit(CODE_CRASH)


def parse_args(argv=None) -> argparse.Namespace:
    p = Parser(description="TSFM 影子跑：凍結的 rp-43f live CPU cells 算三個大模型欄（只記不交）")
    p.add_argument("--date", help="預測日 t（YYYY-MM-DD）")
    p.add_argument("--repo-sha", help="最後改到 shadow_<t>.csv、而且已經在 origin 上的 commit（40 字）")
    p.add_argument("--shadow-csv", help="那個 commit 的 shadow_<t>.csv（父程序從 git 物件寫出）")
    p.add_argument("--submission-dir", help="tsfm/ 所在的資料夾（正式是 data/submission）")
    p.add_argument("--stage-dir", help="權重、程式 clone、Kaggle 輸入（跑的時候只讀）")
    p.add_argument("--work-dir", help="這次專用的空資料夾（父程序跑完刪掉）")
    p.add_argument("--cache-dir", help="http/ 重播快取、last_error.txt")
    p.add_argument("--template", default=DEFAULT_TEMPLATE)
    p.add_argument("--pins", default=DEFAULT_PINS)
    p.add_argument("--exchange-min-interval", type=float, default=6.5, help="證交所、櫃買每個主機兩次連線至少隔幾秒")
    p.add_argument("--exchange-max-requests", type=int, default=40, help="證交所、櫃買每個主機這次最多連線幾次")
    p.add_argument("--runner", default="oop", help="runs.csv 的 runner 欄")
    p.add_argument("--verify-stage", action="store_true", help="只檢查 stage、版本、模板，不跑")
    p.add_argument("--print-manifest", action="store_true", help="只印 stage 的清單")
    p.add_argument("--no-exit", action="store_true", help=argparse.SUPPRESS)   # 測試用：寫完不 os._exit
    args = p.parse_args(argv)
    if args.verify_stage or args.print_manifest:
        if not args.stage_dir:
            p.error("要給 --stage-dir")
        return args
    for name in ("date", "repo_sha", "shadow_csv", "submission_dir", "stage_dir", "work_dir", "cache_dir"):
        if not getattr(args, name):
            p.error(f"要給 --{name.replace('_', '-')}")
    if args.exchange_min_interval <= 0 or args.exchange_max_requests < 1:
        p.error("--exchange-min-interval 要大於 0，--exchange-max-requests 至少 1")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.print_manifest:
        return print_manifest(args)
    if args.verify_stage:
        return verify_stage(args)
    return run(args)


if __name__ == "__main__":
    code = main()
    if "torch" in sys.modules:   # cells 載入 torch 之後，直譯器收尾可能很久，父程序的逾時會把回傳碼蓋成「逾時」
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.exit(code)
