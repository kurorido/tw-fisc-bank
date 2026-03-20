# tw-fisc-banks

每日自 [財金公司開放資料「跨行業務參加單位金融機構一覽表」](https://www.fisc.com.tw/TC/OPENDATA/Comm1_MEMBER.xls) 同步兩類業務之金融機構代號與名稱，產生 `taiwan.json`、`swifts.json`，並依金融機構名稱合併為 `banks.json`。

## 本機執行

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/sync_fisc_members.py
```

若與目前 `git HEAD` 上的 `taiwan.json`、`swifts.json`、`banks.json` 內容皆相同，腳本不會覆寫任何檔案。`banks.json` 每筆為 `name`、`financial_card_code`、`usd_settlement_code`（字串；無資料為空字串）。

## GitHub Actions

Workflow [.github/workflows/sync-fisc-members.yml](.github/workflows/sync-fisc-members.yml) 每日排程執行；若有任一 JSON 相對於上次提交有變更才會 commit 並 push。
