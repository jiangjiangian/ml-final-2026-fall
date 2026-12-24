# 給 Claude Code 的規則

這是課程 ML 期末專案（2026 秋）的比賽主程式，分支 `claude/stock-market-challenger`，repo `jiangjiangian/ml-final-2026-fall`。每個台股交易日的台北 09:00 前，預測 50 檔股票當天會不會「收盤高於開盤」（`y = 1` 代表 `adj_close > adj_open`），把 0/1 寫成 CSV 上傳課程網站。

## 現況

2026-12-03 整理。每次改動的日期和原因在 `memory/context/06-project-history.md`，細節在 `memory/context/02-pipeline.md`。

- 主程式：排程跑 `run_daily.py`（`run_daily_test.py` 只轉過去）。每天的流程照順序在 `src/pipeline/step1_crawler.py`～`step5_merge_raw.py`（加 `step6_evening_score.py`、`site_api.py`、`utils.py`），模型在 `src/models/m1_online_lr.py`～`m6_rank_inst.py`，`models/` 只放訓練好的模型檔。
- 每天交的模型：`configs/config.yaml` 的 `daily_model.kind` 是 `c2v2d`（`src/models/m4_c2_tilt.py`，11-16～12-07 用它；12-08～12-11 換成 `c2`；使用者 2026-12-13 決定換回 `c2v2d`，12-14 起生效，`c2` 留在影子跑），`fallback` 是 `[c2, rank_ensemble, persist, online_lr]`，算不出來時照順序換。換模型改 `kind` 和 `fallback` 兩行（`memory/reference/05-daily-model.md`）。
- 影子跑：`daily_model.shadow` 的模型交件後都算一遍，存 `data/submission/shadow_<t>.csv`，不上傳。 TSFM 影子跑（`daily_model.tsfm`，使用者 2026-12-04，2026-12-08 起開著、到 12-24）：交件後的時段用 `.venv-tsfm` 的子程序算大模型三欄，存 `data/submission/tsfm/`，只記不交；步驟、要看的 log、怎麼停在 `deploy/tsfm_setup.md`。
- 排程：只有學校的 oop.cs.nccu.edu.tw。台北 07:10、07:25、07:40、07:55、08:05 交件，08:25 只補日韓當天的開盤，16:10、20:00 傍晚打分（`run_daily.py --sync --evening`，不上傳）。使用者 Mac 的備援沒有裝。
- 上傳：`submit.enabled` 是 true，`submit.phase` 決定交 Phase 1 還是 2。排程交的那份資料不完整時，之後的時段補齊後預測變了就重交，一天最多多交一次。`submit.require_push_before_post: false`，裝第二台排程前改回 true。2026-11-16 起請組員別再先手動交。
- 資料：特徵表 110 欄、模型欄 55 欄（2026-11-12 的數字）。長表裡給組員研究的欄都不進 `model_columns`。`data/merged/` 是給組員的原始資料合併表，不碰 `data/processed/`。
- 特徵欄位再變時：程式和 pull 之後 `--rebuild` 的 `data/processed/` 一定要同一次推，少一樣每天的特徵會因為欄位不同停下。先 pull 再重建、避開台北 07:00～08:40 推，步驟在 `memory/context/02-pipeline.md` 的「特徵欄位變了怎麼推」。

## 先讀哪個檔

細節都在 `memory/`，一個主題一個檔。動手前讀相關的那幾份：

| 要做的事 | 讀 |
|---|---|
| 新增、搬動、刪除 memory 或 notebooks 的檔：放哪個資料夾、檔名怎麼編號、要一起改哪裡（2026-11-16） | `memory/README.md`、`notebooks/README.md`（子資料夾各有一份 README） |
| 查名詞 | `memory/reference/01-glossary.md` |
| 給組員查的說明（2026-11-12 從 README 移過來）：特徵表每一欄、合併表、每天交件的模型、排程主機、證交所和櫃買 | `memory/reference/` 的 `02-feature-table.md`、`04-merged-data.md`、`05-daily-model.md`、`06-runner-hosts.md`、`03-exchange-backfill.md` |
| 比賽規則、課程網站 API、上傳的規矩、Phase 1 結果 | `memory/context/01-competition.md` |
| 每天的流程、指令、失敗時怎麼手動交 | `memory/context/02-pipeline.md` |
| 寫爬蟲或特徵：時間對齊、美股日期、-1、交易日曆、資料存放 | `memory/context/05-data-rules.md` |
| 本機環境、分支、舊系統封存、skills、輸出風格 | `memory/context/04-environment.md` |
| 還沒決定的事和線索 | `memory/context/03-open-questions.md` |
| 專案沿革：2026-11-06～11-21 每次改動的日期、原因、第一次正式跑的時間（2026-12-03 從這份檔的開頭搬過去） | `memory/context/06-project-history.md` |
| `src/pipeline/step1_crawler.py`（爬蟲）的設計和進度 | `memory/projects/01-crawler.md` |
| `src/pipeline/step2_features.py`（特徵）的規劃：清理規則、交易日、lag 公式、對照測試 | `memory/projects/03-features.md` |
| Kaggle 上平行訓練的模型研究（另一個 session 在用） | `memory/projects/02-kaggle-models.md` |
| 2026_1111 原始特徵實驗（Kaggle 01～37、07b、09b）的方法、結果、下一步 | `memory/projects/04-raw-feature-experiments.md` |
| 實驗設計的審稿（第三方 agent）、排行榜的事實、AutoML 和調參數、文獻、還沒決定的事 | `memory/projects/05-experiment-critique.md` |
| 特徵篩選和模型集成的文獻（2026-11-14 研究 workflow，查證過的 108 篇）和收斂的實驗計畫 | `memory/projects/10-literature-features-models.md` |
| Decider（開盤前猜當天大盤盤中方向的模型，Kaggle D01 起，使用者 2026-11-12 用 `/goal` 加 `/loop` 交辦）：先讀狀態檔的階段和下一步，定義、每本的數字、事先寫好的判斷在專案檔 | `memory/projects/06-decider-research-state.md`、`memory/projects/07-decider-market-direction.md` |
| 大盤擇時 MT（每天依大盤預測調猜漲的檔數，Kaggle MT 01 起，使用者 2026-11-13 用 `/goal` 交辦，和 Decider 分開）：先讀狀態檔，文獻辯論、評估規則、事先登記、每本的數字在專案檔 | `memory/projects/08-market-timing-research-state.md`、`memory/projects/09-market-timing.md` |
| 當天開盤前資料 SD（t 當天 09:00 前的日韓開盤、台指期 08:45 開盤能不能讓每個模型變好，Kaggle SD 01 起，使用者 2026-11-17 交辦；回測變好才做 08:47 重算重交）：事先登記、每本的結果 | `memory/projects/12-same-day-features.md` |
| 突破研究 BT（在模擬 Phase 2 超過第一名：第一名的分數解剖、選擇性擇時、HMM 和馬可夫切換、動態追蹤，Kaggle BT 01 起，使用者 2026-11-15 用 `/goal` 交辦，和 Decider、MT 分開）：狀態、主持人查到的事實、評估規則、每本的六段紀錄 | `memory/projects/11-breakthrough-research.md` |
| 解封研究 UB（不綁 25 漲 25 跌、自己決定每天猜幾檔漲的模型，Kaggle UB 01 起，使用者 2026-11-19 交辦；過關標準是回測贏 c2v2d 再影子跑 5 天，過關前每天照交 c2v2d）：目標、使用者的決定、以前測過的、規則 | `memory/projects/13-unbound-count-model.md` |
| C2 架構和訓練期 CT（c2、c2v2d 每一層的設定，包括方向模型、β、排名集成用多近的資料訓練，Kaggle CT 01 起，使用者 2026-11-20 用 `/goal` 交辦）：事先登記的家族、格子、期間、判斷 | `memory/projects/14-c2-tuning.md` |
| DoubleAdapt DA（使用者 2026-11-20 給的 Colab notebook：KDD 2023 的增量元學習，能不能對抗大幅波動，Kaggle DA 01 起，只報告）：方法、資料和標籤、比較、事先寫的判讀 | `memory/projects/15-doubleadapt.md` |
| 概念漂移 DR（使用者 2026-11-20 晚上貼的抗漂移建議，篩過哪些是本來的設計、哪些測過、哪些沒測過；Kaggle DR 01 起）：篩選表、計畫、DR 01 的結果 | `memory/projects/16-concept-drift.md` |
| KDD 模型從頭設計 KD（使用者 2026-11-21 凌晨要的：照 Qlib、TRA、HIST、PatchTST、TimeDistill、Numerai、Jane Street、XForecast 這些模型和比賽的原本設計，從頭做資料和特徵，不沿用以前的研究；Kaggle KD 01～07）：要求、和以前不同的規則、每本的狀態 | `memory/projects/17-kdd-models-from-scratch.md` |
| 股市反彈訊號 RB（使用者 2026-11-21 用 `/goal` 交辦：找出開盤前看得到、在沒看過的時間也成立的反彈訊號，最後寫成 HTML 統整，放 `notebooks/teammate/exports/`；Kaggle RB 01 起，用期交所台指期 1998 起和 FinMind 個股 1998～2003 的資料）：定義、事先登記、每本的結果 | `memory/projects/18-rebound-signal.md` |
| AI 操盤 agent 的可行性研究（使用者 2026-11-20 晚上用 `/goal` 交辦、以免費為前提，11-21 暫停，只差寫報告）：架構、嚴謹評估、免費模型、台股實務和法規的結論草稿，和查證的更正 | `memory/projects/19-ai-agent-feasibility.md` |
| 全新 ML 研究 pipeline（使用者 2026-11-23 交辦）：從少量特徵和簡單模型開始，在 Kaggle 逐階比較新架構、反彈訊號與可變猜漲檔數；狀態檔為跨回合自動續跑檢查點，交接檔含 Antigravity／Google 模型執行規則，RP 01 實驗報告記於 `22-ml-research-pipeline.md` | `memory/projects/21-ml-research-pipeline-state.md`、`memory/projects/22-ml-research-pipeline.md`、`memory/projects/20-ml-research-pipeline-handoff.md` |
| 近半年股票預測方法的網路研究（使用者 2026-11-27 交辦：正式期連續虧損後，查 2026-05～11 有實盤或真正樣本外證據的方法，和 c2v2d 的 8 天虧損對照，列出還沒試過和確定沒用的方向；14 條關鍵引用回原文核對過） | `memory/projects/23-recent-prediction-research.md` |
| 時序大模型遷移學習和領域適應的研究（使用者 2026-11-28 用 `/deep-research` 交辦：微調 Kronos 這類大模型合不合理、要多少資料、input 樣式、符不符合題目、兩種 shift 怎麼處理、暴力美學的正反證據、李宏毅的遷移學習和領域適應課程、對抗式學習；關鍵數字回原文核對過，建議照已登記的 RP 40 走） | `memory/projects/24-tsfm-transfer-learning-research.md` |
| 大模型優化 TO（使用者 2026-12-10 傍晚交辦：持續優化大模型、自己迭代，目標每天平均 25；validation 挑模型、test 只觀察、walk-forward；Kaggle RP 44 起）：先讀狀態檔的清單和候選紀錄，數字記在 22 | `memory/projects/25-tsfm-optimization-state.md` |
| 從零重新設計 Z（使用者 2026-12-11 交辦：Claude 和 Antigravity 在空白資料夾 `/Users/ian/Desktop/ml-final-zero` 從零設計，不沿用舊模型和舊特徵；題目只放比賽規則和排行榜的數字）：要求、做法、Antigravity 命令列的用法、狀態 | `memory/projects/26-zero-redesign.md` |
| c2 消融和權重 blending AB、同情境完整計畫 FS（使用者 2026-12-12 交辦：c2 或 c2v2d × ridge、kernel ridge、LightGBM、online_lr 的組合，加林軒田的 linear blending α、stacking、bagging、AdaBoost；FS 從特徵篩選和每個模型的重訓頻率做起，背景 workflow 做 FS01～FS05；Kaggle AB 01 起）：使用者的決定、事先登記、期間、決賽名單 | `memory/projects/27-c2-ablation-blending.md` |
| 期末報告的模型比較 RP 45～50（使用者 2026-12-24 交辦：Online Logistic、C2（報告的 C2 是 `rank_ensemble`）、C2V2d、組員的 FM29、全猜 0 在同一組 train、validate、test 的分數和猜對比例，加第四部分要的係數、重要度、訓練時間）：名稱對照、時段、結果表、要問組員的事 | `memory/projects/28-report-comparison.md` |

`README.md` 給組員看，只放四樣（使用者 2026-11-12）：流程（爬蟲 → 特徵 → 模型 → 上傳）、組員怎麼拿資料、特徵表的摘要和連結、檔案樹。其他細節寫在 `memory/reference/`，用組員看得懂的寫法，README 只放連結；特徵欄有增減或定義改了，改 `memory/reference/02-feature-table.md`。新增、搬動或刪除檔案時，改 `README.md` 的檔案樹；`memory/` 多了或少了檔案時，也改上面的表。`memory/` 裡的路徑都從 repo 根目錄算。

### memory/ 怎麼維護

- 整理原則在 `memory/README.md`（使用者 2026-11-16）：只有 `context/`（規則和環境）、`projects/`（每條工作線）、`reference/`（給組員查）三個資料夾，最上層只放 README。檔名 `NN-名字.md`，NN 是在那個資料夾建立的順序；新檔用下一個號碼，刪掉的號碼空著、不重新編號；自動研究的狀態檔用 `-state` 結尾，放在 `projects/`。搬動或刪除後，grep 舊路徑要找不到任何一行。
- 使用者做了決定，寫進對應的檔，標上日期（例如 2026-11-05）。
- `03-open-questions.md` 的問題有答案後，搬到對應的檔，再從清單拿掉。
- 這份 `CLAUDE.md` 只放索引和最重要的規則，細節寫在 `memory/`。

## 工作方式

- 回覆用繁體中文。
- 補程式前，先把要寫的東西和定義講清楚，等使用者確認後才實作。
- 要使用者做決定時，用選擇題問（AskUserQuestion），推薦的選項放第一個。每題自己講清楚，不用 i、E 這類代號；金融名詞（K棒、成交量、指數）先用白話解釋。
- 同一個資料夾可能有別的 session 在工作（例如 `notebooks/kaggle/`、`memory/projects/02-kaggle-models.md`）。commit 時只 `git add` 自己改的檔，不用 `git add -A`。
- 審查或測試有發現問題時，等結果全部出來再一起修。
- 只在 `claude/stock-market-challenger` commit 和 push。沒有使用者同意，不推其他分支、不開 PR。commit 不加 `Co-Authored-By`。
- `../ml-final-archive` 是舊分支的唯讀 worktree，只讀不改。
- 使用者希望新流程不要被舊研究牽著走，舊資料只在需要時查。
- 不要碰 `hw6-jiangjiangian`（無關的舊作業）。

## 寫作規則

給人看的文字（回覆、README、docstring、報告）都照 `.claude/output-styles/team-docs.md`。subagent 讀不到輸出風格，所以這裡放短版：

- 短句，先講結論。第一次出現的術語用幾個字解釋。
- 回覆的讀者是使用者本人，不重講他已經知道的背景。文件的讀者是組員。
- 文件的結構：一個 H1，H2 分段，H3 給每個項目；列表各項有自己的主題時寫成「標籤：說明」；路徑和指令用反引號。短的回覆不加標題。
- 不用「不是…而是…」、破折號、總結式結尾句、硬湊三點、「值得注意的是」這類填充語、emoji。粗體很少用。
- 寫之前先決定讀者和標題，寫完刪掉讀者不會發現少了的句子。

## 絕對不要

- 用 t 當天的價格、成交量、法人、技術指標或 `y` 當 t 的特徵。老師 global 的 `^TWII`、`^KS11`、`TX_OI` 只能用日期早於 t 的最後一列。唯一的例外：日韓 t 日開盤跳空 `kospi_open_gap`、`n225_open_gap`（使用者 2026-11-08）可以放在長表 t 那列給組員研究，不能進 `model_columns`；t 那列要等台北 08:25 的排程從 Yahoo 抓到才有值（使用者 2026-11-11），07 點多預測時是空白。
- 在台北 22:30 之後抓美股來做隔天的特徵。
- 隨機拆列做驗證（要按日期切）。
- 過了 t 當天的截止時間還上傳，或 POST 失敗後自動重試。
- 沒跟使用者確認舊系統的排程已經停了，就把 `submit.enabled` 改成 `true`。
- 把帳號密碼寫進程式、設定檔或 log。
- yfinance 請求間隔少於 2 秒。
