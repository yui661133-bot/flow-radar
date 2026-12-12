# AGENTS.md — 資金星盤（Flow Radar）共用規則

所有協作者都要先讀這份：Claude、Codex、Copilot、Gemini、其他 AI 或人類。
**這份規則優先於各聊天室自己的習慣**，有衝突時以這裡為準。

網站：https://yui661133-bot.github.io/flow-radar/　｜　Repo：yui661133-bot/flow-radar

---

## 1. 資料鐵律（不可違反）

- **免費官方來源優先**（證交所、櫃買、公開資訊觀測站、主計總處、國發會、央行、金管會、FRED、BLS）。第三方來源要標 B 級並寫出處。
- **不得以隨機數值、假資料、估算值冒充真實數據。**
- **不得將資料缺失填入 0。** 缺值一律 `null`，畫面顯示「—」或灰色，並寫出原因。
- **不得用舊資料冒充最新資料。** 每份 JSON 要有 `as_of`（資料日期）和 `generated_at`（產生時間）；抓取失敗時保留舊檔，在 `status` 寫明失敗原因。
- 衍生計算（例：生產力＝實質 GDP ÷ 就業人數）要標「計算衍生」並寫公式。
- 公司自述、新聞轉述屬 B 級，要附原始連結。

## 2. 金鑰與安全

- **API 金鑰只能放 GitHub Secrets**（目前：`FRED_API_KEY`）。
- **不得讓 API 金鑰出現在前端、公開 JSON、Git commit 或瀏覽器請求。**
- **禁止公開憑證、Token 或含敏感資訊的請求紀錄**（log 印出網址前要去掉 key）。

## 3. 改動流程（避免互相覆蓋）

1. 動手前一定先同步：`git pull --rebase -X theirs`。
2. **只改自己負責的區塊**（見第 5 節）。要改別人的區塊，開 Issue 或 PR 說明。
3. `index.html` 是唯一網站本體，直接改它。不要用任何舊模板整份覆蓋。
4. 改版要更新 `const SITE_VERSION='v38.x'`，並在 `docs/CHANGELOG.md` 補一行。
5. 提交前檢查（最簡單：`python tests/smoke.py`，會做 JS 語法、全頁面、桌機與手機、台股與美股檢查）：
   - JS 語法：抽出 `<script>` 後 `node --check`
   - Python：`python -c "import ast;ast.parse(open('檔名').read())"`
   - 新資料檔要加進 `build_artifact.py` 的 CORE 清單，Claude 版網站才會帶到
6. 外部 AI（Codex、Gemini 等）一律開 PR，不直接推 main。資料機器人（GitHub Actions）可以直接提交 `data/`。
7. Commit 訊息寫清楚改了什麼；AI 提交要附自己的署名行。

## 4. 視覺與文字

- 品牌風格：星空、紫色、金色。**粉紅＝上漲，藍色＝下跌**（台股慣例），不要反過來。
- 數據清楚優先：圖表要有座標軸、刻度、單位和線尾數值，裝飾不能搶過內容。
- 新鮮度燈號：綠＝今日已更新、黃＝停在前一交易日、紅＝警示、灰＝找不到資料（要寫原因）。
- 介面文字用繁體中文；英文新聞保留原標題，下方附中文翻譯。
- 「總經學院」不在本站範圍。
- 手機寬度 390px 也要能讀。

## 5. 分工表（誰負責哪一塊）

| 區塊 | 負責 | 主要檔案 |
|---|---|---|
| 每日盤後資料（法人、市場、籌碼、估值） | GitHub Actions | `fetch.py` `flows.py` `market.py` `chips.py` `valuation.py` |
| 歷史回補 | GitHub Actions | `taiex_hist.py` `twhist.py` `breadth.py` `bfi82u_hist.py` |
| 新聞、川普、全球指數、總經（通膨、生產力、美債） | GitHub Actions | `news.py` `trump.py` `world_idx.py` `macro_ip.py` |
| 台灣 AI 供應鏈月營收 | GitHub Actions | `revenue.py` → `data/revenue.json` |
| 族群資金輪動（由資金羅盤整合） | GitHub Actions | `rotation.py` → `data/rotation.json`（讀 `flows.json`，不另抓） |
| 羅盤→星盤整合計畫 | Claude 團隊總控 | `docs/INTEGRATION_PLAN.md` |
| 產業決策證據卡（公司 AI 營收證據） | Claude 研究員（每週） | `data/industry_ai.json` |
| 供應商融資監測（博通殘值擔保 vs AI 營收） | Claude 研究員（每季財報與 10-K／10-Q 後） | `data/vendor_fin.json` |
| 全球央行升息次數（BIS 政策利率） | GitHub Actions | `cb_hikes.py` → `data/cb_hikes.json` |
| 資料規則檢查 | GitHub Actions | `checks.py` → `data/checks.json` |
| 短中長期風險、社群情緒 | GitHub Actions | `risk.py`、`social.py` |
| 每日新增數據功能、每週新功能 | Claude 排程（測試通過自動上線） | 依 AGENTS.md 規則 |
| 資安站長（每日） | Claude 排程 | 只讀檢查＋必要時維護模式 |
| 交叉審查（第二意見） | 其他 AI（規劃中） | 只在 PR 留言，不改檔 |
| 網站畫面 | 目前的 Claude 主聊天室 | `index.html` `build_artifact.py` |
| UI／UX 設計（研究、線框與原型、Design System、可用性檢查） | UI／UX 設計師（AI 角色） | `docs/design/`（設計規格、元件庫、可用性報告） |

新增區塊時，先在這張表登記負責人再開工。

介面改動流程：UI／UX 設計師先交設計規格（版面、元件、狀態、手機與桌機），前端依規格實作，完成後設計師以 1366px 與 390px 截圖驗收一致性。視覺定調由產品負責人拍板。

## 4.9 研究大方向

做任何規劃書、數據或功能前先讀 `docs/RESEARCH_DIRECTION.md`（研究主管制定）：北極星問題、驗證門檻（未通過不上架、不進總分）、五大研究主題 R1～R5 與期限、不做的事。

## 5.0 分頁負責人（負責規劃，全端工程師實作）

| 分頁 | 負責人 |
|---|---|
| 資金流向（首頁）、Design System | UI/UX 設計師 |
| 即時新聞、川普專區、報告 | 研究助理／內容編輯 |
| 週期位階、總經、各國央行 | 總經研究員 |
| 籌碼歷史、機構觀點 | 資料工程師 |
| 大戶、系統風險、回測、研究助理 | 量化研究員 |
| 散戶 | AI 應用與自動化工程師 |
| 產業決策、精選股 | 產業研究員 |
| 報告頁「星盤日報」、每日作業狀態回報 | 日報編輯 |

規劃書放 `docs/pages/<頁>.md`，內容：目前問題（附截圖或實測）、使用者要回答的問題、要保留／移除／新增的區塊、每個指標的來源與資料日、手機版排列、驗收條件。最後把可實作的項目以「（負責：角色）」加進 BACKLOG 對應區。排程表：`docs/team/index.html`。

## 5.0.1 日報編輯（每天 20:47 排程）

- 輸入：當天 data/*.json（market、flows、chips、news、social、risk、health、five、retail_money、ops）。只寫資料裡有的數字，每個數字附資料日；缺的寫「資料不足」，不得估算。
- 輸出：`docs/daily/YYYY-MM-DD.md`（全文）與 `data/daily_report.json`（網站報告頁顯示）：
  `{"date","title","data_as_of","lead","sections":[{"h","items":[...]}]}`，sections 固定順序：今日盤勢、資金與籌碼、散戶與情緒、風險與體檢、明日觀察、團隊作業狀態。
- 先給數據與變動，再用一句話說明意義；全文手機一屏半內。
- 「團隊作業狀態」來自 data/ops.json：誰今天完成什麼、誰排隊中、誰閒置、資料是否已更新到當天。
- 只改 docs/daily/ 與 data/daily_report.json，不改網站程式。

## 5.0.2 主控（每小時 :17 排程）與後台

- 角色登錄檔：`docs/team/roles.json`（name、tier、pages、duty、aliases）。主控可以新增角色：缺少負責人的工作（例如新研究主題、新分頁）反覆出現、或某角色待辦長期 > 10 件時，新增一個角色、寫明職責，補到上方 5.0 分頁負責人表，並在主控紀錄說明理由；不得刪除既有角色，改名或合併需產品負責人拍板。

- 後台：`docs/admin/`（GitHub Pages：/flow-radar/docs/admin/），讀 data/ops.json 的 master 區塊。
- 佇列＝GitHub Issues：`queue` 待辦、`P1` 優先、`in-progress` 處理中、`needs-decision` 等產品負責人拍板。
- 主控順序：in-progress（上次沒做完的）→ P1 → 其他 queue（舊到新）→ BACKLOG「研究主題」區（期限最早者）。needs-decision 不做，只在產品負責人留言回覆後才移回 queue。
- 每件做完：測試 PASS、截圖確認、commit、在 issue 留言（做了什麼、上線位置、驗收結果）、關閉 issue，寫一筆 data/master_log.json，重跑 ops.py。時間還夠就接著做下一件。

## 5.0.3 研究員每日排程（產品負責人 12/12 要求：當日安排）

總經研究員、產業研究員、量化研究員**每個交易日都要有當日任務**。主控每天第一次執行（台北時間 18:00 資料更新後那一輪優先）負責排：

1. 每人排 1～2 件「今天做得完」的任務，期限寫當天日期，寫進 data/master_log.json 的 current／runs，主控台「今日」會顯示。
   - **未執行的工作提前做**（產品負責人 12/12）：不必等到期限日；任何人做完當天工作、或手上沒有今天的事，主控立刻從主控台「未執行」清單依序（P1 → 期限最早 → 其他）挑下一件，拆成一天內做得完的步驟接著做。主控每小時一輪，一天內持續接續派工，不留閒置。
2. 長期研究題目（R1～R6）拆成當日步驟（抓資料 → 算 → 檢驗 → 寫結論 → 截圖驗收），一天推進一步；沒做完的隔天自動順延，不另外改期限。
3. 每日固定例行（先做例行，再推研究題目）：
   - **總經研究員**：核對當天官方新發布（國發會、主計總處、央行、美國就業／通膨等）是否觸發或解除 R3 情境卡條件；**並主動搜尋當日或當期的短、中、長期總經研究**（Fed／各國央行聲明與預測、主計總處、國發會、IMF、OECD、世界銀行，以及銀行與投信公開發布的研究摘要），寫進 data/daily_research.json 的 macro.short／mid／long。
   - **產業研究員**：每月 1～10 日月營收公布期，掃描主題族群月營收年增率變化；**並主動搜尋產業資訊與未來可能性**（研調機構新聞稿如 TrendForce、公司法說與公告、產業協會、政府產業統計），寫進 data/daily_research.json 的 industry.items（產業、目前狀況、未來可能性）；其他時間推進 R5／R6。
   - **daily_research.json 規則**：每條附來源名稱、連結、資料日，type 標「事實」或「推論」；**每條另標 priced（股價是否已反映：已反映／部分反映／尚未反映／無法判斷）與 pbasis（判斷依據）**，依據只能用可觀察的市場資料——期貨或利率市場定價、指數與族群漲跌幅、法人族群資金（data/rotation.json）、殖利率與匯率變化；沒有資料就標「無法判斷」並寫缺什麼，不憑感覺判斷；只改寫重點，不整段複製原文（引用不超過一句）；推論要寫依據；不寫個股買賣建議與目標價。之後執行 `python3 daily_pdf.py` 產出 docs/daily/pdf/<資料日>.pdf（星盤每日市場報告，銀行日報格式），commit。
   - **量化研究員**：收盤資料更新後，抽樣重算中期風險分數、市場鐘擺、五條件、R1 狀態是否正確更新；異常交資料工程師並記錄；再推進回測研究一步。
4. 非交易日（週末、休市）不排每日例行，但開發與研究照常接續：未執行清單一樣提前做，一天內持續派工。
5. **期限預設是當天**（產品負責人 12/12）：主控盡量把每件工作拆成當天做得完的步驟。需要晚於當天的期限，必須在 BACKLOG 該行加「（期限原因：…）」，並在 plan 的 why 寫同樣原因。可接受的原因：等官方資料發布、歷史資料回補中、需要產品負責人拍板、回測需要多日樣本、依賴其他角色先完成。主控台與週報會顯示原因。
6. 當日排程寫在 data/master_log.json 的 `plan`：`[{"date":"YYYY-MM-DD","role":"量化研究員","t":"工作內容","due":"YYYY-MM-DD","why":"期限原因或 null","done":false}]`；做完把 done 改 true。主控台「本週進度」從這裡算完成率。
7. **週六、週日休市**：不排每日例行；週六第一輪先產出當週各角色週報，並由研究主管更新 data/houseview.json（星盤觀點：一句話結論、短中長期立場、本週變化、改變判斷的條件，只寫有紀錄的事實與標明的推論）（之後照常提前做未執行工作）——主控先為每個本週有工作的角色寫 docs/weekly/<YYYY>-W<ww>/notes/<角色>.md（本週結論、下週重點、需要拍板的事，只寫有紀錄的事實），再執行 `python3 weekly_report.py` 產出各角色 PDF 與目錄 README.md，commit。週六第一輪產出，週日若有新紀錄重跑覆蓋。
8. 產出寫入 docs/research/<題目>.md 的「進度紀錄」段落（日期＋一句話結論）；需要產品負責人拍板時開 needs-decision，不卡住其他人的當日任務。

## 5.0.4 對話中提出的修改也要記錄（產品負責人 12/12）

產品負責人在對話中直接提出、由研究主管或任何角色直接處理的修改，完成後一律開一則 GitHub issue（標題前加「【對話】」、label `chat`，內文寫做了什麼與版本號），並關閉為已完成，讓主控台「我的修改建議」與任務清單看得到。未完成的寫成開啟中的 issue（label `queue`），交給主控排程。

## 5.1 維護模式與資安

- `data/maintenance.json` 的 `on` 改成 `true`，整站會顯示「維護中」；改回 `false` 恢復。資安站長發現可疑狀況時可自動開啟，並停用所有 workflow（`gh workflow disable`）。
- 資安站長只回報使用者電腦上的可疑程式，不自動刪除。

## 6. 資料檔格式約定

```json
{
  "generated_at": "2026-12-07T10:17+08:00",
  "as_of": "2026-11",
  "grade": "A",
  "source": "來源名稱與網址",
  "status": ["每個來源的成功或失敗原因"],
  "...": "資料本體，缺值用 null"
}
```

## 7. 不確定時

先在 Issue 問，或在 PR 描述寫「待確認」。寧可顯示「資料不足」，也不要猜。
