# Texas-hold-em — V1.1

使用 Python、Telegram 和 Treys 的德州撲克機率計算器。適合學習機率、研究手牌及離線牌局復盤。以蒙地卡羅模擬估算均勻隨機對手下的獨贏、平手、落敗、底池權益和最終牌型分布。不是完整撲克遊戲，也不包含下注、自動出牌或保證獲利功能。

## 快速開始

需求：Python 3.13 以上及 [uv](https://docs.astral.sh/uv/)；需要自己的 Telegram Bot Token。

```bash
git clone https://github.com/johnnywu127/Texas-hold-em.git
cd Texas-hold-em
uv sync --locked
cp .env.example .env
```

Windows PowerShell 請改用 `Copy-Item .env.example .env`。

從 Telegram 的 [BotFather](https://t.me/BotFather) 建立機器人，把 Token 填入本機 `.env`：

```dotenv
BOT_TOKEN=你的機器人Token
ALLOWED_USERS=123456789,987654321
```

- `ALLOWED_USERS` 是 Telegram **使用者 ID**（不是群組 ID）；可填一個或多個正整數，逗號分隔。
- 未設定或留空時允許所有使用者，正式部署建議設定白名單。
- 不要上傳真實 Token 或 `.env`；已加入 `.gitignore`。若 Token 曾外洩，請透過 BotFather 重新產生。

啟動：

```bash
uv run --locked python main.py
```

或 `uv run --locked python bot.py`。兩者行為相同。

若不使用 uv，可在 Python 3.13 虛擬環境中執行 `python -m pip install -r requirements.txt`，再執行 `python main.py`；此方式沒有使用 uv.lock 的精確版本鎖定。

## 使用方式

- `/start`、`/help`：使用說明。
- `/calc`：新牌局，先選擇兩張底牌，再選擇公牌或對手人數。
- 翻牌必須選完三張公牌，才可開始運算；之後可新增轉牌、河牌。
- 支援 **1～8 位對手**（含自己共 2～9 位玩家）。
- 支援直接發送文字：

| 牌局階段 | 文字輸入範例 |
| --- | --- |
| 翻牌前 | `AhKd 3` |
| 翻牌 | `AhKd 2s3s4h 3` |
| 轉牌 | `AhKd 2s3s4h5d 3` |
| 河牌 | `AhKd 2s3s4h5d6c 3` |

點數 A、K、Q、J、T（或 10）、9～2，花色 s 黑桃、h 紅心、d 方塊、c 梅花。大小寫不拘，手動指令中的每組底牌或公牌應連續輸入，不要在組內插空白。

一次計算 10,000 次模擬，未知道的牌均由剩餘牌堆不重複抽取；對手手牌為均勻隨機，不代表特定玩家的策略或手牌範圍。數字是抽樣估計，不是保證或精確機率。

- 獨贏、平手、落敗為互斥事件，合計約 100%（顯示四捨五入可能有誤差）。
- 底池權益包含平手時依同分玩家人數分得的份額，假設單一底池且各玩家均有相同的獲勝資格；不處理主池／邊池、抽水或實際下注。
- 運算結果僅供機率研究與復盤，不應視為下注決策或獲利承諾。

## V1.1 改善

- 介面與運算核心共用同一個對手數量及公牌規則。
- 全字串驗證、重複牌防護、正整數模擬次數檢查。
- 翻牌選擇完整後才可計算、花色返回、錯誤後可重試。
- 互動選單附有牌局 token、版本與訊息 ID 驗證，過期按鈕不再改寫現在的牌局。
- 每個聊天與 Telegram 使用者維護自己的牌局，群組內不互相干擾。
- 白名單以使用者 ID 驗證；舊版若填群組 ID，需改填個人的 ID。
- 同時最多兩個運算、同一使用者同時最多一個運算；忙碌時提示稍後重試。
- 新增多人平手時底池權益、實際啟動入口、單元測試和 CI。

狀態保存在記憶體中，閒置 30 分鐘或重新啟動後，舊的選單失效；輸入 `/calc` 即可建立新牌局。未新增資料庫或永久歷史記錄。

## 自動化測試

```bash
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
```

測試涵蓋牌面解析、重複牌、各階段、對手上下限、勝平負總和、多位玩家平分、狀態轉換、過期按鈕、群組隔離、Telegram 選單與啟動設定。Telegram 介面測試使用模擬物件，不需要真實 Bot Token，也不會呼叫 Telegram API。

## 專案結構

- `main.py`：正式啟動入口。
- `bot.py`：Telegram 介面、使用者權限與運算併發限制。
- `rules.py`：共用牌面格式、對手人數與公牌規則。
- `session.py`：可獨立測試的互動牌局狀態。
- `calculator.py`：Treys 評估與蒙地卡羅運算。
- `tests/`：自動化測試（unittest）。
- `pyproject.toml`、`uv.lock`：套件清單及版本鎖定。
