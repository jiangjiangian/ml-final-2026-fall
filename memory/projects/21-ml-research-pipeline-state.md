# 全新 ML 研究 pipeline 狀態（RP 01 起）

使用者 2026-11-23 交辦建立可循環、可審計的全新 ML 研究 pipeline，並要求用量達上限重設後可自動接續。每輪自動喚醒或續跑前先讀這份檔案。正式實驗結果、數據、限制與下一個單一假設寫進 `memory/projects/22-ml-research-pipeline.md`。

## 接手紀錄（2026-11-26）

- 2026-11-23～11-26 由 Antigravity（session `6ea1e04e-9ab8-4383-8c77-11f7f7ce8c83`）跑完 `RP 01～RP 28`，結果都在 `22-ml-research-pipeline.md`。11-26 13:00 起 Antigravity 額度用完（`INSUFFICIENT_G1_CREDITS_BALANCE`），停在 `RP 29` 推上 Kaggle 之前。
- 2026-11-26 使用者用 `/goal` 交給 Claude Code 接手。這份狀態檔原本還寫 `RP 28` Stage 4 `IN_PROGRESS`，實際上 `RP 28` 已驗證並記錄，`output/` 也已刪，所以檢查點改到 `RP 29`。
- `RP 29` notebook（`notebooks/kaggle/2026-11-23_v1_research-pipeline/rp-29-online-expert-hedge/notebook.ipynb`，11-26 08:52 由 `gen_rp29.py` 產生）Claude 已做靜態檢查：6 個 code cell 都能 `ast.parse`；pyflakes 只有一個沒用到的 `inst_net`；`chronological_audit` 讀的三個 key 都有寫；聚合器先算第 t 天權重再加入第 t 天分數，時點正確。
- 正式程式的基準：接手時 `run_daily.py`、`src/pipeline/step4_submit.py` 已有別的 session 留下、未 commit 的改動（上傳 note 加 `model_name`），`git diff` 的 sha256 是 `ae498d14…`。這個 session 不碰這兩個檔，之後報告寫「這個 session 沒有改正式程式」，不寫「diff 為空」。
- 不再在 Mac 跑 `pytest`：會跑模型測試，違反「不在本機跑」的規則，而且這條研究線不改 `src/`。本機只做靜態檢查和下載 CSV 的重算。

## 當前階段與檢查點

- `RP 29` 全部 `PASS`（2026-11-26）：smoke v1 74.16 秒、full v2 81.01 秒 `COMPLETE`，獨立重算誤差 `< 3.5e-14`，結果記在 `22-ml-research-pipeline.md`，`output/` 已刪。
- `RP 38`（依名次調整押法）2026-11-27 做完：三個代價上限都判 `unreachable`，P00 進 OUT 前 10 0.0125%，上限 0.045 選中的列 0.287%；照登記維持 c2v2d 25/25。結果在 `22` 的「`RP 38` 實驗結果」。
- 使用者 2026-11-28 凌晨的決定（選擇題）：押法層這條（UB 03 到 RP 38）結案。下一步沒選列出的三個（`RP 39` 法人層樣本外確認、停止 RP 寫總結、Kronos-small 當第四個成員），自己寫：「我要超多資料（至少百萬）做微調大模型！」Claude 先查資料來源、可以微調的模型和評估方法，寫成設計草稿，再用選擇題問使用者定案，事先登記後才實作。編號用 `RP 40`（`RP 39` 仍留給 FinMind 法人層，本機草稿資料夾已用這個號碼）。
- 使用者 2026-11-28 01:50 對 `RP 40` 設計草稿的回答（選擇題）：測試期從 2025-07-01 起（Kronos 權重上傳之後）；過關標準放寬 11-26 的累計閘門規則，只對 `RP 40` 用 N1 式（事先凍結的單一候選，乾淨測試期 `c2v2d + 新成員 − c2v2d` 單邊 p < 0.05，而且和「過去 L 天平均盤中報酬」的名次相關 < 0.8，就提議影子跑；閘門照算照寫、不擋）。資料範圍和模型交給 Claude 決定，但要先用 deep research 查公開資料集和微調的好方法（使用者：「守德老師說可以微調那些預訓練模型，我認為重點是資料要夠多且符合我們題目」）。使用者想把幾個模型都跑看看，瓶頸是 GPU；說還有另一個 Kaggle 帳號，也問 Colab 能不能用 CLI 讓 Claude 連。設計草稿在 scratchpad `bigft/design_draft.md`（反駁修過 15 處），研究完再定資料和模型、寫事先登記。
- 候選 `RP 39`（還沒登記）：FinMind 2006～2019 的法人層樣本外確認。`RP 37` 的登記原本把 `RP 38` 留給它，2026-11-27 改給依名次調整押法。設計草稿在本機 `notebooks/kaggle/2026-11-23_v1_research-pipeline/rp-39-inst-layer-oos-finmind-2006-2019/design_draft.md`（11-27 從 `rp-38-…` 改名）。
- 使用者 2026-11-27 對 `RP 38` smoke 前的回答（選擇題）：同意把去名的名次快照上傳成私人 Kaggle 資料集；未來的波動照歷史慢慢變平靜（GJR-GARCH 回落）當主要情境，「一直維持現在的大小」只報告（第一次問時使用者說看不懂，Claude 用白話重講後才選）；前 10 照登記，只排除每天都被強制的 18 隊。問之前已告訴使用者預期最可能維持 25/25。
- 使用者 2026-11-27 看完 `RP 37` 後的決定（選擇題，四題都選推薦）：12-06 照兩條觸發規則（正式期累計 `c2v2d − rank_ensemble` 或 `c2v2d − c2` 低於 −2.33·σ·√天數才用選擇題提議換，否則維持）；接受 `RP 37` 讀 `116e5bd` 的例外；下一步做依名次調整押法；正式期的結束日由 Claude 從 Mac 登入讀一次 `/api/state`（只讀）。 2026-12-08 補算 12-06 的規則：兩條都沒成立（結論是維持 `c2v2d`）；使用者看過數字後仍決定換成 `c2`（組員 11-15 的提議），12-08 07:10 起生效，紀錄在 `22-ml-research-pipeline.md` 的「12-06 的檢討和換成 `c2`」。
- 使用者 2026-11-27 的決定（選擇題，看完網路研究 `memory/projects/23-recent-prediction-research.md` 之後）：下一步做「c2v2d 風格歸因」（沒選：照原計畫做法人層確認、依名次調整押法、Kronos-small 當第四個成員）。
- 使用者 2026-11-27 的決定（選擇題）：路線圖做完後，下一步做「樣本外確認法人層」（沒選：停止 RP 寫總結、兩個都做）；`RP 36` 的 collection 由 Claude 開新的 Safari 視窗加；11-24 08:18 從 Mac 送出的全部猜漲上傳（蓋掉 oop 07:29 的 `c2v2d`）補進 repo：`upload_log.jsonl` 和 `run_2026-11-24.log` 照時間插入那幾行，加上 `submission_2026-11-24_all1.csv` 和網站原本那份的備份。路線圖到 `RP 36` 結束，之後用選擇題問使用者（沒選過的方案：FinMind 2005～2019 法人資料的樣本外確認，或停止 RP 寫總結），不要自己加 `RP 37`。
- 使用者 2026-11-26 對 `RP 31` 起的決定（選擇題）：照 Antigravity 的路線圖探索新架構（PCA 殘差、低秩 VAR、HMM／卡爾曼、路徑簽名、小型深度學習、決策導向學習），仍用看過的 `WF_Test`，結果只當探索。每個新候選加進 `RP 30` 的 93 個候選池，累計 `SPA_c`（區塊長 20）`< 0.05` 才算過。沒選的方案：用 FinMind 2005～2019 法人資料做法人層的樣本外確認（已查證可行：`TaiwanStockInstitutionalInvestorsBuySell` 2005-01-01 起、免費版每小時 300～600 次；自營商 2014-12-01 前是合併的 `Dealer`），以及停止 RP 寫總結。
- Collection：使用者 2026-11-26 要 Claude 用 Safari 建 `ML 2026 Fall｜17 全新研究管線（RP）`，加入 `RP 01～30` 共 31 本（含沒有輸出的 `rp-05-institutional-flow-and-state-shrinkage-c2v2d`）。
- Git：使用者 2026-11-26 同意 commit 並 push 研究檔。`notebooks/kaggle/` 照 `notebooks/README.md` 只在本機，不進 Git；只 commit `memory/projects/20～22`、`CLAUDE.md` 的索引列、`README.md` 檔案樹的兩處。本機落後遠端 40 個 commit，而且 `README.md`、`run_daily.py`、`data/submission/upload_log.jsonl`、`run_2026-11-24.log` 兩邊都有改，所以在暫存 worktree 從遠端最新版 commit 再 push，主工作樹不動。之後在主工作樹 pull 時，這三個 memory 檔會以「未追蹤檔會被覆蓋」擋下，內容和遠端一樣，先移開再 pull。
- N1 核對（2026-11-26）：遠端 `6feb1dd` 就是 N1 影子跑的 commit；`RP 01` 查到「本機沒有 N1」是因為本機 checkout 停在 `f02b89d`，落後遠端 40 個 commit。
- Kaggle 途徑：claude.ai Kaggle 連接器回 `Unauthenticated`，`authorize` 300 秒沒回應。使用者 2026-11-26 決定這次接手改用 Kaggle 官方 CLI（`.venv/bin/kaggle`，帳號 `modelnovice`），走 repo 原本的 `notebooks/kaggle/push_all.sh --dir 2026-11-23_v1_research-pipeline --only <slug> [--smoke]`。這是交接規則「MCP 不能用就停」的例外，只限這次接手。
- 下一輪：使用者 2026-11-26 決定 `RP 30` 先做資料窺探校正，Antigravity 的 `RP 30～35` 路線圖（PCA 殘差、低秩 VAR、HMM、路徑簽名、小型深度學習、決策導向學習）往後排，編號順延。
- Kaggle Collection：`ML 2026 Fall｜17 全新研究管線（RP）`（id 19687957，2026-11-26 Claude 用 Safari 視窗 25140 建立）。`RP 01～38` 加上沒輸出的 RP 05 舊版共 39 本，都用抽屜檢查確認在裡面（第一輪有 RP 01、12、13、17 沒加成功，重加後確認；RP 36～38 在 2026-11-27 用 Safari 視窗 84 加入）。之後每本跑完就加。
- Kaggle slug 和資料夾名不同的四本：`rp-05-inst-flow-and-state-calibration-c2v2d`、`rp-07-rich-online-adapter-and-bounce-soft-tail`、`rp-11-inst-reg-and-smooth-ov-stress`、`rp-22-trdl-asymmetric-weights-and-gap-ema`（Kaggle 用標題產生 slug）。另有一本沒有輸出的 `rp-05-institutional-flow-and-state-shrinkage-c2v2d`。

`RP 43`（動態每檔與大盤融合 `C2V2D + Walk-Forward TSFM`，`m = 3`，`ML 2026 Fall｜17 全新研究管線（RP）` collection ID `19687957`，`2026-12-01` 啟動）：

| Stage | 內容 | 狀態 | 備註 |
|---|---|---|---|
| Stage 1 Scope & Tooling Gate | `ml-research-lead` 範圍與工具檢查 | `PASS` | 核准動態 `k_t in {0..50}` `m = 3` 主家族（`H1_POSTERIOR_NOM_WF`、`H2_POSTERIOR_ALL_WF`、`H3_CONVICTION_K_NOM_WF`）；`kaggle` MCP 查表與下載搭配授權 `.venv/bin/kaggle kernels push`（`modelnovice`）；不動正式線與 `twfm_frozen_41` |
| Stage 2 Audit & Preregistration | `literature-and-data-researcher` 與 `memory-and-docs-maintainer` | `PASS` | 已於 `memory/projects/22-ml-research-pipeline.md` 完成事先登記（2026-12-01）並於 2026-12-02 依 `origin` `32ee83a0` 將執行基準順延至最新已評分交易日 `2026-12-01`（`shadow_scores.csv` 與 `2026-12.csv.gz` 已評分、`site_scores.csv` 因 `12-01` 晚間 `ConnectionError` 停在 `2026-11-30`、`F = 2026-12-01` 觸發 12 月 walk-forward 重訓）；顯式納入 4 個大盤訊號與 `< F` 收縮規則 |
| Stage 3 Package & Smoke Run | `rp-43-pkg-bundle`、`rp-43s`、`rp-43a`、`rp-43b`、`rp-43c`、`rp-43d` | `PASS` | 6 本 smoke kernel 於 `153853aa`（`2026-11-30`）全數 `COMPLETE`（`rp-43-pkg-bundle` v2、`rp-43s` v3 `7/7`、`rp-43a` v4 `1,391.1s`、`rp-43b` v1 `207.4s` T4、`rp-43c` v1 `256.3s`、`rp-43d` v5 `57.4s`）；已於本機恢復 `TW_RUN_MODE="full"`，Stage 4 full 依 `32ee83a0`（`2026-12-01`）執行 |
| Stage 4 Kaggle Full Run | `rp-43a`、`rp-43b`、`rp-43c`、`rp-43d` | `PASS` | 2026-12-03 Claude 接手：兩輪獨立審查（27 項、10 項）後改回登記寫法；`rp-43c` v4（凍結 sha256 `6a485461…`，`g_OOF = 0.5`，PBO 0.80）；`rp-43d` 演練 v6、正式 v7（134.8 秒，測試期讀一次，`errors` 空） |
| Stage 5 Independent Verification | 兩個獨立 agent 重算與稽核 | `PASS` | 重算和 notebook 差在 `1e-15` 內；A 組、B 組結論相同；沒有偷看當天資料的跡象；正式程式雜湊不變 |
| Stage 6 Memory & Docs Update | 記錄結果與清暫存 | `PASS` | 結果寫進 `22`（「RP 43 結果」）；補登記 commit `6e3428b`；`output/` 已移出 repo；RP 41、43 共 28 本已加進 collection ｜17 |
| Stage 7 Shadow Readiness Decision | 影子跑準備度建議與結論 | `SHADOW_RUNNING` | A 組 `PASS_SHADOW_ELIGIBLE`（`H3`，Holm p 0.042，累計 `SPA_c` p 0.151）；B 組（使用者 2026-12-03 補登記的純大模型絕對分數）`B_PASS`；要不要換每天上傳的模型等使用者決定 使用者 2026-12-03 晚上看完大模型方法總表後決定：先影子跑（每天算、不上傳），之後再由他說換不換上傳；交哪一個版本還沒選。Claude 提議三個不含 Moirai 的版本一起影子跑（`TSFM_ONLY_NOM_WF_25`、`TSFM_ONLY_POSTERIOR_NOM_WF`、`H3_CONVICTION_K_NOM_WF`），使用者 2026-12-03 晚上確認：三個一起影子跑，同時準備 oop 上的版本（動正式流程的檔案前再問他）。設計在 `22-ml-research-pipeline.md` 的「大模型影子跑的設計」。2026-12-04：`rp-43e`（重存 12 月的頭）`PASS_EXACT`；`rp-43f`（一天的影子跑）在 CPU fp32 路徑驗收通過（12-01 三欄 150/150），GPU 路徑沒跑過。每個交易日早上由 Claude 的 session 排程跑 `rp-43-tools/run_rp43f_daily.sh`，結果在 `data/submission/tsfm/`，不上傳；12-02、12-03 是事後補算。2026-12-04：使用者選「併進 `run_daily.py`」，看過設計後回「照這個做」。當晚 oop 版實作完、審查過，`37b0a73` 推上去（`daily_model.tsfm.enabled: false`）；排程資料夾的 `.venv-tsfm` 和 stage 裝好，試跑 12-04 三欄和 Kaggle 150/150 相同。紀錄在 `22-ml-research-pipeline.md` 的「大模型影子跑併進學校主機排程」兩節。下一步：12-05 09:00 後在排程資料夾跑 `--verify-stage`，通過就推開關（只改一行）；12-07 07:25 是 oop 的第一份；Mac 的 Kaggle 工作那天起只比對 5 個交易日。要不要換每天上傳的模型仍等使用者決定。 |

`RP 41`（`ML 2026 Fall｜17 全新研究管線（RP）`，collection ID `19687957`，`2026-12-01` 完成）：

- 推送方式例外（2026-11-30 使用者授權）：因 `modelnovice/rp-41-pkg-1` 遠端 JSON 損毀且 `kaggle.save_notebook` 內嵌文字易出現轉錄截斷，改用乾淨 slug `rp-41-pkg-v2-{1..5}`，並以官方 `.venv/bin/kaggle kernels push -p <dir>`（帳號 `modelnovice`）上傳本機 `.ipynb` 與 `kernel-metadata.json`；狀態檢查、輪詢、輸出清單與下載仍使用內建 `kaggle` MCP。

| Stage / Wave | 內容 | 狀態 | 備註 |
|---|---|---|---|
| Stage 3b 套件與 Smoke | `rp-41-pkg-v2-{1..5}`、`41s`、`41s2`、`41a～41g` | `PASS` | `rp-41-pkg-v2-{1..5}` v2 `COMPLETE`；`41s` v5（CPU full，453.6 秒）：`357/0/7` 測試全過，`a2b_weights=910b4d31`，`a2b_test_start=2025-09-03`；`41s2` v1（T4 full，125.3 秒）`COMPLETE`；CPU smoke `41a～41f` v3 與 `41g` v4（153.3 秒）全數 `COMPLETE` |
| Code Freeze | `twfm_frozen_41`（60 檔） | `PASS` | `PKG_SHA` 為 `2032b27022eb416c8f9e10c3edc58c0eade922ff0054544ce21aa8ee8bf491f5`（`<sha12>` 為 `2032b27022eb`）；13 本 full notebook 皆以 `--frozen 2032b27022eb` 重新產生並通過靜態檢查 |
| Stage 4 Wave F1（CPU） | `41a`、`41c1`、`41c2` | `PASS` | `41a` v2（`rp-41a-market-ext-and-index-zero-shot`，535.8 秒）：`run_mode="full"`，`s3.scan_bad=[]`，`twii_check` 通過（`max_rel=0.0`），`method_b` 得 `rv20_p70=0.00884114`、`sox_abs_p90=0.03016093`，`m_cov` 完成，`ZS_KRONOS_IDX` 通過（`val=241`、`test=340`，`zs_kronos_idx_test.parquet` sha256 `0a283435...`），`baseline_check.json` 記錄 `MOM12_1` `abs_diff=4.556e-8`（小於事先登記容許值 `5e-6`，僅作 D3 備查）；`41c1` v2（`rp-41c1-moirai-cache-early`，14,396.2 秒）：`n_rows=1,229,171`、2 個 shard、`s3.scan_bad=[]`；`41c2` v2（`rp-41c2-moirai-cache-late`，18,725.1 秒）：`n_rows=1,405,290`、4 個 shard、`s3.scan_bad=[]`；兩者合計 `1,229,171 + 1,405,290 = 2,634,461` 列，完整 `cells_sha256` 為 `3742ffb442b14510...` |
| Stage 4 Wave F2（2x T4 + CPU） | `41b`（T4）、`41d`（T4）、`41c`（CPU） | `PASS` | `41b` v2（T4，2,733.3 秒）：`w50=1`、`epochs={z:1, r:0}`、`z_w1` 驗證期 RankIC `0.118793`、`r_huber=1.228323`，S0 `precision`、`cache_vs_direct`、`zs_kronos` 通過、`s3.scan_bad=[]`；`41d` v3（T4，3,402.7 秒）：`a2b_weights=910b4d31`、`a2b_test_start=2025-09-03`、`w50=1`、`epochs={z:1, r:0}`、`z_w1` `0.113529`、`z_w3` `0.114589`、`r_huber=1.232500`、`w1_refit=done`、`zs_tfm` 與 `zs_tfm_x` 完成，S0 與 `s3.scan_bad=[]` 通過（註：v2 在第 13 格因 `collate_t` CPU/CUDA 裝置不符失敗，已於 `gen_rp41d.py` 補 `.to(DEV)` 並以 `--frozen 2032b27022eb` 重產，未改 `twfm_frozen_41`）；`41c` v2（CPU，1,393.6 秒）：`w50=1`、`epochs={z:0, r:1}`、S0 與 `s3.scan_bad=[]` 通過 |
| Stage 4 Wave F3（2x T4） | `41e`、`41d_lora`、`41c_ft` | `PASS` | `41e` v2（T4，3,196.8 秒）`COMPLETE`：`w50=1`、`epochs={z:0, r:0}`、`z_w1` `0.118521`、`z_w3` `0.119376`、`ft_status=done`（`epoch_ft=0`、`val_ic_ft=0.119350`）、`variant=frozen`、`s3.scan_bad=[]`（事前同於 `gen_rp41e.py` 修補 `collate_t` `.to(DEV)` 與 `amp=AMP`）；`41c_ft` v2（T4，5,498.0 秒）`COMPLETE`：`status="done"`、`w50=1`、`epoch=0`、`val_rank_ic=0.117177`、`max_stocks_per_day=481`、`amp=true`、`s3.scan_bad=[]`、`7/7` manifest 雜湊相符；`41d_lora` v3（T4，11,833.5 秒）`COMPLETE`：`status="done"`、`w50=1`、`epoch=1`、`val.best_score=0.116362`、`clean_start="2025-09-03"`、`max_stocks_per_day=128`、`lora_targets=["ff0","ff1","out","qkv_proj"]`、`s3.scan_bad=[]`、`7/7` manifest 雜湊相符；本週 GPU 配額已用 `47,902.8s / 108,000s`（約剩 `16.69` 小時，預計 `2026-12-05` 重設） |
| Stage 4 Wave F4（CPU） | `41f`（OOF 集成與凍結） | `PASS` | `41f` v4（`rp-41f-ensemble-oof-and-freeze`，CPU，1,080.2 秒）`COMPLETE`：`freeze.json`（`62,676` B）sha256 為 `974a2f81f42e7816425cc7f34cab98c31fd24514af619235302e4a68dc1c09e2`、`13/13` manifest 雜湊相符、`s3.scan_bad=[]`、`MAIN10` 皆為 `done`（`not_run={}`）；`A1`/`A2a`/`A3` 選 `frozen`、`A2b` 選 `ft`（`tau=-0.0005`）；`A4` 成員 `[A1,A2a,A2b,A3]`（`start=2025-09-03`、`294` 天、`method_25=EW`、`method_tau=A`、`tau=0.0`、`k_bar=16`、`cscv_pbo=0.4714`）、`A4_NOM` `[A1,A2b,A3]`、`d1_val` 8 組探針全過、`d3_val` 為 `沒跑（因子和 40c 對不上）` |
| Stage 4 Wave F5（CPU） | `41g`（`2025-07-01..2026-11-20` 測試期一次讀） | `PASS` | `41g` v5（`rp-41g-test-period-once`，CPU，663.8 秒）`COMPLETE`：`8/8` manifest 檔下載驗畢；`MAIN10` `0/10` 過 Holm（`A3_25Z` `p=0.094887`、`p_holm=0.948872`；`A2b_TAU` `+0.000403`、`t=+0.9465`）；`maxt` `0/10` 拒絕（`p_adj=0.3393`）；`gate_rp41.json` `p_consistent=0.1833`（`K=126`、`stepm_superior=[]`，312 天對 266 天共同窗差已驗畢）；`D1` WF `11/11` `done`、`probe_passed=true`；`ZS_KRONOS_IDX` 命中率 `50.59%`（`< 58.5%`）；不進影子跑，維持 `c2v2d` |
| Stage 5 獨立驗證 | `independent-verifier` 稽核（`verifier_rp41`） | `PASS` | `C2V2D` 對 `daily_rp36.csv` 誤差 `1.006e-16`；`compare_rp41.csv`、`holm_rp41.csv`、`maxt_rp41.json`、`decomp_rp41.csv`、`wf_rp41.csv` 獨立重算誤差皆 `< 2e-14`；`266d` 共同窗最大 `t_iid=+1.4353`；S3 與無禁用欄稽核全過；`.venv/bin/python -m pytest tests/` `608/608` 通過（僅 10 個 macOS `@rpath/libomp.dylib` 錯誤）；`git diff run_daily.py src/pipeline/step4_submit.py` sha256 維持 `ae498d1460080d49646de294ce5d575514aff6fd6a4d65370de27abc9f66d58d` |
| Stage 6 記憶更新與清理 | `22` 報告、索引、Collection 與 `output/` 清除 | `PASS` | 結果、2026-11-30 CLI 推送例外、已知限制與下一步已寫入 `22-ml-research-pipeline.md`；`CLAUDE.md` 與 `README.md` 已更新至 `24-tsfm-transfer-learning-research` 且零過時路徑；本機 `notebooks/kaggle/**/output/` 暫存已刪除；Collection `19687957` 因內建 `kaggle` MCP 無 Collection API，RP 41 各本抽屜納入狀態記為 `pending` 待瀏覽器視窗確認 |

`RP 40`（微調 Kronos 當 c2v2d 的第四成員；研究結論和登記在 `22` 最後兩節，2026-11-28）：

| Stage | 內容 | 狀態 | 備註 |
|---|---|---|---|
| 套件 | `src/twfm/`（commit `22b9abd`） | `PASS` | workflow 寫、11 個審查發現修 10 個（出場遇漲跌停的遮罩延後，README 有寫）；加 A100 用的 bf16 |
| 全量前審查 | workflow（10 個 agent）和修正 workflow（11 個 agent） | 修完，重跑 smoke 中 | 2026-11-28：44 項 41 項成立（1 項 blocker：40f 在 FT 等於 LP 時會除以 0）。40b～40f 和 Colab 腳本都改了，每組另外核對；會影響判讀的寫在 `22` 的「全量前的審查和補登記」。40b～40f 的 smoke 要照順序重跑：40b v5、40c v2 `PASS`，40d 跑中 |
| RP 40s smoke | `modelnovice/rp-40s-twfm-pipeline-smoke` | `PASS` | v1（smoke）100 秒：150 個測試全過，端到端都 `done`；v2 速度實測 1,207 秒，T4 凍結主幹 678 視窗／秒（一個 epoch 1.0 小時），結果在 `22` 的「`RP 40s` 結果」 |
| 登記 | `22` 的「`RP 40` 事先登記」 | `PASS` | 使用者 01:50 的四個回答加 Claude 定的資料和模型；真資料訓練前 commit |
| RP 40a 下載 | `modelnovice/rp-40a-finmind-tpex-prices-and-chip` | full `PASS` | smoke v1 `PASS`；full v2（CPU）11-28 16:50 結束，11.4 小時：上櫃 898 檔都有價格（371 萬列，2002-06-03～2026-11-27，失敗 0），法人 339 萬列、融資 471 萬列；籌碼照進前 500 的年數排序抓到 1,043／1,533 檔時間到，進前 500 的股票年份 92.5% 有法人（門檻 70%），`ready` |
| RP 40b 面板 | `modelnovice/rp-40b-twfm-panel-and-audit` | full v6 `PASS`：`ready`、錨點過，S0 名次中位數 1.0（p05 0.99998），訓練視窗 2,427,993 個，50 檔覆蓋率驗證期 99.99%、測試期 99.94%（只有 2327 在測試期低於 98%），之後才下市的股票年份 920 個（40d～40f 的 smoke 也讀到 v6，smoke 只取 2021-06 以後前 100 檔，照樣能跑；Colab smoke 用 Kaggle 40e smoke 讀到的那一版） | 官方每季檔放私人資料集 `rp40-official-quarter-files`；smoke v3 錨點過（參考價改用交易所的除權息表）；v4（smoke）加第 11 節「50 檔在股票池的比例」，只記錄不擋。40a 跑完就推 full，先看這節再推 40c full |
| RP 40c LP | `modelnovice/rp-40c-kronos-linear-probe-validation` | full v3 `COMPLETE`（11-28 21:03～23:54，2.8 小時）：驗證期 RankIC L64 0.1193（t_nw 11.8，241 天）、L128 0.1206，`best_L = 64`；REV1 0.056、MOM12_1 −0.009；S1 只看頭：IC 贏兩個因子、增量 +0.000079（t_nw 1.33）沒到 0.00009，`all_three` false。照登記由 40d 挑出的變體決定 S1 | smoke v1 37 秒：`head` 1 epoch、IC 表、`best_L`、第四成員、S1 判讀都有輸出，重算的 c2v2d 和 UB 01 每格一樣。full 約 4.5～9 小時（L 64、128 各 2 個 epoch） |
| RP 40d 變體 | `modelnovice/rp-40d-kronos-last2-and-lora-validation` | full v3 `COMPLETE`（11-29 03:39）：`last_k`、`lora` 最好的點都在只訓練頭的 epoch 0（RankIC 0.1194），`choice` 是 `head`；增量 +0.000079 沒到 0.00009，`s1.verdict = stop_at_validation`。RP 40 照登記結束，不跑 40e full、40f | smoke v1 70 秒。v2 在 full 時 assert `best_L == L`；40c full 如果比 v2 先跑完，v2 會找不到 `lp_L32`，那時改用 40c 選的 L 重產 smoke。產生時要給 40c 選的 L：`python3 bigft_tools/gen_rp40d.py <L>`。`find("report.json", "rp40c/report.json")` 修過（40c 的輸出有兩個 `report.json`） |
| RP 40e 重訓 | `modelnovice/rp-40e-kronos-final-refit-hidden-test` | 不跑：RP 40 的 S1 沒過（11-29）。Kaggle smoke v3 在 02:26 跑完，已不需要；`colab_rp40e.sh` 改給 RP 41 的 Colab 工作用 | twfm 加 `final_fit`、`score_test`、`stop_after`（`22` 的「`RP 40c`～`40e` smoke」）；smoke v1 203 秒：151 個測試全過，十個工作都 `done`，測試期檔只有分數欄。Kaggle 跑 `FT_s0,LP,FT_SMALL,PATCH_val,PATCH_final`，Colab 跑 `SC_val_2e-4,SC_val_1e-3,SC_final,FT_s1,FT_s2`（`bigft_tools/out/rp40e_colab.py`）。Colab 的步驟：`colab_rp40e.sh prep <40b twfm_data> <40c> <40d> <rp40b_report.json>`、`start <s> A100 full`、背景跑 `watch <s> <out> 20`（每做完一個工作就下載，全部驗過才 `colab stop`）。A100 full 先不要照這樣跑：見下一列「Colab 閒置測試」。Kaggle 的 40e 有工作沒跑完時，補跑送 Colab，不在 Kaggle 推新版本（新版本的輸出會蓋掉 FT_s0） |
| Colab 閒置測試 | `bigft_tools/colab_idle2.sh`、log 在 `bigft_tools/out/idle2_*.log` | 結論：GPU 的 VM 要一直有連線連著 kernel（排隊的 exec 也算），斷線約 20 分鐘就被收走；kernel 在執行或 GPU 滿載都不夠 | C 在 18:23 被收走（82 分鐘），GPU 滿載沒有用。B（CPU）撐過整段 175 分鐘，19:28 看到 `ALL_DONE` 後停掉。差別是 kernel 有沒有在執行：A、C 和第一次都是 `launch` 後 kernel 閒著，程式在背景跑。18:31 開 `rp40idleBg`（T4、kernel 一直執行、150 分鐘）確認 GPU 的 VM 也一樣；18:32 開 `rp40idleK`（CPU、kernel 一直執行、150 分鐘），18:37 砍掉 Mac 這邊的 `colab exec`，18:41 用 `colab download` 拿到第 9 行心跳：Mac 斷線後 kernel 照樣執行，kernel 執行中檔案 API 也能下載。K 撐過 150 分鐘的話，只要 kernel 在執行就夠，不用一直連著；Bg（T4、kernel 一直執行）撐過 98 分鐘，已經超過 C 被收走的 82 分鐘；20:11（第 100 分鐘）砍掉 Bg 的 Mac 端 exec，Bg 在 20:33 左右被收走（斷線後約 22 分鐘）。所以 GPU 的 VM 看的是有沒有連線連著 kernel，kernel 在執行不夠（CPU 的 K 在第 5 分鐘斷線後照樣撐過整段 150 分鐘，21:04 停掉，CPU 比較寬）。A、C、第一次都是每 20 分鐘才 exec 一次，剛好卡在約 20 分鐘的門檻，所以撐的時間從 22 到 120 分鐘不等。20:4x 開測試 R（`bigft_tools/colab_idle3.sh`，T4、60 分鐘）：kernel 前景跑心跳，第 5 分鐘砍掉 Mac 端 exec，馬上送一個只印一行的 exec 排在後面，看排隊的 exec 算不算連著：算。R 在 20:46 砍掉 Mac 端 exec、馬上送排隊的 exec，之後撐過 57 分鐘到心跳跑完（21:44 看到 `ALL_DONE`），排隊的 exec 在心跳結束後才執行（印出 `@rp attach ran`），VM 已停。所以 watch 要一直留一條連線：supervisor 的 exec 斷了就送排隊的 exec（不做事），在約 20 分鐘的門檻內接上；21:0x 停掉第二輪 workflow、加這一步（`RP_KEEPER=attach`，supervisor 跑完後改每 4 分鐘送一次短的 exec）後從快取接續（`wterger9a`）。CLI 0.8.0 的 exec 逾時或收到 SIGINT 只關連線、不中斷 kernel；kernel 在執行時再送的 exec 會排隊，所以前景模式下啟動後不能再用 exec。第一輪 workflow（`w113af7fj`，19:3x 完成）：20 個假 colab 情境都過，但核對判定不能上 smoke，兩個阻擋：用舊名字 `stop` 停不到接續的 VM、`colab new` 等待中下的 `stop` 會被忽略；另外 `last.pt` 可能 300～400 MB，每次輪詢整檔 base64 下載太重。19:4x 開第二輪 workflow（`w1zvmv603`）：VM 上的 supervisor 寫 `xfer/status.json`、把 checkpoint 和輸出切成 64 MiB 分段，Mac 只用 `colab ls`、`colab download`；預設在 kernel 前景跑（`RP_FG=1`）；修兩個阻擋；接續時 `TW_DEADLINE_H` 用剩下的時數；`colab usage` 的餘額不夠就不開、跑到低於 15 單元就停。`rp40e_colab.py` 不改（它的 sha 是登記的一部分）；也一樣的話，`colab_rp40e.sh start` 改成用 `colab exec --timeout 0` 在 kernel 前景跑 `launch.py`，checkpoint 和接續照樣留著。第一次（`rp40idle`，T4，背景心跳、每 20 分鐘 `colab exec`）：VM 在建立後約 2 小時被收走，剛好是權杖（`runtimeProxyInfo.token`，每 1 小時過期）第二次過期後幾秒。A（同上，再加每 2 分鐘 `colab ls`，CLI 會順便換新權杖）：16:31 開，16:53 就被收走（21.6 分鐘，GPU 閒著），我們這邊沒送停止。Colab 一次只給一台 GPU，所以 B（kernel 前景一直 busy）改用 CPU 的 VM，16:32 起 175 分鐘；C（同 A，但背景讓 GPU 一直做矩陣乘法，使用率 100%）17:01 起 175 分鐘，約 19:56 結束。VM 隨時可能被收走，所以不管 C 結果如何都改 `colab_rp40e.sh`：輪詢時拉進行中工作的 `last.pt`、等待時每 2 分鐘 `colab ls`、VM 不見時開 `<名字>_r<k>` 把做完的工作和 checkpoint 傳上去接續（最多 3 次；舊 VM 還在伺服器清單上就不開第二台）。17:10 用 workflow 實作、三方向審查、修正（只用假的 colab 測）；過了再用 Colab T4 smoke 加一次手動停 VM 測接續 |
| RP 41 規劃和實作 | 登記 `32f530d`（`22` 的「`RP 41` 事先登記」，`scratchpad/rp41_plan.md` 同內容）；探針 `modelnovice/rp-41s-tsfm-backbones-smoke` v2（產生器 `bigft_tools/gen_rp41s_probe.py`，事實整理在 `scratchpad/rp41_impl/probe_facts.md`） | 11-29 10:48 探針 v2 跑完（CPU 382 秒）：TimesFM `910b4d31` 用合併前的程式和新程式加 qkv 串接載入器跑 1,000 個視窗，每天 Spearman 中位數 1.0、相對差 6.7e-8，A2b 用 `910b4d31`、起點 2025-09-03；Moirai 用 `--no-deps` 裝 `uni2ts` 再補 `lightning`、`gluonts`、`jaxtyping` 就能 import 和前向（輸出 9 個分位數），torch、numpy 沒變，`uni2ts` 程式碼是 Apache-2.0；TTM 分支 `180-60-ft-l1-r2.1`（`fa4e7dde`，權重和 01-31 一樣）一次裝好，前向要給 `freq_token`（日頻 8）。Kaggle GPU 這週用了 05:46／30 小時（11-29 10:50 設定頁），推測 12-05 重設。第一波實作 workflow `wnf3bgkvb`（介面規格、`official_score`、`baselines`、`embed_cache`、losses 和市場擴充欄、Kronos 零樣本、`gen_rp41a`、`gen_rp41b`）11-29 10:40 起跑 | 使用者 11-28 21:45 貼上四個 approach 加集成的 prompt，要丟掉舊模型、用新方法。final.pdf（台大林軒田 ML 2026 Fall，11-28 讀）：報告 1440 分要比較至少四個 approach（準確度、兩階段穩定度、效率、擴展性、可解釋性），最多 7 頁，12-30 交。使用者的選擇題回答（22:50）：Colab 也要用、靈活排；測試期贏 c2v2d 就影子跑（方向或選股的來源只報告）；Moirai 2.0 和 TimesFM 2.5 都微調。要在 40f full 讀測試期之前登記好，可學的部分（OOF 權重、τ、閘門）只用 2025-06-30 以前的資料。Colab 可用 `--gpu T4/L4/G4/H100/A100`、`--tpu V5E1/V6E1`；開著 T4 時要 V6E1 逾時，沒結論，兩台都停了，餘額 144.33 |
| RP 40f 測試期 | `modelnovice/rp-40f-kronos-test-period-once`（CPU） | 不跑：RP 40 的 S1 沒過，測試期留給 RP 41 的 `41g` 讀一次 | smoke v2 274 秒（讀 40e smoke 的預測）：錨點對 RP 36、UB 01 都 < 1e-15，N1 重算 100% 一樣，`X4_PLACEBO` 重播和 `s41` 每天名次相關 0.9999。full 前要先把 Colab 的輸出包成私人資料集，`python3 gen_rp40f.py --colab-dataset <owner/slug>` 重產（Colab 的 `report.json` 改名 `report_colab.json`，免得和 Kaggle 那份撞） |
| 算力 | Kaggle 設定頁（Safari 視窗 84，2026-11-28 10:30） | | Kaggle GPU 這週用了 0.03 小時（上限 30）；40c、40d full 合計約 17 小時放 Kaggle，40e 的 `SC` 和種子 1、2 放 Colab A100（標準版，不開高 RAM） |

產生器在 scratchpad 的 `bigft_tools/`（`nbkit.py`、`gen_rp40a.py`～`gen_rp40f.py`），本機備份在 `notebooks/kaggle/2026-11-23_v1_research-pipeline/rp-40-tools/`（不進 Git）。40b～40d 的 twfm 釘在 `bigft_tools/twfm_frozen_40cd/`（sha `f2f7dca4a0af`，產生器裡有 assert），40e 用 wt-rp 的新版。

`RP 38`（`modelnovice/rp-38-rank-chasing-bet-layer`，依名次調整押法，只做決策模擬；登記在 `22` 最後一節）：

| Stage | 角色 | 狀態 | 備註 |
|---|---|---|---|
| Stage 1 Scope & Tooling Gate | `ml-research-lead` | `PASS` | 2026-11-27 使用者選的；Kaggle CLI 照舊；不加候選、不跑 `SPA_c` |
| Stage 2 Audit & Preregistration | `literature-and-data-researcher` | `PASS` | 三個審查（草案過時、對手模型、剩餘天數和上線）加一個評審；Claude 重算起點；使用者回答三題後登記，smoke 前單獨 commit |
| Stage 3 Kaggle Smoke Run | `kaggle-experiment-runner` | `PASS` | 去名資料集 `ml-final-phase2-board-anon-1127`（私人）建好；smoke v1 40 秒、檢查都過；日曆改成 12-25 休市（`22` 的「smoke 後的更正」，`b320028`）；smoke v2 26 秒 |
| Stage 4 Kaggle Full Run | `kaggle-experiment-runner` | `PASS` | full v3 1,017.86 秒 `complete`；三個上限都 `unreachable` |
| Stage 5 Independent Verification | `independent-verifier` | `PASS` | `verify_rp38_claude.py` 217 項 ALL PASS（REML 的容許值改過，notebook 沒動） |
| Stage 6 Memory & Collection | `memory-and-docs-maintainer` | `PASS` | 結果寫進 `22`（三個 agent 從數字、登記、寫作檢查過）；collection ｜17 已加（抽屜檢查確認）；三個上限判讀相同，不用使用者挑 |

`RP 37`（`modelnovice/rp-37-c2v2d-style-attribution`，c2v2d 分數的風格歸因，只診斷；登記在 `22` 最後一節）：

| Stage | 角色 | 狀態 | 備註 |
|---|---|---|---|
| Stage 1 Scope & Tooling Gate | `ml-research-lead` | `PASS` | 2026-11-27 使用者看完網路研究（`23`）選的；Kaggle CLI 照舊；不加候選、不跑 `SPA_c` |
| Stage 2 Audit & Preregistration | `literature-and-data-researcher` | `PASS` | 三個設計者（計量歸因、決策規則、資料和時點）加一個評審；登記在 smoke 前單獨 commit；正式期讀 `116e5bd` 是評審決定的例外，使用者可以否決 |
| Stage 3 Kaggle Smoke Run | `kaggle-experiment-runner` | `PASS` | v1 97.1 秒全過；審查確認 1 個小問題（核對腳本），smoke 前修好 |
| Stage 4 Kaggle Full Run | `kaggle-experiment-runner` | `PASS` | v2 111.92 秒；smoke 之後 notebook 沒改 |
| Stage 5 Independent Verification | `independent-verifier` | `PASS` | ALL PASS（核對腳本改成 round_trip 讀檔後）；正式程式雜湊不變 |
| Stage 6 Memory & Collection | `memory-and-docs-maintainer` | `PASS` | 結果寫進 `22`；`daily_rp37.csv` sha256 `94cb414444a71639`；collection ｜17 已加；`05-daily-model.md` 補分數來源 |

`RP 36` 各 Stage 都 `PASS`（smoke v1、full v2 345.51 秒；閘門 p = 0.0943，沒過；`daily_rp36.csv` sha256 `e2efb571653afbd7`；collection ｜17 已加）。
`RP 35` 各 Stage 都 `PASS`（smoke v2、full v3 2,243.58 秒，3 個種子；閘門 p = 0.0931，沒過，小型深度學習淘汰；`daily_rp35.csv` sha256 `50579053bba4d5d6`）。
`RP 34` 各 Stage 都 `PASS`（審查修正後 smoke v3、full v4 124.70 秒；閘門 p = 0.0931，沒過；`daily_rp34.csv` sha256 `8afa1b6295ee6caf`）。
`RP 33` 各 Stage 都 `PASS`（smoke 110.42 秒、full 262.91 秒；閘門 p = 0.0877，沒過；`daily_rp33.csv` sha256 `2a27a26cdbeed42f`）。
`RP 32` 各 Stage 都 `PASS`（smoke 87.31 秒、full 122.39 秒；閘門 p = 0.0841，沒過；`daily_rp32.csv` sha256 `44c59f4cc3b408e9`）。
`RP 31` 各 Stage 都 `PASS`（smoke 72.64 秒、full 216.16 秒；閘門 p = 0.0825，沒過）。
`RP 30` 各 Stage 都 `PASS`（smoke v1 失敗後 v2 通過，full v3 8.47 秒）。

`RP 30` 結論：`SPA_c` p = 0.0796，沒有候選確定勝過 `c2v2d`；照登記，`RP 01～29` 不提議影子跑，`c2v2d` 主幹上疊小修正的路線停止。下一輪（`RP 31`）要先定新的評估方式，等使用者選方向。

## 方法上的保留（2026-11-26 接手時記下）

`RP 01～RP 28` 每輪都看 `WF_Test`（670 天）和 `Holdout`（28 天）的結果來選冠軍和下一個假設，`Holdout` 也每輪都報告。交接檔要求 holdout 凍結、只用一次。所以每本 notebook 內 Holm `m = 6` 的「勝過 `c2v2d`」已經不能當確認：28 輪、上百個設定都在同一段 `WF_Test` 上比過。`RP 29` 的專家也包含這樣選出的 `RP 17 M5`、`RP 23 M3`。`RP 29` 照登記跑完，但任何 RP 結果都不拿來提議影子跑或改正式模型，直到用沒看過的資料（往後的實際交易日，或跨全部 RP 候選的資料窺探校正）確認。

## 用量上限重設後之冪等續跑規則

1. 每次自動喚醒或續跑時，協調者 `ml-research-lead` 第一步必讀這份狀態檔，找出第一個狀態不是 `PASS` 的 Stage 接續。
2. 已標記 `PASS` 的 Stage 不重跑、不調換 pipeline 順序，避免快取或登記序號錯位。
3. 若中斷前已透過 Kaggle MCP 推上遠端運算，重設喚醒後先呼叫 `get_notebook_session_status` 檢查遠端是否已在等待期間變成 `COMPLETE`；若已完成就直接下載輸出進 Stage 5，不重複重推。
4. 若 Kaggle MCP 仍未啟用或未授權，保持 `BLOCKED_MCP_UNAVAILABLE` 並回報阻塞，沒有使用者同意不改用本機 CLI 或自製包裝。
5. 每完成一個 Stage，立即更新上表狀態與時間戳記。
