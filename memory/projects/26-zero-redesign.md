# 從零重新設計（Z）

使用者 2026-12-11 交辦：Claude 和 Antigravity 在空白的資料夾從零設計模型，不沿用以前的任何設計。

## 使用者的要求（2026-12-11）

- 別隊穩穩得分，我們落後很多。他認為這代表一開始的設計有錯：特徵、模型、特徵太多，或架構。
- 全部從零開始。rank ensemble 不要了；大模型集成也可能建在錯的假設上。
- Claude 和 Antigravity 一起設計。兩邊都被舊的開發環境綁住，所以要開空白的資料夾。
- 上傳照舊是 `c2`，要換只能等使用者說。

## 做法

- 空白資料夾：`/Users/ian/Desktop/ml-final-zero`，獨立的 git repo，沒有 remote。不用這個 repo 的 worktree，因為 worktree 會共用 Claude 的專案記憶，舊研究的索引會被載入。
- 題目：`BRIEF.md` 只放比賽規則、配分、排行榜的數字（見 `memory/context/01-competition.md` 的 2026-12-11 那段）、原始資料每個來源幾點知道、不能違反的規則。不放舊模型、舊特徵、舊研究。`AGENTS.md` 是給兩邊的規則，`CLAUDE.md` 只引用它。
- 四個階段：
  1. 各寫各的：`proposals/claude.md`、`proposals/antigravity.md`，寫完前不看對方的。
  2. 互相審：`critique/claude-on-antigravity.md`、`critique/antigravity-on-claude.md`。這一階段 Claude 才補上「這個想法以前測過沒有、結果多少」。
  3. 合成 `DESIGN.md`，兩邊談不攏的列給使用者決定。
  4. 使用者確認設計後才寫程式，實驗在 Kaggle 跑。
- Antigravity：用命令列，不用使用者開視窗。在那個資料夾裡跑 `~/.gemini/bin/agy --print "<prompt>" --mode accept-edits --effort high --print-timeout 45m`，`agy models` 列得到可用的模型。2026-12-11 11:25 測過會回應。
- Claude：workflow 用 `Plan` 型 agent（不載入 `CLAUDE.md`，只讀題目）。三個起點（計分規則、開盤前的資訊、樣本和雜訊）各寫一份，各被一個 agent 審一次，再合成一份。

## 狀態

- 2026-12-11 11:40：第一版題目把正式期寫成「不知道到哪天」，因為讀的是 Mac 主資料夾的舊版 `01-competition.md`（落後 origin 260 個 commit）。改正後兩邊重跑。
- 2026-12-11 11:45：兩邊的獨立提案在跑。

## 還沒決定

- 剩下 9 天的目標：拚名次（占 360 分，名次怎麼換成分數不知道），還是把重心放在報告（1440 分，要比較至少四個方法）。等使用者。
