# TSFM 影子跑的環境（oop）

TSFM 影子跑（`src/models/m8_tsfm_rp43.py`，使用者 2026-12-04）每天用大型時序模型算三欄，只記不交。它要 torch 和模型權重，正式的 `.venv` 不裝。它用自己的環境 `.venv-tsfm`（套件鎖在 `requirements-tsfm.txt`）和 `.cache/tsfm/stage/`（權重、程式 clone、Kaggle 輸入），兩個都在排程用的 clone 裡、Git 不追蹤。`run_daily.py` 收尾時由 `src/pipeline/tsfm_shadow.py` 開子程序；什麼時候開、逾時怎麼算在 `memory/reference/05-daily-model.md` 的「TSFM 影子跑」。

上線分兩次推：先推程式（`daily_model.tsfm.enabled: false`，排程完全不跑它），裝好、測好、試跑過，再推只改開關的那個 commit。照下面的順序做。

oop 的時間規則：台北 07:00～08:45、16:05～16:25、19:55～20:15 排程在跑，這幾段不在 oop 上跑重的東西、不抓資料、不推。

## 1. 在 oop 建 `.venv-tsfm`

裝在排程用的 clone 裡，因為 config 的 `daily_model.tsfm.python` 是相對於 repo 的 `.venv-tsfm/bin/python`。uv 在 oop 上連得到 PyPI 和 PyTorch 的套件庫（2026-12-04 試過）：

```bash
cd ~/ml-final-2026-fall
~/.local/bin/uv venv --python 3.12 .venv-tsfm
UV_HTTP_TIMEOUT=120 ~/.local/bin/uv pip sync --python .venv-tsfm/bin/python \
  --index-url https://pypi.org/simple --extra-index-url https://download.pytorch.org/whl/cpu \
  --index-strategy unsafe-best-match requirements-tsfm.txt
```

- 要用 `uv pip sync`，不能用 `uv pip install -r`：uni2ts 的套件資料要求舊版 torch 和 numpy，解相依會失敗。`sync` 照檔案裝，不解相依。
- `.venv-tsfm/` 已經在 `.gitignore`（`.venv-*/`）。

## 2. 建 stage

權重、程式 clone 和 Kaggle 輸入從 `~/tsfm-bench` 硬連結過來（同一個磁碟，不多佔空間，約 1.3 GB）。stage 要有五個地方（`m8_tsfm_rp43.py` 的 `STAGE_LAYOUT`）：`hf_home/`（TimesFM、TTM 的權重）、`tmp/hf/`（Kronos 的權重）、`tmp/Kronos/`、`tmp/timesfm/`（兩個程式的 git clone）、`input/`（Kaggle 輸入）：

```bash
cd ~/ml-final-2026-fall
mkdir -p .cache/tsfm/stage/tmp
cp -al ~/tsfm-bench/hf_home ~/tsfm-bench/input .cache/tsfm/stage/
cp -al ~/tsfm-bench/tmp/hf ~/tsfm-bench/tmp/Kronos ~/tsfm-bench/tmp/timesfm .cache/tsfm/stage/tmp/
cp --remove-destination ~/tsfm-bench/hf_home/.agent_harnesses.json .cache/tsfm/stage/hf_home/
```

最後一行把 `hf_home/.agent_harnesses.json` 換成真的複本：在 `~/tsfm-bench` 連網用 huggingface_hub 時，它會原地改寫這個檔，硬連結的話 stage 也跟著變。`~/tsfm-bench/tmp/rp43f_cache` 不要帶：那是每次跑的暫存，現在放在每次的 work 裡。

- 這樣複製會多帶 `pins.json` 清單外的檔（`input/` 裡的 rp-43c、rp-43d 和 rp-43b 的匯出，2026-12-04 是 53 個）。live 不讀它們，第 3 步只列在 `extra_files`，不算錯。
- 每次都從 `~/tsfm-bench` 的這五個資料夾建。不要 `cp -al` 一整個已經有的 stage（測試用的或正式的）：鎖檔 `.tsfm.lock` 和核對紀錄 `.tsfm.stamp.json` 會變成同一個檔，兩邊的子程序會互相擋住。
- 跑的時候 stage 只讀，子程序的鎖也放在這裡，所以同一份 stage 一次只會有一個子程序在跑。
- 硬連結和 `~/tsfm-bench` 共用同一份內容。`~/tsfm-bench` 裡的檔被原地改寫，stage 也會跟著變；子程序每次跑都會發現（回傳碼 3，見第 3 步）。之後要刪 `~/tsfm-bench` 時，先做第 3 步確認 stage 還是對的，刪了也不影響 stage。
- 由 FinMind 資料算出的面板只放在 stage，不進 repo。

## 3. 檢查 stage

```bash
cd ~/ml-final-2026-fall
.venv-tsfm/bin/python -m src.models.m8_tsfm_rp43 --verify-stage \
  --stage-dir .cache/tsfm/stage --pins models/tsfm_rp43/pins.json
echo "回傳碼 $?"
```

回傳碼要是 0：stage 裡每個檔的大小和 sha256、兩個 clone 的 git 狀態、套件版本、範本都和 `pins.json` 一樣。約 10 秒。不是 0 時（回傳碼 3），印出的 JSON 的 `problems` 寫哪裡對不上，重做第 1 或第 2 步。`--pins` 不給時用 `models/tsfm_rp43/pins.json`。

都對時它寫 `.cache/tsfm/stage/.tsfm.stamp.json`：清單上每個檔的 inode、修改時間和大小。子程序每次跑都拿它比，stage 從這次檢查之後被改過（包括大小一樣的原地改寫）就回傳 3、不算。所以 stage 有任何變動（重建、換檔）之後都要再跑一次這一步。沒有這個檔時子程序也回傳 3。

## 4. 在 oop 測試

在自己的暫存資料夾測。不要在排程用的 clone 裡跑 pytest 或 git：測試會寫暫存檔，`test_tsfm_model.py` 還會拿 stage 的鎖。測試用的 stage 也另外建，照第 2 步的指令從 `~/tsfm-bench` 建在暫存資料夾，再跑一次第 3 步（不要 `cp -al` 正式的 stage）：

```bash
mkdir -p ~/tsfm-test/run && cd ~/tsfm-test/run      # 用 rsync 或 git bundle 把要測的程式放進來（不帶 .git）
git init -q                                         # .gitignore 的測試要用 git check-ignore
S=~/tsfm-test/run/.cache/tsfm/stage                 # 照第 2 步建，再照第 3 步檢查
~/ml-final-2026-fall/.venv/bin/python -m pytest -q -rs tests/       # 正式環境：只有 test_n1_model.py、test_tsfm_model.py 跳過（沒有 torch）
TSFM_STAGE=$S TSFM_REPLAY=1 ~/ml-final-2026-fall/.venv-tsfm/bin/python -m pytest -q -rs \
  tests/test_tsfm_child.py tests/test_tsfm_model.py                  # TSFM 環境：0 skipped 才算過
```

- `test_tsfm_shadow.py` 用假的子程序和暫存的 git repo，不連網。
- `test_tsfm_model.py` 的重跑測試照正式的命令列跑 `pins.json` 驗證過的那天（2026-12-03），`tsfm_2026-12-03.csv` 要和 Kaggle 的逐位元組一樣。約 4 分鐘，會抓證交所、櫃買（每個主機間隔 6.5 秒）和 Yahoo，只在台北 09:00 之後、上面的時間規則以外跑。
- 它要的 `shadow_2026-12-03.csv` 從工作目錄拿（Git 物件 id 要等於 `pins.json` 的 `shadow_blob`），所以暫存資料夾沒有 commit 也行。另外可以給 `TSFM_SHADOW_CSV=<檔>`（那個 commit 的 shadow csv）、`TSFM_CACHE_DIR=<資料夾>`（已經有那幾天回應的重播快取，少連幾次；不給時用暫存的空快取）。
- 結果最後一行要是 `0 skipped`：有跳過時 `-rs` 會印出原因（多半是少給 `TSFM_STAGE` 或 `TSFM_REPLAY=1`）。

## 5. 試跑一天（寫到暫存資料夾）

推了第一個 commit（開關還關著）之後、交易日的台北 09:00～16:05 做。輸出寫到暫存資料夾，`data/submission/tsfm/` 不動。重播快取用正式的 `.cache/tsfm`，所以這一步也把以前的日子存進快取，第一個早上就不用整段重抓：

```bash
R=~/ml-final-2026-fall
T=$(TZ=Asia/Taipei date +%F)
D=$(mktemp -d ~/tsfm-dry.XXXX)
git -C $R status --porcelain > $D.before                     # 跑完要和這份一樣
SHA=$(git -C $R log -1 --format=%H -- data/submission/shadow_$T.csv)
git -C $R show $SHA:data/submission/shadow_$T.csv > $D/shadow_$T.csv
mkdir -p $D/work $D/submission && cd $D/work                  # cwd 不在 repo 裡
env -u COURSE_EMAIL -u COURSE_PASSWORD -u COURSE_LIVE_KEY PYTHONPATH=$R OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
  HF_HOME=$R/.cache/tsfm/stage/hf_home HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  /usr/bin/time -v $R/.venv-tsfm/bin/python -m src.models.m8_tsfm_rp43 --date $T --repo-sha $SHA \
  --shadow-csv $D/shadow_$T.csv --submission-dir $D/submission --stage-dir $R/.cache/tsfm/stage \
  --work-dir $D/work --cache-dir $R/.cache/tsfm --template $R/models/tsfm_rp43/rp43f_live_cpu.ipynb \
  --pins $R/models/tsfm_rp43/pins.json --exchange-min-interval 6.5 --exchange-max-requests 40
echo "回傳碼 $?"
git -C $R status --porcelain | diff $D.before - && echo "排程的 clone 沒變"
ls $D/submission/tsfm                                         # tsfm_<t>.csv、inputs_<t>.json、runs.csv
```

- 要看的：回傳碼 0；`runs.csv` 那列 `runner` 是 `oop`、`wall_s` 是秒數（09:00 以後跑，所以 `made_before_open` 是 False，對的）；`/usr/bin/time` 的最大記憶體。
- 同一個 t 有 Kaggle 或 Mac 的結果時，三欄要 150 格都一樣。
- 再跑一次，量快取都有之後的秒數（熱快取）。work 和 submission 要用新的：子程序看到上一次留下的 `$D/work/working` 會回傳 1。先 `rm -rf $D/work $D/submission && mkdir -p $D/work $D/submission && cd $D/work`，再貼一次上面那段 `env …` 命令。`daily_model.tsfm.min_window_seconds` 設成平常早上秒數的 1.25 倍左右，`timeout_seconds` 留到 2 倍；測試只准 60 ≤ `min_window_seconds` ≤ `timeout_seconds` ≤ 900。2026-12-04 的數字：快取空的 215 秒、熱快取 187～197 秒、經過父程序每個主機連線 4 次 207～208 秒，最大記憶體約 6.0 GB。
- 回傳碼 2：輸入還沒好，或證交所、櫃買的請求超過 40 個。看印出的原因；超過 40 個見下面的「重播快取不見了」。
- 試完 `rm -rf $D $D.before`。

### 重播快取不見了

`.cache/tsfm/http/` 被刪了、或換了主機時，cells 要從 2026-12-02 起每個交易日重抓證交所、櫃買（2026-12-04 實測：t = 12-03 時每個主機連線 4 次，t = 12-04 時 7 次）。沒存過的交易日每天每個主機 3 個請求，加上每次都連線的除權息區間 1 個：n 天沒存過就是 3n+1 個。超過 40 個（n ≥ 14，也就是快取全空時 t ≥ 12-22）每天都會回傳 2，而且只有回傳 0 的那次才會把回應存進快取，所以不會自己好。

補法：照上面第 5 步的命令手動跑一次，`--cache-dir` 用正式的 `$R/.cache/tsfm`（存進正式的快取），`--exchange-max-requests` 改成 3×（沒存過的交易日數）+5，`--submission-dir` 照樣是暫存資料夾。

- 時間：交易日台北 09:00 以後、16:05 以前（要有當天推上去的 `shadow_<t>.csv`），避開上面的三段。
- 秒數：每個主機每個請求至少 6.5 秒，大約 6.5 ×（3n+1）秒再加 200 秒。
- 看最後一行 `tsfm 完成：` 的 JSON：`stored` 是這次存進快取的數目。回傳碼不是 0 時什麼都沒存，看原因再跑一次。
- 再跑一次（新的 work、submission）時每個主機的 `live` 應該只剩 1，就補好了。

## 6. 上線（兩次推）

1. 時間：避開上面的三段，推在台北 08:45～16:05 或 20:15～06:30 之間。只推 `claude/stock-market-challenger`。
2. 第一次推（開關關著）：`src/pipeline/tsfm_shadow.py`、`src/models/m8_tsfm_rp43.py`、`models/tsfm_rp43/`、`requirements-tsfm.txt`、`configs/config.yaml`（`enabled: false`）、測試、這份說明和其他文件。推之前先 `git fetch`，rebase 到最新的 origin（排程每次都推資料）。排程下一次 pull 就生效，行為不變：`run_<t>.log` 沒有 TSFM 的句子，`.cache/cron.log` 沒有 import 的錯誤。
3. Mac 上的 `run_rp43f_daily.sh`（rp-43 研究工具，不在 repo）不用停。它看分支上的 config 自己換模式：oop 已經寫好 t（`runs.csv` 那列 `runner` 是 `oop`）時只在 Kaggle 跑同一個 commit、比 150 格，不 commit；oop 打開了但 t 還沒在分支上時，等到台北 09:05，oop 還是沒寫就 commit Kaggle 的結果（`runner` 是 `kaggle`），不寫 `scores.csv`；oop 關著時照以前 commit。它的 `check_rp43f_output.py`、`score_rp43f_shadow.py` 讀寫 14 欄的 `runs.csv` 沒問題。
4. 第二次推（打開）：只改 `configs/config.yaml` 的 `daily_model.tsfm.enabled: true` 這一行。`first_day`（2026-12-07）只擋更早的日子，上線那天在它之後就不用改。下一個交易日 07:25 那次會算出第一份。

## 7. 第一個早上要看的

1. `data/submission/run_<t>.log` 有「TSFM 完成（N 秒）」，通常在 07:25 那次。
2. `data/submission/tsfm/runs.csv` 有 t 那列，`runner` 是 `oop`、`made_before_open` 是 True。
3. `.cache/cron.log` 沒有「另一個 run_daily.py 還在跑」（TSFM 佔到下一個時段的話會有）。
4. `upload_log.jsonl` 的上傳時間和平常一樣（TSFM 在上傳之後的時段才跑）。
5. 頭 3～5 個早上看 `wall_s` 有沒有一天比一天長（快取沒存到的話會越抓越多），再照第 5 步的規則調 `min_window_seconds`、`timeout_seconds`。

log 裡的句子：

- 「還沒有 shadow_<t>.csv」「還沒 commit」「還沒推上 GitHub」：07:10 那次一定會看到，下一個時段再算。
- 「這次的結果是 done（或 not_open 等），不是 already_submitted」：這次剛交或還沒交，下一個時段再算。07:10 那次通常會看到。
- 「排程交的那份資料不完整，HH:MM 的排程可能重做」：等重做的機會過了再算。
- 「可以跑的時間只有 N 秒」：離下一個時段太近，下一個時段再算。
- 「TSFM 沒算（…）」「TSFM 失敗（回傳碼 N）」「TSFM 超過 N 秒」：WARNING，交件不受影響。回傳碼 3、5 要人看；當掉時 `.cache/tsfm/last_error.txt` 有去掉路徑的錯誤摘要。
- 「TSFM 已經寫好，在存快取或收尾時超過 N 秒被砍」：今天的三欄有了，只是這次的回應沒存進快取。
- 「沒有 .venv-tsfm/bin/python」「沒有 .cache/tsfm/stage」：環境不見了，照第 1、2 步重裝。

## 8. 要停

- 長期停：`daily_model.tsfm.enabled` 改成 `false` 推上去（只改這一行）。12-24 以後 `last_day` 會自己擋住，不改也不會跑。
- 正在跑的那一次要馬上停（例如要手動跑 `run_daily.py`；最多跑 10 分鐘，08:25 那次最晚約 08:40 結束）：`pkill -f m8_tsfm_rp43`。`run_daily` 只記一行 WARNING，照常 commit、push。
- `run_daily.py` 自己被砍掉時（例如 `kill -9`）：子程序發現父程序不在了，約 1 秒內自己整組結束；最晚也在逾時再 30 秒後結束。保險起見再 `pkill -f m8_tsfm_rp43`，等它不在了再刪 `.cache/tsfm/work/` 裡留下的資料夾（`rm -rf .cache/tsfm/work/*`）。

## 檔案在哪

| 路徑 | 內容 | Git |
|---|---|---|
| `models/tsfm_rp43/` | 凍結的 rp-43f 程式 `rp43f_live_cpu.ipynb`、`pins.json`、說明 | 追蹤 |
| `requirements-tsfm.txt` | `.venv-tsfm` 的套件版本 | 追蹤 |
| `.venv-tsfm/` | TSFM 自己的 Python 環境 | 不追蹤，只在 oop |
| `.cache/tsfm/stage/` | `hf_home/`、`tmp/hf/`（權重）、`tmp/Kronos/`、`tmp/timesfm/`（程式 clone）、`input/`（Kaggle 輸入）、子程序的鎖 `.tsfm.lock`、第 3 步寫的 `.tsfm.stamp.json`；跑的時候只讀 | 不追蹤 |
| `.cache/tsfm/http/` | 證交所、櫃買回應的重播快取（只存 t 之前的交易日、成功的回應） | 不追蹤 |
| `.cache/tsfm/work/` | 每次的暫存資料夾，跑完就刪 | 不追蹤 |
| `.cache/tsfm/last_error.txt` | 上一次當掉的錯誤摘要（去掉路徑） | 不追蹤 |
| `data/submission/tsfm/` | `tsfm_<t>.csv`、`inputs_<t>.json`、`runs.csv`、`scores.csv`（寫到一半的 `.*.tmp` 在 `.gitignore`） | 排程每次 commit |
