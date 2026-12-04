# models/tsfm_rp43/

TSFM 影子跑（使用者 2026-12-04）用的凍結程式和核對清單。TSFM 是大型時間序列模型（Kronos、TimesFM、TTM）。oop 每天交完 c2v2d 後，用這裡的 cells 算三個欄 `TSFM_ONLY_NOM_WF_25`、`TSFM_ONLY_POSTERIOR_NOM_WF`、`H3_CONVICTION_K_NOM_WF`，寫進 `data/submission/tsfm/`，不上傳。執行的程式是 `src/models/m8_tsfm_rp43.py`。

## 這裡的檔

### rp43f_live_cpu.ipynb

Kaggle rp-43f 的 notebook，用 `gen_rp43f.py --mode live --cpu-only` 產生。預測日 t 和 commit 換成兩個哨兵字串：`2026-12-99` 和 `deadbeef…`（40 字）。m8 每天只把這兩個字串換成當天的 t 和 commit，再換幾個 `/tmp` 路徑，cells 的程式不改。

### pins.json

m8 每次跑之前核對的東西：

- 模板：sha256 和 code cell 數。
- 哨兵：兩個字串和各自出現的次數。
- 驗證過的那組：t、commit、那個 commit 的 `shadow_<t>.csv` 的 Git 物件 id（`shadow_blob`）和渲染後的雜湊。渲染後是換完哨兵、還沒換路徑的 code cells。這組在 oop 用這支 m8（`m8_sha256`）跑過，結果和 Kaggle 的 `tsfm_2026-12-03.csv` 逐位元組一樣。m8 每次跑也會重算這組的渲染雜湊，對不上就回傳 3。
- 環境：套件版本（和 `requirements-tsfm.txt` 一樣，不含 pytest）、Python 3.12、2 個執行緒。2 個執行緒時才和 Kaggle 逐位元一樣。
- stage 的清單：每個檔的相對路徑、大小和 sha256，Kronos、TimesFM 程式 clone 的 commit。
- 產生模板的指令，和產生器檔案的 sha256。

## stage（不進 Git）

stage 放權重、程式 clone 和 Kaggle 的輸入，正式位置是 `.cache/tsfm/stage`，`.gitignore` 的 `.cache/` 擋掉。跑的時候只讀，只有鎖檔 `.tsfm.lock` 會寫。路徑都相對 stage：

| 路徑 | 內容 |
|---|---|
| `hf_home/` | `HF_HOME`：TimesFM 2.5、TTM r2.1 的 Hugging Face 快取 |
| `tmp/hf/` | cells 的 `/tmp/hf/`：Kronos-small、Kronos-Tokenizer-base |
| `tmp/Kronos/` | cells 的 `/tmp/Kronos`：Kronos 程式碼的 git clone |
| `tmp/timesfm/` | cells 的 `/tmp/timesfm`：TimesFM 程式碼的 git clone |
| `input/notebooks/modelnovice/<slug>/<outdir>/` | cells 的 `/kaggle/input`：rp-41s、rp-43-pkg-bundle、rp-43a、rp-43b（只有四個 manifest.json）、rp-43e |

rp-43a 的 `panel.parquet` 等資料是從 FinMind 整理的，只放在 stage，不進 repo。cells 的 `/tmp/rp43f_cache/`（嵌入向量的快取）換到每次的工作資料夾，跑完由父程序刪掉。

## 怎麼重做

產生器 `gen_rp43f.py` 是研究工具，不進 repo，放在 `notebooks/kaggle/2026-11-23_v1_research-pipeline/rp-43-tools/`。cells 要改時：

1. 在 Mac 產生模板，輸出到暫存資料夾。不要寫進 `notebooks/kaggle/` 裡被追蹤的資料夾：

   ```
   python3 gen_rp43f.py --t-date 2026-12-99 --mode live \
     --repo-sha deadbeefdeadbeefdeadbeefdeadbeefdeadbeef --cpu-only --out-root <暫存資料夾>
   ```

2. 把 `<暫存資料夾>/rp-43f-tsfm-daily-shadow/notebook.ipynb` 複製成這裡的 `rp43f_live_cpu.ipynb`。
3. 在 oop 用測試用的 stage 和暫存的 submission 資料夾，跑一天已經有 Kaggle 結果的 t（`tests/test_tsfm_model.py` 的重跑測試）。三欄 150 格都要和 Kaggle 的一樣。
4. 更新 `pins.json`：模板的 sha256、驗證過的那組和它的渲染雜湊、產生器的 sha256。stage 換了檔時，用 `--print-manifest` 印出新的清單。

## 檢查

```
.venv-tsfm/bin/python -m src.models.m8_tsfm_rp43 --verify-stage --stage-dir .cache/tsfm/stage
```

這個指令逐檔重算 sha256，也看兩個 clone 的 commit 和 `git status`、套件版本、驗證過那組的渲染雜湊。全部對才回傳 0，有不對就回傳 3。清單外多出來的檔（例如整份複製 `~/tsfm-bench/input` 時多的 rp-43c、rp-43d）只列在 `extra_files`，不算錯。全部對時寫 `.cache/tsfm/stage/.tsfm.stamp.json`（每個檔的 inode、修改時間、大小），m8 每次跑都拿它比，stage 之後被改過就回傳 3。

測試有兩個檔：

- `tests/test_tsfm_child.py`：在正式的 `.venv` 跑，不用 torch（`.venv-tsfm` 也能跑）。
- `tests/test_tsfm_model.py`：在 `.venv-tsfm` 跑。要給測試用的 stage 和 `TSFM_REPLAY=1`，結果要是 0 skipped：

  ```
  TSFM_STAGE=<測試用的 stage> TSFM_REPLAY=1 .venv-tsfm/bin/python -m pytest -q -rs tests/test_tsfm_model.py
  ```

  只在台北 09:00 之後、排程時段以外，在暫存的測試資料夾跑（`deploy/tsfm_setup.md` 第 4 步）。
