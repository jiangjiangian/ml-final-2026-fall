"""src/models/m8_tsfm_rp43.py（TSFM 影子跑的子程序，使用者 2026-12-04）不用 torch 的部分。在正式的 .venv 跑：

    .venv/bin/python -m pytest -q tests/test_tsfm_child.py

不連網、不跑模型，只測 m8 的小函式：模板和哨兵、路徑換法、輸出檢查、runs.csv 新舊表頭、寫檔的順序、
重播快取的規則、連線間隔和上限（假時鐘）、shadow csv 的網址、get_json 的等待改成 0（執行模板裡真正的那個 cell）、
回傳碼 2、3、4、stage 清單、requirements-tsfm.txt。真的跑一天的測試在 tests/test_tsfm_model.py（.venv-tsfm）。
"""

import ast
import contextlib
import csv
import fcntl
import hashlib
import http.server
import io
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest

from src.models import m8_tsfm_rp43 as m8

ROOT = Path(m8.__file__).resolve().parents[2]
TEMPLATE = ROOT / m8.DEFAULT_TEMPLATE
PINS_PATH = ROOT / m8.DEFAULT_PINS
PINS = json.loads(PINS_PATH.read_text(encoding="utf-8"))
TSFM = ROOT / "data" / "submission" / "tsfm"
EXCHANGE_FIXTURES = ROOT / "tests" / "data_exchange"
T, SHA = "2026-12-03", "160b91bb1683497f6092e78f41e01e125a7bb6f8"   # Kaggle 第 6 版跑的那組（runs.csv）
SHADOW_URL = f"{m8.REPO_RAW}/{SHA}/data/submission/shadow_{T}.csv"
KAGGLE_INPUTS = json.loads((TSFM / f"inputs_{T}.json").read_text(encoding="utf-8"))


def cells_rendered(t=T, sha=SHA):
    return m8.render(m8.load_template(TEMPLATE, PINS), PINS, t, sha)


def code_of(exc_info):
    return exc_info.value.code


# ---------------------------------------------------------------- 模板、哨兵、路徑


def test_template_matches_pins_and_the_validated_pair_renders_to_the_pinned_hash():
    raw = m8.load_template(TEMPLATE, PINS)
    v = PINS["validated"]
    out = m8.render(raw, PINS, v["t"], v["repo_sha"])
    assert m8.rendered_sha256(out) == v["rendered_code_sha256"]
    changed = [i for i, (a, b) in enumerate(zip(raw, out)) if a != b]
    assert len(changed) == 1 and f'D("{v["t"]}")' in out[changed[0]] and f'"{v["repo_sha"]}"' in out[changed[0]]
    joined = "\n".join(out)
    assert PINS["sentinels"]["t"]["literal"] not in joined and PINS["sentinels"]["repo_sha"]["literal"] not in joined


@pytest.mark.parametrize("t, sha", [("2026-12-05", SHA), ("2026-11-30", SHA), ("2026-12-32", SHA), ("", SHA),
                                    (T, SHA.upper()), (T, SHA[:39]), (T, "")])
def test_render_refuses_a_bad_day_or_commit(t, sha):
    with pytest.raises(m8.TsfmStop) as e:
        m8.render(m8.load_template(TEMPLATE, PINS), PINS, t, sha)
    assert code_of(e) == m8.CODE_PINS


def test_template_or_sentinel_count_that_differs_from_pins_is_code_3(tmp_path):
    bad = tmp_path / "t.ipynb"
    bad.write_bytes(TEMPLATE.read_bytes().replace(b"deadbeef", b"deadbeee", 1))
    with pytest.raises(m8.TsfmStop) as e:
        m8.load_template(bad, PINS)
    assert code_of(e) == m8.CODE_PINS
    pins = json.loads(json.dumps(PINS))
    pins["sentinels"]["t"]["count"] = 2
    with pytest.raises(m8.TsfmStop) as e:
        m8.render(m8.load_template(TEMPLATE, PINS), pins, T, SHA)
    assert code_of(e) == m8.CODE_PINS


def test_remap_sends_code_and_weights_to_the_stage_and_the_embedding_cache_to_the_work_dir(tmp_path):
    stage, work = tmp_path / "stage", tmp_path / "work"
    joined = "\n".join(m8.remap(cells_rendered(), stage, work))
    for needle in (f'"{stage}/tmp/Kronos"', f'"{stage}/tmp/timesfm"', f'f"{stage}/tmp/hf/', f'f"{work}/tmp/rp43f_cache/'):
        assert joined.count(needle) == 1, needle
    assert not any(old in joined for old in m8.REMAPS)   # tmp_path 本身可能在 /tmp 底下，只看原來的字串還在不在
    assert PINS["remaps"] == {k: {"to": v[0], "count": v[1]} for k, v in m8.REMAPS.items()}


def test_remap_refuses_an_extra_tmp_path_or_a_path_that_breaks_the_f_string(tmp_path):
    cells = cells_rendered()
    with pytest.raises(m8.TsfmStop):
        m8.remap(cells + ['open("/tmp/other")'], tmp_path, tmp_path)
    with pytest.raises(m8.TsfmStop):
        m8.remap(cells + ['p = "/kaggle/temp"'], tmp_path, tmp_path)
    with pytest.raises(m8.TsfmStop):
        m8.remap(cells, tmp_path / "a{b}", tmp_path)


def test_each_cell_mark_is_in_exactly_one_cell_in_the_right_order():
    cells = cells_rendered()
    gj, first, last = (m8.find_cell(cells, m) for m in (m8.GET_JSON_MARK, m8.INPUT_FIRST_MARK, m8.INPUT_LAST_MARK))
    assert gj < first < last
    assert "get_json(" in "".join(cells[first:last + 1]) and "yf_daily_close(" in cells[last]


def test_m8_imports_only_the_standard_library_at_the_top():
    tree = ast.parse((ROOT / "src" / "models" / "m8_tsfm_rp43.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert names <= set(sys.stdlib_module_names), names - set(sys.stdlib_module_names)


# ---------------------------------------------------------------- 輸出檢查


def kaggle_out(tmp_path, csv_edit=None, inputs_edit=None):
    out = tmp_path / "out"
    out.mkdir()
    rows = list(csv.DictReader(open(TSFM / f"tsfm_{T}.csv", encoding="utf-8")))
    fields = list(rows[0])
    if csv_edit:
        rows = csv_edit(rows)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
    (out / f"tsfm_{T}.csv").write_text(buf.getvalue(), encoding="utf-8")
    inputs = json.loads(json.dumps(KAGGLE_INPUTS))
    if inputs_edit:
        inputs_edit(inputs)
    (out / f"inputs_{T}.json").write_text(json.dumps(inputs, ensure_ascii=False), encoding="utf-8")
    return out


def test_the_committed_kaggle_output_passes():
    data, rows, inputs = m8.validate_outputs(TSFM, T, SHA, SHADOW_URL)
    assert len(rows) == 50 and inputs["t"] == T and data == (TSFM / f"tsfm_{T}.csv").read_bytes()


def flip_first(col):
    def edit(rows):
        rows[0][col] = "0" if rows[0][col] == "1" else "1"
        return rows
    return edit


@pytest.mark.parametrize("csv_edit, inputs_edit", [
    (lambda rows: rows[:49], None),
    (lambda rows: [dict(r, H3_CONVICTION_K_NOM_WF="2") if i == 0 else r for i, r in enumerate(rows)], None),
    (flip_first("TSFM_ONLY_NOM_WF_25"), None),
    (lambda rows: [dict(r, date="2026-12-02") for r in rows], None),
    (lambda rows: rows[:49] + [rows[0]], None),
    (None, lambda d: d.update(t="2026-12-02")),
    (None, lambda d: d.update(repo_sha="0" * 40)),
    (None, lambda d: d.update(mode="asof")),
    (None, lambda d: d.pop("no_label_read")),
    (None, lambda d: d["flags"].append("shadow_csv_unavailable: HTTPError 404")),
    (None, lambda d: d["c2_inputs"].update(error="HTTPError 404")),
    (None, lambda d: d["c2_inputs"].update(source="https://example.org/x.csv")),
])
def test_outputs_that_break_a_rule_are_code_5(tmp_path, csv_edit, inputs_edit):
    out = kaggle_out(tmp_path, csv_edit, inputs_edit)
    with pytest.raises(m8.TsfmStop) as e:
        m8.validate_outputs(out, T, SHA, SHADOW_URL)
    assert code_of(e) == m8.CODE_INVALID


def test_posterior_and_h3_counts_are_free(tmp_path):
    m8.validate_outputs(kaggle_out(tmp_path, flip_first("TSFM_ONLY_POSTERIOR_NOM_WF")), T, SHA, SHADOW_URL)


# ---------------------------------------------------------------- runs.csv、寫檔、路徑


def committed_row(wall=123.4, start=None):
    data, rows, inputs = m8.validate_outputs(TSFM, T, SHA, SHADOW_URL)
    if start:
        inputs = dict(inputs, run_start_utc=start)
    return m8.runs_row(T, rows, inputs, "oop", wall)


# Kaggle 時期 12 欄的 runs.csv（2026-12-04 repo 裡那份）。凍結在這裡：oop 第一次寫好之後 repo 裡的會變成 14 欄
OLD_RUNS_CSV = (",".join(m8.RUN_FIELDS_OLD) + "\r\n"
                "2026-12-02,2026-12-01,2026-12-03T17:33:52Z,False,7,live,cpu_fp32_fallback,"
                "b5f0aa64d559c17a7bd6c551c263e69a60bbbc1e,25,6,22,\r\n"
                "2026-12-03,2026-12-02,2026-12-03T15:48:34Z,False,6,live,cpu_fp32_fallback,"
                "160b91bb1683497f6092e78f41e01e125a7bb6f8,25,28,25,\r\n"
                "2026-12-04,2026-12-03,2026-12-04T01:59:08Z,False,10,live,cpu_fp32_fallback,"
                "df007b76fa168e4eba546af4d8530378ced238ac,25,19,23,\r\n")


def test_runs_csv_old_header_gains_runner_and_wall_s_and_other_rows_stay(tmp_path):
    path = tmp_path / "runs.csv"
    path.write_bytes(OLD_RUNS_CSV.encode("utf-8"))
    old = list(csv.DictReader(open(path, encoding="utf-8")))
    assert list(old[0]) == m8.RUN_FIELDS_OLD
    new_bytes = m8.runs_bytes(m8.read_runs(path), committed_row())
    path.write_bytes(new_bytes)
    assert b"\r\n" in new_bytes
    new = list(csv.DictReader(open(path, encoding="utf-8")))
    assert list(new[0]) == m8.RUN_FIELDS and [r["t"] for r in new] == [r["t"] for r in old]
    for o, n in zip(old, new):
        if o["t"] != T:
            assert {k: n[k] for k in m8.RUN_FIELDS_OLD} == o and n["runner"] == n["wall_s"] == ""
    mine = next(r for r in new if r["t"] == T)
    assert (mine["runner"], mine["wall_s"], mine["kernel_version"], mine["repo_sha"]) == ("oop", "123.4", "", SHA)
    assert (mine["k_fixed25"], mine["k_posterior"], mine["k_h3"], mine["i"]) == ("25", "28", "25", "2026-12-02")
    assert mine["run_start_utc"] == "2026-12-03T15:48:34Z" and mine["made_before_open"] == "False"
    assert str(Path.home()) not in new_bytes.decode("utf-8")
    assert m8.read_runs(path) == new   # 14 欄的檔讀回來一樣


@pytest.mark.parametrize("start, made", [("2026-12-02 23:30:00+00:00", "True"),    # 台北 12-03 07:30
                                         ("2026-12-03 01:30:00+00:00", "False"),   # 台北 12-03 09:30
                                         ("2026-12-01 23:30:00+00:00", "False")])  # 台北 12-02
def test_made_before_open_means_started_before_0900_taipei_on_t(start, made):
    assert committed_row(start=start)["made_before_open"] == made


def test_runs_csv_with_an_unknown_header_is_refused(tmp_path):
    path = tmp_path / "runs.csv"
    path.write_text("t,x\n2026-12-02,1\n")
    with pytest.raises(m8.TsfmStop) as e:
        m8.read_runs(path)
    assert code_of(e) == m8.CODE_INVALID


def test_publish_renames_tsfm_csv_last_and_leaves_no_temp_file(tmp_path, monkeypatch):
    order, real = [], m8.os.replace
    monkeypatch.setattr(m8.os, "replace", lambda a, b: (order.append(Path(b).name), real(a, b)))
    names = m8.publish(tmp_path, T, b"csv", b"{}", b"runs")
    assert order == names == [f"inputs_{T}.json", "runs.csv", f"tsfm_{T}.csv"]
    assert sorted(p.name for p in (tmp_path / "tsfm").iterdir()) == sorted(names)


def test_publish_failing_midway_leaves_no_tsfm_csv_and_no_temp_file(tmp_path, monkeypatch):
    real = m8.os.replace

    def replace(a, b):
        if Path(b).name == "runs.csv":
            raise OSError("disk full")
        real(a, b)

    monkeypatch.setattr(m8.os, "replace", replace)
    with pytest.raises(OSError):
        m8.publish(tmp_path, T, b"csv", b"{}", b"runs")
    assert sorted(p.name for p in (tmp_path / "tsfm").iterdir()) == [f"inputs_{T}.json"]


def test_redactor_removes_work_stage_cache_repo_and_home_paths(tmp_path):
    home = str(Path.home())
    work, stage, cache = tmp_path / "w", tmp_path / "s", tmp_path / "c"
    red = m8.default_redactor(work, stage, cache)
    inputs = json.loads(json.dumps(KAGGLE_INPUTS))
    inputs["files"]["github/shadow_csv"]["path"] = f"{work}/working/rp43f/inputs/shadow_{T}.csv"
    inputs["flags"].append(f"x {stage}/input y {home}/z {m8.ROOT}/data")
    text = json.dumps(red.obj(inputs), ensure_ascii=False)
    assert str(tmp_path) not in text and home not in text and str(m8.ROOT) not in text
    assert f"<work>/working/rp43f/inputs/shadow_{T}.csv" in text and "<stage>/input" in text


# ---------------------------------------------------------------- 重播快取


def resp(kind, day="2026-12-02", stat="OK", rows=1, date=None):
    ymd = (date or day).replace("-", "")
    data = [["2330", "1"]] * rows
    if kind == "twse_mi_index":
        p = {"stat": stat, "date": ymd, "tables": [{"fields": ["指數"], "data": [["x"]]},
                                                 {"fields": ["證券代號", "最後揭示買價"], "data": data}]}
    elif kind == "twse_t86":
        p = {"stat": stat, "date": ymd, "data": data}
    elif kind == "twse_mi_margn":
        p = {"stat": stat, "date": ymd, "tables": [{"data": [["x"]]}, {"data": data}]}
    else:
        p = {"stat": stat.lower(), "date": ymd, "tables": [{"date": "115/12/02", "data": data}]}
    return json.dumps(p, ensure_ascii=False).encode("utf-8")


KAGGLE_URLS = [f["url"] for f in KAGGLE_INPUTS["fetches"] if f["url"].startswith("https://www.")]


def test_the_six_day_endpoints_the_cells_used_are_recognised_and_the_ranges_are_not():
    kinds = {m8.url_day(u)[0] for u in KAGGLE_URLS if m8.url_day(u)}
    assert kinds == set(m8.DAY_ENDPOINTS.values())
    assert {m8.url_day(u)[1] for u in KAGGLE_URLS if m8.url_day(u)} == {"2026-12-02"}
    ranges = [u for u in KAGGLE_URLS if "TWT49U" in u or "exDailyQ" in u]
    assert len(ranges) == 2 and all(m8.url_day(u) is None for u in ranges)
    assert m8.url_day("https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json") is None


@pytest.mark.parametrize("kind", sorted(m8.DAY_ENDPOINTS.values()))
def test_only_a_full_ok_response_for_that_day_before_t_is_cacheable(kind):
    assert m8.cacheable(kind, "2026-12-02", T, resp(kind))
    assert not m8.cacheable(kind, "2026-12-03", T, resp(kind, day="2026-12-03"))     # t 當天
    assert not m8.cacheable(kind, "2026-12-04", T, resp(kind, day="2026-12-04"))     # t 之後
    assert not m8.cacheable(kind, "2026-12-02", T, resp(kind, rows=0))               # 空的
    assert not m8.cacheable(kind, "2026-12-02", T, resp(kind, stat="很抱歉，沒有符合條件的資料!"))
    assert not m8.cacheable(kind, "2026-12-02", T, resp(kind, date="2026-12-01"))    # 回了別天
    assert not m8.cacheable(kind, "2026-12-02", T, b"<html>busy</html>")


def test_real_tpex_fixtures_holiday_is_not_cacheable_and_a_trading_day_is():
    hol = (EXCHANGE_FIXTURES / "tpex_otc_20260101_hol.json").read_bytes()
    day = (EXCHANGE_FIXTURES / "tpex_otc_20261106.json").read_bytes()
    assert not m8.cacheable("tpex_otc", "2026-01-01", "2026-01-05", hol)
    assert m8.cacheable("tpex_otc", "2026-11-06", "2026-11-09", day)
    assert m8.norm_day("115/11/06") == m8.norm_day("20261106") == m8.norm_day("2026/11/06") == "2026-11-06"


class FakeNet:
    """假時鐘和假回應：sleep 只把時間往前推，每次連線花 1 秒。"""

    def __init__(self, answers):
        self.now, self.sleeps, self.calls, self.answers = 1000.0, [], [], answers

    def clock(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(round(s, 6))
        self.now += s

    def opener(self, req, *a, **kw):
        url = req.full_url if isinstance(req, urllib.request.Request) else req
        self.calls.append((url, self.now))
        self.now += 1.0
        return io.BytesIO(self.answers[url])


def twse_url(day="20261202", what="MI_INDEX"):
    paths = {"MI_INDEX": f"afterTrading/MI_INDEX?date={day}&type=ALLBUT0999&response=json",
             "T86": f"fund/T86?response=json&date={day}&selectType=ALLBUT0999"}
    return f"https://www.twse.com.tw/rwd/zh/{paths[what]}"


def tpex_url(day="2026/12/02"):
    return f"https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={day}&type=EW&response=json"


def shim(tmp_path, net, max_requests=40, t=T):
    return m8.NetShim(t, tmp_path / "http", 6.5, max_requests, SHADOW_URL, b"date,stock_id\n", net.opener,
                      clock=net.clock, sleep=net.sleep)


def test_live_requests_wait_6_5_s_per_host_before_the_first_too_and_hosts_count_separately(tmp_path):
    u1, u2, u3 = twse_url(), twse_url(what="T86"), tpex_url()
    net = FakeNet({u1: resp("twse_mi_index"), u2: resp("twse_t86"), u3: resp("tpex_otc")})
    s = shim(tmp_path, net)
    for u in (u1, u3, u2):
        s.urlopen(urllib.request.Request(u, headers={"User-Agent": "x"}), timeout=45)
    # TWSE、櫃買第一次都先等 6.5 秒；TWSE 第二次離自己上一次結束已經 7.5 秒（中間是櫃買），不用再等
    assert net.sleeps == [6.5, 6.5]
    twse = s.summary()["exchange"]["www.twse.com.tw"]
    assert twse["live"] == 2 and twse["min_gap_s"] == 7.5 and s.summary()["exchange"]["www.tpex.org.tw"]["live"] == 1


def test_over_the_cap_raises_inputs_not_ready_which_the_cells_except_exception_cannot_catch(tmp_path):
    urls = [twse_url(d) for d in ("20261201", "20261202", "20261130")]
    net = FakeNet({u: resp("twse_mi_index") for u in urls})
    s = shim(tmp_path, net, max_requests=2)
    s.urlopen(urls[0])
    s.urlopen(urls[1])
    with pytest.raises(m8.InputsNotReady):
        s.urlopen(urls[2])
    assert not issubclass(m8.InputsNotReady, Exception) and not issubclass(m8.ShimRefused, Exception)
    assert len(net.calls) == 2


def test_replay_costs_no_wait_and_no_request_and_needs_promote_first(tmp_path):
    u = twse_url()
    net = FakeNet({u: resp("twse_mi_index")})
    first = shim(tmp_path, net)
    first.urlopen(u)
    assert first.summary()["pending"] == 1 and not (tmp_path / "http").exists()   # 檢查過輸出才存
    assert first.promote() == 1
    net2 = FakeNet({})
    second = shim(tmp_path, net2)
    assert second.urlopen(u).read() == resp("twse_mi_index")
    assert net2.calls == [] and net2.sleeps == [] and second.summary()["exchange"]["www.twse.com.tw"]["replay"] == 1


def test_a_corrupted_cache_entry_is_fetched_again(tmp_path):
    u = twse_url()
    net = FakeNet({u: resp("twse_mi_index")})
    s = shim(tmp_path, net)
    s.urlopen(u)
    s.promote()
    body = next((tmp_path / "http").glob("*.bin"))
    body.write_bytes(b"x" + body.read_bytes()[1:])
    shim(tmp_path, net).urlopen(u)
    assert len(net.calls) == 2


def test_nothing_dated_t_or_later_is_replayed_or_stored(tmp_path):
    u = twse_url("20261203")
    net = FakeNet({u: resp("twse_mi_index", day="2026-12-03")})
    s = shim(tmp_path, net)
    s.urlopen(u)
    assert s.summary()["pending"] == 0
    key = hashlib.sha256(u.encode()).hexdigest()   # 有人手動放進快取也不用
    (tmp_path / "http").mkdir()
    raw = resp("twse_mi_index", day="2026-12-03")
    (tmp_path / "http" / f"{key}.bin").write_bytes(raw)
    (tmp_path / "http" / f"{key}.json").write_text(json.dumps({"url": u, "sha256": hashlib.sha256(raw).hexdigest()}))
    assert s.replay(u) is None


def test_bad_responses_and_ranges_go_live_every_time_and_are_never_stored(tmp_path):
    rng = "https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate=20261202&endDate=20261202&response=json"
    hol = tpex_url("2026/12/01")
    net = FakeNet({rng: b'{"stat": "OK", "data": [["x"]]}', hol: resp("tpex_otc", day="2026-12-01", rows=0)})
    s = shim(tmp_path, net)
    s.urlopen(rng)
    s.urlopen(hol)
    assert s.summary()["pending"] == 0 and s.promote() == 0


def test_days_with_chips_incomplete_are_not_stored(tmp_path):
    u1, u2 = twse_url("20261201"), twse_url("20261202")
    net = FakeNet({u1: resp("twse_mi_index", day="2026-12-01"), u2: resp("twse_mi_index")})
    s = shim(tmp_path, net)
    s.urlopen(u1)
    s.urlopen(u2)
    skip = m8.skip_days_from_flags(["chips_incomplete_2026-12-01: inst 12 margin 1800", "us_stale: x"])
    assert skip == {"2026-12-01"} and s.promote(skip) == 1


def test_shadow_url_is_served_from_the_file_and_other_hosts_are_refused(tmp_path):
    net = FakeNet({})
    s = shim(tmp_path, net)
    assert s.urlopen(urllib.request.Request(SHADOW_URL)).read() == b"date,stock_id\n"
    assert s.shadow_served == 1 and net.calls == []
    for url in (SHADOW_URL.replace(SHA, "0" * 40), "https://example.org/x", "https://query1.finance.yahoo.com/v8"):
        with pytest.raises(m8.ShimRefused):
            s.urlopen(url)


def test_a_cached_entry_that_is_no_longer_cacheable_is_not_replayed(tmp_path):
    """手動放進快取、或舊版寫的、不合規則的回應（這裡是 stat 不是 OK）不重播，照樣連線。"""
    u = twse_url()
    key = hashlib.sha256(u.encode()).hexdigest()
    (tmp_path / "http").mkdir()
    raw = b'{"stat": "\\u5f88\\u62b1\\u6b49", "date": "20261202"}'
    (tmp_path / "http" / f"{key}.bin").write_bytes(raw)
    (tmp_path / "http" / f"{key}.json").write_text(json.dumps({"url": u, "sha256": hashlib.sha256(raw).hexdigest()}))
    net = FakeNet({u: resp("twse_mi_index")})
    s = shim(tmp_path, net)
    assert s.replay(u) is None
    s.urlopen(u)
    assert len(net.calls) == 1


class Redirecting(http.server.BaseHTTPRequestHandler):
    hits = []

    def do_GET(self):
        Redirecting.hits.append(self.path)
        if self.path.startswith("/from"):
            self.send_response(302)
            self.send_header("Location", "/to")
            self.end_headers()
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


def test_the_live_opener_does_not_follow_redirects():
    """證交所、櫃買的 3xx 變成 HTTPError（cells 的 get_json 重試後丟錯 → 回傳碼 2），轉址的那一次不送。
    用本機的 HTTP 伺服器（127.0.0.1），不連外。"""
    server = http.server.HTTPServer(("127.0.0.1", 0), Redirecting)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        Redirecting.hits.clear()
        with pytest.raises(urllib.error.HTTPError) as e:
            m8.exchange_opener()(urllib.request.Request(base + "/from"), timeout=10)
        assert e.value.code == 302 and Redirecting.hits == ["/from"]
        with m8.exchange_opener()(base + "/ok", timeout=10) as resp:
            assert resp.read() == b"{}"
    finally:
        server.shutdown()
        server.server_close()


WATCHED = """import os, sys, time
sys.path.insert(0, sys.argv[1])
from src.models import m8_tsfm_rp43 as m8
assert m8.start_watchdog(interval=0.2) is not None
grandchild = os.fork()
if grandchild == 0:
    time.sleep(60)
    os._exit(0)
open(sys.argv[2], "w").write(f"{os.getpid()} {grandchild}")
time.sleep(60)
"""
MIDDLE = """import os, subprocess, sys, time
proc = subprocess.Popen([sys.executable, "-c", sys.argv[1], sys.argv[2], sys.argv[3]], start_new_session=True,
                        env={**os.environ, "TSFM_DEADLINE": str(time.time() + 3600)})
time.sleep(60)
"""


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except (OSError, IndexError):
        return False


def wait_for(path: Path, seconds: float = 30) -> str:
    deadline = time.monotonic() + seconds
    while not (path.exists() and path.read_text()) and time.monotonic() < deadline:
        time.sleep(0.1)
    return path.read_text()


@pytest.mark.skipif(not Path("/proc").is_dir(), reason="要 Linux（oop）")
def test_a_child_whose_parent_is_killed_kills_its_group(tmp_path):
    """run_daily 被 SIGKILL：子程序（start_new_session，不在 run_daily 那組）和它開的孫程序幾秒內都要不在。"""
    pids = tmp_path / "pids"
    middle = subprocess.Popen([sys.executable, "-c", MIDDLE, WATCHED, str(ROOT), str(pids)])
    try:
        child, grandchild = (int(x) for x in wait_for(pids).split())
        os.kill(middle.pid, signal.SIGKILL)
        middle.wait(timeout=10)
        deadline = time.monotonic() + 10
        while not (gone(child) and gone(grandchild)) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert gone(child) and gone(grandchild)
    finally:
        middle.kill()
        for pid in [int(x) for x in (pids.read_text().split() if pids.exists() else [])]:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)


@pytest.mark.skipif(not Path("/proc").is_dir(), reason="要 Linux（oop）")
def test_a_child_past_its_own_deadline_stops_even_if_the_parent_waits():
    code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from src.models import m8_tsfm_rp43 as m8; "
            "m8.start_watchdog(interval=0.2); time.sleep(60)")
    started = time.monotonic()
    proc = subprocess.Popen([sys.executable, "-c", code, str(ROOT)], start_new_session=True, stderr=subprocess.PIPE,
                            env={**os.environ, "TSFM_DEADLINE": str(time.time() + 1)})
    _, err = proc.communicate(timeout=30)
    assert proc.returncode in (-signal.SIGKILL, m8.CODE_CRASH) and time.monotonic() - started < 15
    assert "截止時間" in err.decode("utf-8")


def test_no_watchdog_without_a_deadline():
    assert m8.start_watchdog(env={}) is None and m8.start_watchdog(env={"TSFM_DEADLINE": "x"}) is None


def test_run_shim_skips_pip_and_refuses_git_clone():
    calls, skipped = [], []
    run = m8.make_run_shim(lambda *a, **k: calls.append(a), skipped)
    assert run([sys.executable, "-m", "pip", "install", "-q", "einops"], check=True).returncode == 0
    with pytest.raises(m8.ShimRefused):
        run(["git", "clone", "-q", "https://github.com/x/y", "/tmp/y"], check=True)
    with pytest.raises(m8.ShimRefused):
        run(["git", "-C", "/tmp/y", "checkout", "-q", "abc"], check=True)
    run(["true"])
    assert skipped == ["-m pip install -q einops"] and calls == [(["true"],)]


class FakeTime:
    def __init__(self):
        self.t, self.sleeps = 5000.0, []

    def time(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def test_the_template_get_json_waits_1_5_s_even_on_a_replay_until_patched(tmp_path, monkeypatch):
    """執行模板裡真正的 get_json cell：沒改預設值時每次都先等 1.5 秒（重播也等），改成 0 後重播完全不等。"""
    cells = cells_rendered()
    u = twse_url()
    net = FakeNet({u: resp("twse_mi_index")})
    s = shim(tmp_path, net)
    s.urlopen(u)
    s.promote()
    replay = shim(tmp_path, FakeNet({}))
    monkeypatch.setattr(urllib.request, "urlopen", replay.urlopen)
    ft = FakeTime()
    g = {"time": ft, "json": json, "hashlib": hashlib, "FETCH_LOG": [], "utc_now": lambda: "now"}
    exec(compile(cells[m8.find_cell(cells, m8.GET_JSON_MARK)], "<get_json cell>", "exec"), g)
    g["get_json"](u)
    g["get_json"](u)
    assert ft.sleeps == [1.5]   # 第二次離上一次 0 秒，等滿 1.5
    m8.patch_get_json(g)
    ft.t += 0.1
    assert g["get_json"](u)["stat"] == "OK"
    assert ft.sleeps == [1.5] and len(g["FETCH_LOG"]) == 3 and replay.summary()["exchange"]["www.twse.com.tw"]["replay"] == 3
    with pytest.raises(m8.TsfmStop):
        m8.patch_get_json(g)   # 預設值已經不是 1.5：模板換了就停


# ---------------------------------------------------------------- stage、版本、requirements


def fake_stage(root: Path) -> Path:
    st = root / "stage"
    (st / "hf_home" / "hub" / ".locks").mkdir(parents=True)
    (st / "hf_home" / "hub" / "blob").write_bytes(b"weights")
    (st / "hf_home" / "hub" / ".locks" / "x.lock").write_bytes(b"")
    (st / "hf_home" / "snap").symlink_to("hub/blob")
    (st / "hf_home" / "xet" / "logs").mkdir(parents=True)
    (st / "hf_home" / "xet" / "logs" / "a.log").write_text("log")
    for clone, commit in (("Kronos", "a" * 40), ("timesfm", "b" * 40)):
        (st / "tmp" / clone / ".git").mkdir(parents=True)
        (st / "tmp" / clone / ".git" / "HEAD").write_text(commit + "\n")
        (st / "tmp" / clone / "__pycache__").mkdir()
        (st / "tmp" / clone / "__pycache__" / "m.pyc").write_bytes(b"pyc")
        (st / "tmp" / clone / "m.py").write_text("x = 1\n")
    (st / "input" / "a").mkdir(parents=True)
    (st / "input" / "a" / "manifest.json").write_text("{}")
    (st / m8.LOCK_NAME).write_text("")
    return st


def stage_pins(st: Path) -> dict:
    man = m8.stage_manifest(st)
    return {"stage": {"files": man["files"], "links": man["links"],
                      "clones": {"tmp/Kronos": "a" * 40, "tmp/timesfm": "b" * 40}}}


def test_stage_manifest_skips_locks_caches_and_git_internals(tmp_path):
    st = fake_stage(tmp_path)
    man = m8.stage_manifest(st)
    assert sorted(man["files"]) == ["hf_home/hub/blob", "input/a/manifest.json", "tmp/Kronos/m.py", "tmp/timesfm/m.py"]
    assert man["links"] == {"hf_home/snap": "hub/blob"}
    assert man["files"]["hf_home/hub/blob"] == {"bytes": 7, "sha256": hashlib.sha256(b"weights").hexdigest()}
    assert m8.check_stage(st, stage_pins(st)) == []


def test_stage_check_finds_a_changed_size_a_missing_file_and_a_moved_clone(tmp_path):
    st = fake_stage(tmp_path)
    pins = stage_pins(st)
    (st / "hf_home" / "hub" / "blob").write_bytes(b"weights2")
    (st / "input" / "a" / "manifest.json").unlink()
    (st / "tmp" / "Kronos" / ".git" / "HEAD").write_text("c" * 40)
    problems = m8.check_stage(st, pins)
    assert len(problems) == 3, problems


def test_full_stage_check_finds_same_size_different_bytes_and_lists_extra_files_without_failing(tmp_path):
    st = fake_stage(tmp_path)
    pins = stage_pins(st)
    pins["stage"]["clones"] = {}
    (st / "hf_home" / "hub" / "blob").write_bytes(b"weightz")
    (st / "input" / "a" / "extra.parquet").write_bytes(b"x")
    assert m8.check_stage(st, pins) == []
    problems = m8.check_stage(st, pins, full=True)
    assert len(problems) == 1 and "sha256" in problems[0]
    assert m8.stage_extras(st, pins) == ["input/a/extra.parquet"]


def test_the_stamp_catches_a_same_size_change_after_verify_and_a_missing_stamp(tmp_path):
    st = fake_stage(tmp_path)
    pins = stage_pins(st)
    assert "沒有" in m8.check_stamp(st, pins)[0]   # 還沒跑過 --verify-stage
    m8.write_stamp(st, pins)
    assert m8.check_stamp(st, pins) == [] and m8.STAMP_NAME not in m8.stage_manifest(st)["files"]
    blob = st / "hf_home" / "hub" / "blob"
    stat = blob.stat()
    with open(blob, "r+b") as f:   # 原地改寫、大小一樣（硬連結的另一邊被改時就是這樣）
        f.write(b"W")
    os.utime(blob, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert m8.check_stage(st, pins) == []   # 只看大小看不出來
    assert len(m8.check_stamp(st, pins)) == 1
    assert m8.check_stamp(st, {"stage": {"files": {}}}) == []   # 測試用的空清單不看


def test_a_run_refuses_pins_whose_validated_pair_does_not_render_to_its_hash(tmp_path):
    pins = json.loads(light_pins(tmp_path).read_text())
    pins["validated"]["rendered_code_sha256"] = "0" * 64
    bad = tmp_path / "bad_pins.json"
    bad.write_text(json.dumps(pins))
    assert m8.main(cli(tmp_path, pins=bad)) == m8.CODE_PINS
    assert "渲染" in (tmp_path / "cache" / "last_error.txt").read_text(encoding="utf-8")


def test_pins_stage_lists_the_live_inputs_weights_and_clone_commits():
    st = PINS["stage"]
    assert st["layout"] == m8.STAGE_LAYOUT and st["lock"] == m8.LOCK_NAME
    assert st["clones"] == {"tmp/Kronos": "67b630e67f6a18c9e9be918d9b4337c960db1e9a",
                            "tmp/timesfm": "918df02c9d366b2145bc5876135fa2131d3ed2a6"}
    files = st["files"]
    assert all(r.split("/")[0] in ("hf_home", "tmp", "input") for r in files)
    for need in ("tmp/hf/Kronos-small/model.safetensors", "tmp/hf/Kronos-Tokenizer-base/model.safetensors",
                 "input/notebooks/modelnovice/rp-43a-extend-data-through-2026-11-30/rp43a/twfm_data/panel.parquet",
                 "input/notebooks/modelnovice/rp-43e-save-december-heads/rp43e/dec_bundle/manifest.json",
                 "input/notebooks/modelnovice/rp-43b-extend-frozen-tsfm-cache/rp43b/manifest.json"):
        assert need in files, need
    assert not any("/rp43c/" in r or "/rp43d/" in r for r in files)   # asof 才用
    assert all(len(e["sha256"]) == 64 and e["bytes"] >= 0 for e in files.values())


def test_requirements_tsfm_equals_the_pinned_packages_plus_pytest_and_has_no_local_path():
    text = (ROOT / "requirements-tsfm.txt").read_text(encoding="utf-8")
    assert "file://" not in text and "/home" not in text and "student_home" not in text and "@ " not in text
    pins = dict(ln.split("==") for ln in (l.strip() for l in text.splitlines()) if ln and not ln.startswith("#"))
    test_only = {"pytest": "9.1.1", "pluggy": "1.7.0", "iniconfig": "2.3.1"}
    assert {k: v for k, v in pins.items() if k not in test_only} == PINS["packages"]
    assert {k: pins[k] for k in test_only} == test_only
    assert PINS["packages"]["torch"] == "2.11.0+cpu" and PINS["python"] == "3.12" and PINS["threads"] == 2


def test_versions_check_reports_python_and_package_differences():
    pins = {"python": "2.7", "packages": {"surely-not-installed-pkg": "1.0", "pytest": "0.0.1"}}
    problems = m8.check_versions(pins)
    assert len(problems) == 3, problems


# ---------------------------------------------------------------- 回傳碼（沒跑到 cells 就停的）


def cli(tmp_path, *extra, date=T, shadow=None, pins=None, stage=None):
    shadow = shadow or tmp_path / "shadow.csv"
    if not shadow.exists():
        shadow.write_text(f"date,stock_id\n{date},2330\n")
    stage = stage or tmp_path / "stage"
    stage.mkdir(exist_ok=True)
    return ["--date", date, "--repo-sha", SHA, "--shadow-csv", str(shadow), "--submission-dir", str(tmp_path / "sub"),
            "--stage-dir", str(stage), "--work-dir", str(tmp_path / "work"), "--cache-dir", str(tmp_path / "cache"),
            "--template", str(TEMPLATE), "--pins", str(pins or PINS_PATH), *extra]


def light_pins(tmp_path) -> Path:
    """stage、套件都不核對的 pins（模板、哨兵照真的），讓測試走到 shadow csv 和時間的檢查。"""
    pins = json.loads(json.dumps(PINS))
    pins["stage"] = {"files": {}, "links": {}, "clones": {}}
    pins["packages"] = {}
    pins["python"] = f"{sys.version_info.major}.{sys.version_info.minor}"
    path = tmp_path / "pins.json"
    path.write_text(json.dumps(pins))
    return path


def test_lock_held_by_another_child_is_code_4(tmp_path):
    args = cli(tmp_path)
    with open(tmp_path / "stage" / m8.LOCK_NAME, "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert m8.main(args) == m8.CODE_BUSY
    assert not (tmp_path / "sub").exists()


def test_missing_stage_template_or_versions_is_code_3_and_writes_last_error(tmp_path):
    assert m8.main(cli(tmp_path)) == m8.CODE_PINS   # 空的 stage：清單上的檔都不在
    last = (tmp_path / "cache" / "last_error.txt").read_text(encoding="utf-8")
    assert "缺 " in last and str(tmp_path) not in last and str(Path.home()) not in last
    bad = tmp_path / "bad.ipynb"
    bad.write_bytes(TEMPLATE.read_bytes() + b" ")
    assert m8.main(cli(tmp_path) + ["--template", str(bad)]) == m8.CODE_PINS
    gone = tmp_path / "nostage"
    args = cli(tmp_path)
    args[args.index("--stage-dir") + 1] = str(gone)
    assert m8.main(args) == m8.CODE_PINS
    assert not (tmp_path / "sub").exists() and not (tmp_path / "work").exists()


def test_shadow_csv_of_another_day_or_a_future_t_is_code_2(tmp_path, monkeypatch):
    pins = light_pins(tmp_path)
    shadow = tmp_path / "other.csv"
    shadow.write_text("date,stock_id\n2026-12-02,2330\n")
    assert m8.main(cli(tmp_path, shadow=shadow, pins=pins)) == m8.CODE_INPUTS
    monkeypatch.setattr(m8, "taipei_now", lambda: datetime(2026, 12, 30, 23, 0, tzinfo=m8.TAIPEI))   # 時鐘固定，不靠今天
    assert m8.main(cli(tmp_path, date="2026-12-31", pins=pins)) == m8.CODE_INPUTS
    monkeypatch.setattr(m8, "taipei_now", lambda: datetime(2026, 12, 31, 5, 59, tzinfo=m8.TAIPEI))
    assert m8.main(cli(tmp_path, date="2026-12-31", pins=pins)) == m8.CODE_INPUTS   # t 當天 06:00 前
    assert not (tmp_path / "sub").exists() and not (tmp_path / "work").exists()


def test_a_work_dir_left_from_an_earlier_run_is_refused(tmp_path):
    (tmp_path / "work" / "working").mkdir(parents=True)
    assert m8.main(cli(tmp_path, pins=light_pins(tmp_path))) == m8.CODE_CRASH


def test_missing_arguments_exit_1_not_2(tmp_path):
    with pytest.raises(SystemExit) as e:
        m8.main(["--date", T])
    assert e.value.code == m8.CODE_CRASH
