# 專案沿革

2026-11-06～11-21 每次改動的日期、原因和第一次正式跑的時間。原本是根目錄 `CLAUDE.md` 開頭的一整段，2026-12-03 使用者要求搬到這裡（省每一輪的 token），內容一字沒改，只照日期斷行。現在的狀態看 `CLAUDE.md` 的「現況」；每一項的細節在各段提到的檔。

## 逐次紀錄

- `src/crawler.py`、`src/features.py` 已實作，離線測試通過。
- 2026-11-06 第一次連網試跑（研究模式，t = 11/06，沒有上傳）：老師 Training／Live（Live 用原本的網址、只信任 `configs/live_ca.pem`）、yfinance、期交所台指期都抓到，特徵表 32 個模型欄，兩輪獨立檢查沒有 blocker，`data/raw/`、`data/processed/` 已推上去給組員。
- 2026-11-07：`run_daily_test.py` 串起爬蟲、特徵、組員的邏輯迴歸（`src/online_lr.py`）和上傳（`src/submit.py`、`src/site_api.py`）。排程在學校的 oop.cs.nccu.edu.tw（台北 07:10、07:25、07:40、07:55、08:05，使用者 2026-11-07 從 GCP 改過來、11-08 加到五次；11-11 加 08:25，只補日韓當天的開盤；11-17 加傍晚打分，11-18 起 16:10、20:00），使用者 Mac 08:15 起的備援寫好了但沒有裝（2026-11-09 查到 launchd 沒有這個工作，使用者決定先不裝），現在只有 oop。`submit.enabled` 是 true，`submit.phase` 決定交 Phase 1 還是 2（細節在 `memory/context/02-pipeline.md`）。當時 `train.py`、`predict.py`、`run_daily.py` 是骨架（2026-11-15 刪掉骨架，`run_daily.py` 換成正式的主程式）。
- 2026-11-09：證交所、櫃買回補完（2020-01-02～2026-11-06）；長表加 17 欄給組員研究（交易所估值和委買賣、日韓開盤跳空、老師 S&P 500／Nasdaq 用 t 那列的版本、`kospi`），都不進 `model_columns`；每天抓交易所的 `exchange.enabled` 使用者 2026-11-10 打開，11-11 第一次跑成功。
- 2026-11-11：VIXTWN、CNN 恐懼貪婪（使用者 2026-11-09 要的）推上去，爬蟲多兩步、長表多 4 欄變 84 欄，也都不進 `model_columns`，11-12 07:10 第一次正式跑。
- 2026-11-11：使用者要台股開盤前拿到日韓當天的開盤，選了 yfinance、08:25 抓、只寫進長表：`crawler.open_today()` 從 Yahoo 一分鐘K棒抓，存 `data/raw/open_today/`，`run_daily_test.py` 抓到後重寫特徵表，t 那列的 `kospi_open_gap`、`n225_open_gap` 才有值；每日模型和上傳不變，11-12 08:25 第一次正式跑（細節在 `memory/projects/01-crawler.md`、`03-features.md`）。
- 2026-11-11：使用者要一個網址給組員拿所有原始資料的每個欄，`src/merge_raw.py` 把 `data/raw/` 併成 `data/merged/` 的個股表和市場表，每格是來源的原字串、不對齊 t，排程每次上傳後更新，失敗不擋上傳，不碰 `data/processed/`（細節在 `memory/context/05-data-rules.md`、`02-pipeline.md`）。
- 2026-11-09 那批程式和重建的 `data/processed/`（80 欄）、交易所原始檔、`kospi.csv` 在 11-09 下午一起推上去。
- 2026-11-11 晚上組員把特徵表改成 107 欄、模型欄 55 欄（個股自己的 lag、盤中報酬、跳空、成交股數、前一天 OHLC），只推了程式；11-12 01:05 在 oop 重建 `data/processed/` 補推。
- 2026-11-12 18:35 組員又加 3 個產業欄（110 欄，模型欄不變）、一樣只推程式，23:09 在 oop 重建補推（`memory/context/02-pipeline.md`）。
- 2026-11-12：使用者要每天交件的模型暫時換成目前回測最穩定的，早上先用 `persist`（`src/persist_rule.py` 的持續性規則，每天 25 檔猜漲、25 檔猜跌，不看大盤方向）；同一天晚上使用者決定換成排名集成，`configs/config.yaml` 的 `daily_model.kind` 是 `rank_ensemble`（`src/rank_ensemble.py`，Kaggle notebook 16 的 `X_price`，每天早上重訓三個模型，也是 25 漲 25 跌），`fallback` 是 `[persist, online_lr]`，算不出來時照順序換；換模型改 `kind` 和 `fallback` 兩行（細節在 `memory/context/02-pipeline.md`、`memory/reference/05-daily-model.md`）。
- 2026-11-15 晚上使用者決定換成 `c2v2d`（`src/c2_tilt.py`，排名集成再依大盤方向換高低 β，狀態都是 07:10 前就有的），`fallback` 是 `[c2, rank_ensemble, persist, online_lr]`，11-16 起生效，12-06 再看要不要改成 `c2`。
- 2026-12-08 使用者決定換成 `c2`（組員 11-15 的提議；12-06 規則算出來是維持 `c2v2d`，使用者看過數字後仍選 `c2`）：`kind: c2`、`fallback: [rank_ensemble, persist, online_lr]`，12-08 07:10 起生效，`c2v2d` 留在 `shadow`。
- 2026-12-13 下午使用者決定換回 `c2v2d`（`c2` 當主模型是 12-08～12-11 四個交易日）：`kind: c2v2d`、`fallback: [c2, rank_ensemble, persist, online_lr]`，12-14 07:10 起生效，`c2` 留在 `shadow`。改設定時 oop 連不上，只做了靜態檢查。
- 2026-11-16 使用者要每天影子跑：`daily_model.shadow` 的五個模型（2026-11-20 加第六個只記不交的 `overnight_up`：前一晚美股大跌就全猜漲，`src/models/m5_overnight_up.py`，BT 研究的前 10% 規則；同一天加第七個只記不交的 `rank_inst`：排名集成加法人 23 欄，`src/models/m6_rank_inst.py`，早上法人資料沒到就傍晚打分前補算）交件後都算一遍，存 `data/submission/shadow_<t>.csv`、不上傳，組員先手動交的日子也做；同一天也決定請組員別再先手動交（細節在 `memory/context/02-pipeline.md`）。
- 2026-11-17：排程不上傳的日子（組員先交、已經交好、上次送出沒核對完成、網站讀不到），t 還沒爬過也補爬（`run_daily.py` 的 `ensure_crawled`）；SD 01 回測看不出 t 當天開盤前的資料有用，08:47 不做模型重算（`memory/projects/12-same-day-features.md`）。同一天使用者決定：排程交的那份資料不完整（用了備援，或方向模型的狀態有缺）時，之後的時段補齊後預測變了就重交，一天最多多交一次（`complete_<t>.json`）；GitHub 連不上時重試約 2 分鐘再用本機的程式照爬照交（`submit.require_push_before_post: false`，裝第二台排程前改回 true）；傍晚打分（`src/pipeline/step6_evening_score.py`，oop 16:10、20:00 跑 `run_daily.py --sync --evening`）只下載老師 Live，當天就替影子跑和網站上我們那份打分，寫 `shadow_scores.csv`、`site_scores.csv`，不上傳、不重建特徵表（細節都在 `memory/context/02-pipeline.md` 的「2026-11-17 的決定」）。
- 2026-11-15 晚上使用者要照一般機器學習專案整理 `src/`（細節交給 Claude）：每天的流程照順序放 `src/pipeline/step1_crawler.py`～`step5_merge_raw.py`（加 `site_api.py`、`utils.py`），模型照日期放 `src/models/m1_online_lr.py`～`m4_c2_tilt.py`，排程跑 `run_daily.py`（`run_daily_test.py` 只轉過去），`models/` 只放訓練好的模型檔、現在是空的；這段之前寫的舊檔名對照在 `memory/context/02-pipeline.md` 的「檔案結構為什麼這樣」。之後特徵欄位再變，程式和 pull 之後 `--rebuild` 的 `data/processed/` 一定要同一次推，少一樣每天的特徵會因為欄位不同停下；先 pull 再重建、避開台北 07:00～08:40 推，步驟在 `memory/context/02-pipeline.md` 的「特徵欄位變了怎麼推」。
