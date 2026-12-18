# 自媒體成效儀表板

遠雄房地產 FB／IG／YouTube／TikTok 貼文與影音成效。

- 儀表板：https://catmint4.github.io/socialmedia/
- 資料來源：自媒體 Google Sheet（Secret `SHEET_ID`，Sheet 需設為「知道連結的任何人可檢視」）
- 每天台灣時間 06:00 自動更新，也可以到 Actions → build → Run workflow 手動執行

## 檔案

| 路徑 | 用途 |
|---|---|
| `scripts/build.py` | 讀 Sheet → 拆平台、統一時間、判斷格式／建案／主題 → 輸出 `data/posts.json` |
| `data/posts.json` | 程式自動產生，每次覆蓋，不要手動修改 |
| `index.html` | 儀表板 |
| `.github/workflows/build.yml` | 每日排程 |

## Google Sheet 工作表命名

- `FB_2025`、`FB_2026`、`IG_2026`…：Meta 摘要匯出檔，用「取代目前的工作表」更新
- `YT_月資料`：YouTube 每月匯出，含「月份」欄（YYYY-MM）
- `TikTok…`：TikTok 內容列表
- `建案清單`、`分類規則`、`分類修正`：分類設定，改了隔天生效

本機測試：`LOCAL_XLSX=檔案.xlsx python scripts/build.py`
