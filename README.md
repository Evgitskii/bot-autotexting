# bot-autotexting

Telegram personal-account auto-responder built with **Python 3.12+**, **Telethon** (Client API, not Bot API), and **Google Sheets** as a live response database.

## Features

| Feature | Detail |
|---------|--------|
| Personal account | Uses Telethon (MTProto), not the Bot API |
| Incoming filter | Private chats only; ignores own messages, bots, service events |
| Typing simulation | 250–350 chars/min ± 20 %, clamped 2–20 s |
| Queue per user | One reply per burst — extras trigger a single extra reply, not many |
| Response DB | Google Sheets (`id`, `message`, `enabled`) — only `enabled = TRUE` rows |
| Live reload | Sheet refreshed every `SHEET_REFRESH_INTERVAL` seconds (default 60 s) |
| Fault tolerance | Keeps last successful sheet on transient Google API errors |
| Link append | `BOT_LINK` from `.env` appended to every reply |

---

## Quick start

### 1. Prerequisites

* Python 3.12+
* A Telegram account (personal, not a bot)
* A Google service-account with the Sheets API enabled

### 2. Clone and install dependencies

```bash
git clone https://github.com/Evgitskii/bot-autotexting.git
cd bot-autotexting
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Telegram API credentials

1. Go to <https://my.telegram.org> → **API development tools**.
2. Create an application and copy `api_id` and `api_hash`.

### 4. Google Sheets setup

1. Create a spreadsheet with these columns in row 1:

   | A  | B       | C       |
   |----|---------|---------|
   | id | message | enabled |

2. Fill in rows with your responses; set `enabled` to `TRUE` for active ones.

3. Create a Google **service account**:
   - <https://console.cloud.google.com/> → IAM & Admin → Service Accounts
   - Enable the **Google Sheets API** and **Google Drive API** for your project.
   - Download the JSON key and save it as `credentials.json` in the project root.
   - Share your spreadsheet with the service-account e-mail (Viewer permission).

### 5. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```dotenv
API_ID=12345678
API_HASH=your_api_hash
SESSION_NAME=autoreply_session

GOOGLE_SHEETS_ID=<ID from the spreadsheet URL>
GOOGLE_CREDENTIALS_FILE=credentials.json
SHEET_NAME=Sheet1
SHEET_REFRESH_INTERVAL=60

BOT_LINK=https://t.me/your_username
```

### 6. First run (interactive auth)

```bash
python main.py
```

Telethon will prompt for your phone number, then the verification code (and 2FA password if set). The session is saved to `SESSION_NAME.session` and reused on all future starts.

### 7. Subsequent runs

```bash
python main.py
```

No further interaction required — the saved session is used automatically.

---

## Project structure

```
bot-autotexting/
├── main.py               # Entry point
├── requirements.txt
├── .env.example          # Template for environment variables
├── .gitignore
└── bot/
    ├── __init__.py
    ├── client.py         # Telethon TelegramClient factory
    ├── handlers.py       # NewMessage event handler
    ├── queue_manager.py  # Per-user async task queue + typing simulation
    └── sheets.py         # Google Sheets loader with background refresh
```

---

## How it works

```
Incoming private message
        │
        ▼
 handlers.py: filter
  • private chat?     ✓
  • not own message?  ✓
  • not a bot?        ✓
  • has text?         ✓
  • no action event?  ✓
        │
        ▼
 QueueManager.notify(user_id)
  ┌─────────────────────────────────────────┐
  │  Task already running for this user?    │
  │  YES → set pending=True, return         │
  │  NO  → create new asyncio.Task          │
  └─────────────────────────────────────────┘
        │
        ▼  (asyncio Task)
  loop:
    1. pending = False
    2. pick random response from SheetsManager
    3. full_text = response + "\n\n" + BOT_LINK
    4. calculate typing duration
    5. send "typing…" status (via client.action)
    6. sleep(typing_duration)
    7. send message
    8. if pending == True → repeat loop
       else → done
```

---

## Security notes

* **Never commit** `.env` or `credentials.json` — both are in `.gitignore`.
* The session file (`*.session`) is also gitignored; keep it private.
