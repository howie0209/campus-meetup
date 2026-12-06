# 🎒 校園揪一下 — 雲端揪團平台

Streamlit + Google Apps Script（GAS）+ Google 試算表 + OpenStreetMap。

- 活動類別：讀書會／專題討論、球類約戰、共乘／拼車、二手物交換面交、揪吃飯／宵夜
- 定位：瀏覽器授權定位，或手動輸入座標
- 開團：必須先在 OpenStreetMap 地圖上點選聚會地點才能送出
- 距離：Haversine 直線距離、距離滑桿篩選、Google Maps 導航
- 防呆：名額上限與重複暱稱在 Streamlit 端與 GAS 端都會檢查（GAS 端加 LockService）
- 加分題 B：活動卡片展開區顯示已報名暱稱（GAS `listJoins`）

## 專案結構

```
app.py                         Streamlit 主程式
requirements.txt               套件清單
.gitignore                     排除 .venv/ 與 secrets.toml
.streamlit/secrets.toml.example  secrets 範本（不含真實值）
gas/Code.gs                    貼到 Apps Script 的後端程式
```

## 本機執行

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # 再填入真實值
streamlit run app.py
```

## 架構說明

前端（Python）先檢查名額與重複暱稱，能立刻顯示錯誤、少打一次 API；但網頁資料來自快取或稍早的讀取，不一定是最新狀態。若只在前端檢查，兩人同時搶最後一個名額時，兩邊都會判斷「還有位置」而同時寫入，造成超收或重複報名；取得 API 網址與 token 的人也能繞過網頁直接送出請求。因此 GAS 端要用 LockService 鎖定後，以試算表最新資料再檢查一次，作為無法繞過的最後防線。
