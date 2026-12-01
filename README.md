# 資金星盤（Flow Radar）

台股／美股資金流向與總經風險研究網站。

- `index.html`：網站本體（GitHub Pages）
- `fetch.py`＋`.github/workflows/fetch.yml`：每個交易日台北 18:47 從免費官方來源擷取資料，寫入 `data/snapshot.json`；`data/history/` 只新增不覆蓋
- 金鑰放在 repo Secrets（`FRED_API_KEY`），不寫進程式碼
