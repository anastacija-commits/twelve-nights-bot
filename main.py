"""Telegram-бот «12 чарівних ночей»: гра на 12 ночей з картами, притчами і листами в майбутнє.

Змінні середовища (Railway → Variables):
  BOT_TOKEN    — токен бота від @BotFather (обовʼязково)
  MONO_TOKEN   — токен інтернет-еквайрингу monobank (обовʼязково)
  ADMIN_ID     — твій Telegram ID (дізнатися: /myid у боті)
  PRICE        — ціна, грн (за замовчуванням 790)
  EARLY_PRICE  — рання ціна, грн (необовʼязково)
  EARLY_UNTIL  — останній день ранньої ціни, РРРР-ММ-ДД (за замовчуванням 2026-12-20)
  SALES_UNTIL  — останній день продажу, РРРР-ММ-ДД (за замовчуванням 2027-01-02)
  OFFER_URL    — посилання на публічну оферту
  DB_PATH      — шлях до бази (за замовчуванням /data/bot.db, якщо є том /data)
"""

import asyncio
import html
import logging
import os
import random
import re
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton as Btn,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

import content as C

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")


def _env_date(name: str, default: date) -> date:
    value = os.environ.get(name, "").strip()
    return date.fromisoformat(value) if value else default


BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
MONO_TOKEN = os.environ["MONO_TOKEN"].strip()
ADMIN_ID = int(os.environ["ADMIN_ID"]) if os.environ.get("ADMIN_ID", "").strip() else None
PRICE = int(os.environ.get("PRICE", "").strip() or 790)
EARLY_PRICE = int(os.environ.get("EARLY_PRICE", "").strip() or 0)
EARLY_UNTIL = _env_date("EARLY_UNTIL", date(2026, 12, 20))
SALES_UNTIL = _env_date("SALES_UNTIL", date(2027, 1, 2))
OFFER_URL = os.environ.get("OFFER_URL", "").strip() or (
    "https://telegra.ph/Dogov%D1%96r-publ%D1%96chnoi-oferti-pro-nadannya-"
    "%D1%96nformac%D1%96jno-konsultac%D1%96jnih-poslug-10-14"
)
DB_PATH = os.environ.get("DB_PATH") or ("/data/bot.db" if os.path.isdir("/data") else "bot.db")
CARDS_DIR = Path(__file__).parent / "cards"

MONO_API = "https://api.monobank.ua/api/merchant"
INVOICE_VALIDITY = 3600
POLL_INTERVAL = 10
PENDING_STATUSES = {"created", "processing", "hold"}

# ---------------------------------------------------------------- календар гри

GAME_START = date(2026, 12, 25)      # ніч 1: з 25 на 26 грудня
LETTER_YEAR = 2027
MORNING_HOUR, EVENING_HOUR, LETTER_HOUR = 9, 19, 10
NOTES_DEADLINE = datetime(2027, 1, 31, 23, 59)   # до коли можна дописати й запечатати ночі
DEFAULT_OFFSET = 120                 # Київ, UTC+2
STALE = timedelta(hours=20)          # пропущені ранки/вечори старші за це не надсилаємо (є в меню)
KYIV = timezone(timedelta(hours=2))


def night_date(n: int) -> date:
    return GAME_START + timedelta(days=n - 1)


def at(d: date, hour: int) -> datetime:
    return datetime(d.year, d.month, d.day, hour)


def night_label(n: int) -> str:
    """«25 на 26 грудня» / «31 грудня на 1 січня»."""
    a, b = night_date(n), night_date(n) + timedelta(days=1)
    if a.month == b.month:
        return f"{a.day} на {b.day} {C.MONTHS_GEN[a.month - 1]}"
    return f"{a.day} {C.MONTHS_GEN[a.month - 1]} на {b.day} {C.MONTHS_GEN[b.month - 1]}"


EVENTS: list[tuple[str, datetime]] = sorted(
    [("prologue", at(date(2026, 12, 24), EVENING_HOUR))]
    + [(f"m{n}", at(night_date(n), MORNING_HOUR)) for n in range(1, 13)]
    + [(f"e{n}", at(night_date(n), EVENING_HOUR)) for n in range(1, 13)]
    + [("closing", at(date(2027, 1, 6), LETTER_HOUR))]
    + [(f"L{m}", at(date(LETTER_YEAR, m, 1), LETTER_HOUR)) for m in range(2, 13)],
    key=lambda e: e[1],
)
EVENT_TIME = dict(EVENTS)


def kyiv_today() -> date:
    return datetime.now(KYIV).date()


def current_price() -> int:
    if EARLY_PRICE and kyiv_today() <= EARLY_UNTIL:
        return EARLY_PRICE
    return PRICE


bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
http: aiohttp.ClientSession | None = None
bot_username = ""
polling_tasks: dict[str, asyncio.Task] = {}
card_file_ids: dict[int, str] = {}
esc = html.escape

# ---------------------------------------------------------------- база даних

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.executescript(
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        paid_at INTEGER,
        tz_offset INTEGER,
        writing_night INTEGER,
        awaiting_time INTEGER NOT NULL DEFAULT 0,
        test_mode INTEGER NOT NULL DEFAULT 0,
        blocked INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS invoices (
        invoice_id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        amount INTEGER NOT NULL,
        page_url TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS draws (
        user_id INTEGER NOT NULL,
        night INTEGER NOT NULL,
        card INTEGER NOT NULL,
        drawn_at INTEGER NOT NULL,
        sealed_at INTEGER,
        PRIMARY KEY (user_id, night)
    );
    CREATE TABLE IF NOT EXISTS notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        night INTEGER NOT NULL,
        kind TEXT NOT NULL,
        text TEXT,
        file_id TEXT,
        created_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sent (
        user_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        sent_at INTEGER NOT NULL,
        PRIMARY KEY (user_id, key)
    );
    """
)
db.commit()


def get_user(user_id: int) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def ensure_user(user_id: int):
    db.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
    db.execute("UPDATE users SET blocked=0 WHERE user_id=?", (user_id,))
    db.commit()


def set_user(user_id: int, **fields):
    cols = ", ".join(f"{k}=?" for k in fields)
    db.execute(f"UPDATE users SET {cols} WHERE user_id=?", (*fields.values(), user_id))
    db.commit()


def is_paid(user_id: int) -> bool:
    u = get_user(user_id)
    return bool(u and u["paid_at"])


def local_now(u: sqlite3.Row) -> datetime:
    offset = u["tz_offset"] if u["tz_offset"] is not None else DEFAULT_OFFSET
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=offset)


def has_sent(user_id: int, key: str) -> bool:
    return db.execute("SELECT 1 FROM sent WHERE user_id=? AND key=?", (user_id, key)).fetchone() is not None


def mark_sent(user_id: int, key: str):
    db.execute("INSERT OR IGNORE INTO sent (user_id, key, sent_at) VALUES (?,?,?)", (user_id, key, int(time.time())))
    db.commit()


def get_draw(user_id: int, n: int) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM draws WHERE user_id=? AND night=?", (user_id, n)).fetchone()


def get_notes(user_id: int, n: int) -> list[sqlite3.Row]:
    return db.execute("SELECT * FROM notes WHERE user_id=? AND night=? ORDER BY id", (user_id, n)).fetchall()


def morning_open(u: sqlite3.Row, n: int) -> bool:
    return bool(u["test_mode"]) or local_now(u) >= at(night_date(n), MORNING_HOUR)


def evening_open(u: sqlite3.Row, n: int) -> bool:
    return bool(u["test_mode"]) or local_now(u) >= at(night_date(n), EVENING_HOUR)


def writing_allowed(u: sqlite3.Row) -> bool:
    return bool(u["test_mode"]) or local_now(u) <= NOTES_DEADLINE


# ---------------------------------------------------------------- допоміжне

def split_text(text: str, limit: int = 3800) -> list[str]:
    parts, buf = [], ""
    for para in text.split("\n\n"):
        while len(para) > limit:
            cut = para.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if buf:
                parts.append(buf)
                buf = ""
            parts.append(para[:cut])
            para = para[cut:].lstrip()
        candidate = f"{buf}\n\n{para}" if buf else para
        if len(candidate) > limit:
            parts.append(buf)
            buf = para
        else:
            buf = candidate
    if buf:
        parts.append(buf)
    return parts or [""]


async def send_long(chat_id: int, text: str, reply_markup=None):
    chunks = split_text(text)
    for i, chunk in enumerate(chunks):
        await bot.send_message(chat_id, chunk, reply_markup=reply_markup if i == len(chunks) - 1 else None)


async def notify_admin(text: str):
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, text)
        except Exception:
            log.exception("Не вдалося надіслати сповіщення адміну")


async def user_label(user_id: int) -> str:
    try:
        chat = await bot.get_chat(user_id)
        name = esc(" ".join(filter(None, [chat.first_name, chat.last_name])) or "")
        uname = f" @{chat.username}" if chat.username else ""
        return f"{name}{uname} (ID <code>{user_id}</code>)"
    except Exception:
        return f"ID <code>{user_id}</code>"


async def send_card(chat_id: int, card_id: int, caption: str):
    path = CARDS_DIR / f"{card_id:02d}.jpg"
    if card_id in card_file_ids:
        await bot.send_photo(chat_id, card_file_ids[card_id], caption=caption)
    elif path.exists():
        msg = await bot.send_photo(chat_id, FSInputFile(path), caption=caption)
        card_file_ids[card_id] = msg.photo[-1].file_id
    else:
        await bot.send_message(chat_id, caption)


def card_caption(card_id: int, body: str) -> str:
    card = C.CARDS[card_id]
    caption = f"🃏 <b>{esc(card['name'])}</b>\n\n{esc(body)}"
    return caption if len(caption) <= 1024 else caption[:1020] + "…"


# ---------------------------------------------------------------- клавіатури

def kb(*rows: list[Btn]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def guest_kb() -> InlineKeyboardMarkup:
    return kb(
        [Btn(text=f"✨ Приєднатися за {current_price()} грн", callback_data="buy")],
        [Btn(text="📖 Як це працює", callback_data="how")],
        [Btn(text="📄 Публічна оферта", url=OFFER_URL)],
    )


def member_kb() -> InlineKeyboardMarkup:
    return kb(
        [Btn(text="🌙 Мої ночі", callback_data="nights")],
        [Btn(text="📖 Як це працює", callback_data="how")],
        [Btn(text="🕰 Мій часовий пояс", callback_data="tzmenu")],
    )


def tz_kb() -> InlineKeyboardMarkup:
    return kb(
        [Btn(text="🇺🇦 Україна (Київ)", callback_data="tz:120")],
        [Btn(text="Польща, Німеччина, Італія, Іспанія…", callback_data="tz:60")],
        [Btn(text="Велика Британія, Португалія", callback_data="tz:0")],
        [Btn(text="Інша країна", callback_data="tz:other")],
    )


def seal_kb(n: int) -> InlineKeyboardMarkup:
    month = C.MONTHS_NOM[n - 1]
    return kb([Btn(text=f"✉️ Запечатати лист на {month}", callback_data=f"seal:{n}")])


def menu_kb() -> InlineKeyboardMarkup:
    return kb([Btn(text="🌙 Мої ночі", callback_data="nights")])


# ---------------------------------------------------------------- події гри

def morning_text(n: int) -> str:
    night = C.NIGHTS[n - 1]
    return (
        f"☀️ <b>Ранок {n}-ї ночі · {esc(night['title'])}</b>\n"
        f"<i>Ніч з {night_label(n)} · нитка {C.MONTHS_GEN[n - 1]}</i>\n\n"
        f"{esc(night['morning_task'])}\n\n"
        f"<b>Питання на день:</b>\n{esc(night['day_question'])}"
    )


async def send_morning(user_id: int, n: int):
    await send_long(user_id, morning_text(n), reply_markup=menu_kb())


async def send_evening(user_id: int, n: int):
    text = (
        f"🌙 <b>Ніч {n} відкрилась</b>\n"
        f"<i>Ніч з {night_label(n)} — вона тче нитку {C.MONTHS_GEN[n - 1]}.</i>\n\n"
        "Знайди кілька хвилин тиші й витягни свою карту."
    )
    await bot.send_message(user_id, text, reply_markup=kb([Btn(text="🃏 Витягнути карту", callback_data=f"draw:{n}")]))


async def send_parable(user_id: int, n: int, reply_markup=None):
    night = C.NIGHTS[n - 1]
    await send_long(user_id, f"📜 <b>{esc(night['parable_title'])}</b>\n\n{esc(night['parable'])}", reply_markup)


async def send_notes_prompt(user_id: int, n: int):
    night = C.NIGHTS[n - 1]
    text = (
        f"🕯 <b>Твої нотатки цієї ночі</b>\n\n{esc(night['evening_question'])}\n\n"
        "Напиши у відповідь усе, що хочеш зберегти: текст, голосове, фото — можна кількома повідомленнями. "
        f"Коли завершиш, натисни «Запечатати». Лист прийде тобі 1 {C.MONTHS_GEN[n - 1]} {LETTER_YEAR}."
    )
    await bot.send_message(user_id, text, reply_markup=seal_kb(n))


async def send_letter(user_id: int, n: int):
    draw = get_draw(user_id, n)
    if not draw or not draw["sealed_at"]:
        return
    night = C.NIGHTS[n - 1]
    intro = C.LETTER_INTRO.format(
        month_gen=C.MONTHS_GEN[n - 1], night_label=night_label(n), month_dat=C.MONTHS_DAT[n - 1]
    )
    await bot.send_message(user_id, f"✉️ <b>Лист із {n}-ї ночі</b>\n\n{esc(intro)}")
    notes = get_notes(user_id, n)
    if not notes:
        await bot.send_message(user_id, esc(C.LETTER_NO_NOTES))
    for note in notes:
        caption = esc(note["text"])[:1024] if note["text"] else None
        kind, fid = note["kind"], note["file_id"]
        if kind == "text":
            await send_long(user_id, esc(note["text"]))
        elif kind == "photo":
            await bot.send_photo(user_id, fid, caption=caption)
        elif kind == "voice":
            await bot.send_voice(user_id, fid, caption=caption)
        elif kind == "video":
            await bot.send_video(user_id, fid, caption=caption)
        elif kind == "video_note":
            await bot.send_video_note(user_id, fid)
        elif kind == "audio":
            await bot.send_audio(user_id, fid, caption=caption)
        elif kind == "document":
            await bot.send_document(user_id, fid, caption=caption)
        await asyncio.sleep(0.05)
    await send_card(user_id, draw["card"], card_caption(draw["card"], C.CARDS[draw["card"]]["month_line"]))
    outro = C.LETTER_OUTRO
    if night.get("letter_question"):
        outro = f"{outro}\n\n{night['letter_question']}"
    await bot.send_message(
        user_id, esc(outro), reply_markup=kb([Btn(text="📜 Перечитати притчу", callback_data=f"parable:{n}")])
    )


async def send_closing(user_id: int):
    lines = []
    for n in range(1, 13):
        draw = get_draw(user_id, n)
        card = C.CARDS[draw["card"]]["name"] if draw else "нитка не випрядена"
        lines.append(f"{C.MONTHS_NOM[n - 1].capitalize()} — {esc(card)}")
    await send_long(user_id, f"{esc(C.CLOSING)}\n\n" + "\n".join(lines) + f"\n\n{esc(C.CLOSING_AFTER)}")
    draw1 = get_draw(user_id, 1)
    if draw1 and draw1["sealed_at"] and not has_sent(user_id, "L1"):
        mark_sent(user_id, "L1")
        await send_letter(user_id, 1)


async def run_event(user_id: int, key: str):
    if key == "prologue":
        await send_long(user_id, f"🕯 {esc(C.PROLOGUE)}", reply_markup=menu_kb())
    elif key == "closing":
        await send_closing(user_id)
    elif key[0] == "m":
        await send_morning(user_id, int(key[1:]))
    elif key[0] == "e":
        n = int(key[1:])
        if not get_draw(user_id, n):
            await send_evening(user_id, n)
    elif key[0] == "L":
        await send_letter(user_id, int(key[1:]))


async def catch_up(user_id: int):
    """Для тих, хто приєднався пізніше: минулі події не розсилаємо, вони чекають у «Моїх ночах»."""
    u = get_user(user_id)
    now = local_now(u)
    due = [k for k, when in EVENTS if now >= when and not has_sent(user_id, k)]
    for k in due:
        mark_sent(user_id, k)
    if "prologue" in due and now < EVENT_TIME["closing"]:
        await send_long(user_id, f"🕯 {esc(C.PROLOGUE)}")
    opened = [n for n in range(1, 13) if morning_open(u, n)]
    if not opened:
        await bot.send_message(user_id, esc(C.BEFORE_START), reply_markup=member_kb())
    else:
        await bot.send_message(
            user_id,
            f"Уже відкрито ночей: {len(opened)}. Вони чекають на тебе в меню «Мої ночі» — "
            "проходь у своєму темпі, до 31 січня можна наздогнати все.",
            reply_markup=member_kb(),
        )


# ---------------------------------------------------------------- розклад

async def tick():
    users = db.execute("SELECT * FROM users WHERE paid_at IS NOT NULL AND blocked=0").fetchall()
    for u in users:
        uid = u["user_id"]
        if u["tz_offset"] is None:
            if time.time() - u["paid_at"] > 1800:  # не обрала пояс за пів години — ставимо Київ
                set_user(uid, tz_offset=DEFAULT_OFFSET, awaiting_time=0)
                await catch_up(uid)
            continue
        if u["test_mode"]:
            continue
        now = local_now(u)
        for key, when in EVENTS:
            if now < when:
                break
            if has_sent(uid, key):
                continue
            mark_sent(uid, key)
            if key[0] in "me" or key == "prologue":
                if now - when > STALE:
                    continue
            try:
                await run_event(uid, key)
            except TelegramForbiddenError:
                set_user(uid, blocked=1)
                log.info("Користувач %s заблокував бота", uid)
                break
            except Exception:
                log.exception("Подія %s для %s", key, uid)
            await asyncio.sleep(0.05)


async def scheduler():
    while True:
        try:
            await tick()
        except Exception:
            log.exception("Помилка розкладу")
        await asyncio.sleep(30)


# ---------------------------------------------------------------- monobank

async def mono_create_invoice(user_id: int, price: int) -> tuple[str, str]:
    amount = price * 100
    payload = {
        "amount": amount,
        "ccy": 980,
        "merchantPaymInfo": {
            "reference": f"{user_id}-12n-{int(time.time())}",
            "destination": "Оплата інформаційно-консультаційних послуг",
            "basketOrder": [
                {"name": "Інформаційно-консультаційні послуги", "qty": 1, "sum": amount,
                 "unit": "шт.", "code": "twelve-nights"}
            ],
        },
        "redirectUrl": f"https://t.me/{bot_username}",
        "validity": INVOICE_VALIDITY,
    }
    async with http.post(f"{MONO_API}/invoice/create", json=payload, headers={"X-Token": MONO_TOKEN}) as resp:
        data = await resp.json(content_type=None)
        if resp.status != 200 or "pageUrl" not in data:
            raise RuntimeError(f"monobank invoice/create {resp.status}: {data}")
        return data["invoiceId"], data["pageUrl"]


async def mono_status(invoice_id: str) -> str | None:
    async with http.get(
        f"{MONO_API}/invoice/status", params={"invoiceId": invoice_id}, headers={"X-Token": MONO_TOKEN}
    ) as resp:
        data = await resp.json(content_type=None)
        if resp.status != 200:
            raise RuntimeError(f"monobank invoice/status {resp.status}: {data}")
        return data.get("status")


def mark_invoice_paid(invoice_id: str) -> tuple[int, int] | None:
    cur = db.execute("UPDATE invoices SET status='success' WHERE invoice_id=? AND status!='success'", (invoice_id,))
    db.commit()
    if cur.rowcount != 1:
        return None
    row = db.execute("SELECT user_id, amount FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
    return row["user_id"], row["amount"]


async def grant_access(user_id: int):
    ensure_user(user_id)
    if not is_paid(user_id):
        set_user(user_id, paid_at=int(time.time()))
    await bot.send_message(user_id, esc(C.AFTER_PAYMENT), reply_markup=tz_kb())


async def on_paid(user_id: int, amount: int):
    await notify_admin(f"💰 Нова учасниця «12 ночей» — {amount} грн\n{await user_label(user_id)}")
    try:
        await grant_access(user_id)
    except Exception:
        log.exception("Не вдалося привітати учасницю %s", user_id)


async def check_invoice(invoice_id: str) -> str | None:
    status = await mono_status(invoice_id)
    if status == "success":
        paid = mark_invoice_paid(invoice_id)
        if paid:
            await on_paid(*paid)
    elif status in {"failure", "expired", "reversed"}:
        db.execute("UPDATE invoices SET status=? WHERE invoice_id=? AND status!='success'", (status, invoice_id))
        db.commit()
    return status


async def poll_invoice(invoice_id: str, created_at: int):
    deadline = created_at + INVOICE_VALIDITY + 120
    try:
        while time.time() < deadline:
            await asyncio.sleep(POLL_INTERVAL)
            row = db.execute("SELECT status FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
            if not row or row["status"] == "success":
                return
            try:
                status = await check_invoice(invoice_id)
            except Exception:
                log.exception("Помилка перевірки рахунку %s", invoice_id)
                continue
            if status in {"success", "expired", "reversed"}:
                return
    finally:
        polling_tasks.pop(invoice_id, None)


def start_polling(invoice_id: str, created_at: int):
    if invoice_id not in polling_tasks:
        polling_tasks[invoice_id] = asyncio.create_task(poll_invoice(invoice_id, created_at))


# ---------------------------------------------------------------- старт і меню

@dp.message(CommandStart())
async def cmd_start(message: Message):
    uid = message.from_user.id
    ensure_user(uid)
    if is_paid(uid):
        await message.answer("Ти в грі 🕯", reply_markup=member_kb())
    else:
        await send_long(uid, esc(C.ABOUT), reply_markup=guest_kb())


@dp.message(Command("myid"))
async def cmd_myid(message: Message):
    await message.answer(f"Твій Telegram ID: <code>{message.from_user.id}</code>")


@dp.callback_query(F.data == "how")
async def cb_how(cb: CallbackQuery):
    await cb.answer()
    markup = member_kb() if is_paid(cb.from_user.id) else guest_kb()
    await send_long(cb.from_user.id, esc(C.HOW_IT_WORKS), reply_markup=markup)


@dp.callback_query(F.data == "tzmenu")
async def cb_tzmenu(cb: CallbackQuery):
    await cb.answer()
    await bot.send_message(cb.from_user.id, "Де ти зараз живеш?", reply_markup=tz_kb())


@dp.callback_query(F.data.startswith("tz:"))
async def cb_tz(cb: CallbackQuery):
    uid = cb.from_user.id
    if not is_paid(uid):
        await cb.answer()
        return
    value = cb.data.split(":")[1]
    if value == "other":
        set_user(uid, awaiting_time=1)
        await cb.answer()
        await bot.send_message(uid, "Напиши, котра в тебе зараз година — наприклад, <code>14:30</code>")
        return
    await cb.answer("Збережено ✨")
    await apply_offset(uid, int(value))


async def apply_offset(uid: int, offset: int):
    first_time = get_user(uid)["tz_offset"] is None
    set_user(uid, tz_offset=offset, awaiting_time=0)
    if first_time:
        await catch_up(uid)
    else:
        await bot.send_message(uid, "Часовий пояс оновлено ✨", reply_markup=member_kb())


def offset_from_local_time(text: str) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    now = datetime.now(timezone.utc)
    diff = int(m.group(1)) * 60 + int(m.group(2)) - (now.hour * 60 + now.minute)
    diff = (diff + 12 * 60) % (24 * 60) - 12 * 60   # у межах −12…+12 год
    return round(diff / 30) * 30


# ---------------------------------------------------------------- ночі

@dp.callback_query(F.data == "nights")
async def cb_nights(cb: CallbackQuery):
    uid = cb.from_user.id
    await cb.answer()
    u = get_user(uid)
    if not u or not u["paid_at"]:
        return
    rows = []
    for n in range(1, 13):
        if not morning_open(u, n):
            continue
        draw = get_draw(uid, n)
        icon = "✉️" if draw and draw["sealed_at"] else "🃏" if draw else "🌙" if evening_open(u, n) else "☀️"
        rows.append([Btn(text=f"{icon} Ніч {n} · {C.NIGHTS[n - 1]['title']}", callback_data=f"night:{n}")])
    if not rows:
        await bot.send_message(uid, esc(C.BEFORE_START), reply_markup=member_kb())
        return
    await bot.send_message(
        uid,
        "Твої ночі 🌙\n☀️ ранок відкрито · 🌙 можна тягнути карту · 🃏 карту витягнуто · ✉️ лист запечатано",
        reply_markup=kb(*rows),
    )


@dp.callback_query(F.data.startswith("night:"))
async def cb_night(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    await cb.answer()
    u = get_user(uid)
    if not u or not u["paid_at"] or not morning_open(u, n):
        return
    draw = get_draw(uid, n)
    buttons = []
    if not evening_open(u, n):
        footer = f"Вечірня частина відкриється о {EVENING_HOUR}:00."
    elif not draw:
        footer = "Ніч уже відкрита."
        buttons.append([Btn(text="🃏 Витягнути карту", callback_data=f"draw:{n}")])
    elif not draw["sealed_at"]:
        footer = "Карту витягнуто, лист ще не запечатано."
        buttons += [
            [Btn(text="🃏 Моя карта", callback_data=f"card:{n}"), Btn(text="📜 Притча", callback_data=f"parable:{n}")],
            [Btn(text="✍️ Записати нотатки", callback_data=f"write:{n}")],
            [Btn(text=f"✉️ Запечатати лист на {C.MONTHS_NOM[n - 1]}", callback_data=f"seal:{n}")],
        ]
    else:
        footer = f"✉️ Лист запечатано — він прийде 1 {C.MONTHS_GEN[n - 1]} {LETTER_YEAR}."
        buttons.append([Btn(text="🃏 Моя карта", callback_data=f"card:{n}"),
                        Btn(text="📜 Притча", callback_data=f"parable:{n}")])
    buttons.append([Btn(text="⬅️ Усі ночі", callback_data="nights")])
    await send_long(uid, f"{morning_text(n)}\n\n<i>{footer}</i>", reply_markup=kb(*buttons))


@dp.callback_query(F.data.startswith("draw:"))
async def cb_draw(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    if not u or not u["paid_at"]:
        await cb.answer()
        return
    if not evening_open(u, n):
        await cb.answer(f"Ця ніч відкриється о {EVENING_HOUR}:00 🌙", show_alert=True)
        return
    if get_draw(uid, n):
        await cb.answer("Карту цієї ночі вже витягнуто — вона в меню «Мої ночі»", show_alert=True)
        return
    used = {r["card"] for r in db.execute("SELECT card FROM draws WHERE user_id=?", (uid,))}
    card_id = random.SystemRandom().choice([i for i in range(len(C.CARDS)) if i not in used])
    try:
        db.execute("INSERT INTO draws (user_id, night, card, drawn_at) VALUES (?,?,?,?)", (uid, n, card_id, int(time.time())))
        db.commit()
    except sqlite3.IntegrityError:  # подвійне натискання
        await cb.answer()
        return
    await cb.answer()
    set_user(uid, writing_night=n)
    await send_card(uid, card_id, card_caption(card_id, C.CARDS[card_id]["message"]))
    await asyncio.sleep(1.5)
    await send_parable(uid, n)
    await asyncio.sleep(1)
    await send_notes_prompt(uid, n)


@dp.callback_query(F.data.startswith("card:"))
async def cb_card(cb: CallbackQuery):
    uid = cb.from_user.id
    draw = get_draw(uid, int(cb.data.split(":")[1]))
    await cb.answer()
    if draw:
        await send_card(uid, draw["card"], card_caption(draw["card"], C.CARDS[draw["card"]]["message"]))


@dp.callback_query(F.data.startswith("parable:"))
async def cb_parable(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    await cb.answer()
    if get_draw(uid, n):
        await send_parable(uid, n)


@dp.callback_query(F.data.startswith("write:"))
async def cb_write(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    draw = get_draw(uid, n)
    if not draw or draw["sealed_at"]:
        await cb.answer()
        return
    if not writing_allowed(u):
        await cb.answer("Час для нотаток завершився 31 січня 🌙", show_alert=True)
        return
    await cb.answer()
    set_user(uid, writing_night=n)
    await send_notes_prompt(uid, n)


@dp.callback_query(F.data.startswith("seal"))
async def cb_seal(cb: CallbackQuery):
    uid = cb.from_user.id
    force = cb.data.startswith("seal!")
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    draw = get_draw(uid, n)
    if not u or not draw:
        await cb.answer()
        return
    if draw["sealed_at"]:
        await cb.answer(f"Лист уже запечатано — він прийде 1 {C.MONTHS_GEN[n - 1]} ✉️", show_alert=True)
        return
    if not writing_allowed(u):
        await cb.answer("Час для нотаток завершився 31 січня 🌙", show_alert=True)
        return
    if not force and not get_notes(uid, n):
        await cb.answer()
        await bot.send_message(
            uid,
            "Ти ще нічого не записала цієї ночі. Напиши кілька слів — або запечатай лист лише з картою.",
            reply_markup=kb([Btn(text="✉️ Запечатати лише з картою", callback_data=f"seal!:{n}")]),
        )
        return
    db.execute("UPDATE draws SET sealed_at=? WHERE user_id=? AND night=?", (int(time.time()), uid, n))
    db.commit()
    if u["writing_night"] == n:
        set_user(uid, writing_night=None)
    await cb.answer("Запечатано ✉️")
    await bot.send_message(
        uid,
        f"✉️ Лист запечатано. Він прийде до тебе 1 {C.MONTHS_GEN[n - 1]} {LETTER_YEAR} — "
        "разом із картою цієї ночі.",
        reply_markup=member_kb(),
    )
    # Лист, чий день уже настав (напр., січневий після завершення гри), надсилаємо одразу
    letter_due = has_sent(uid, "closing") if n == 1 else has_sent(uid, f"L{n}")
    if letter_due and not has_sent(uid, "L1" if n == 1 else f"L{n}x"):
        mark_sent(uid, "L1" if n == 1 else f"L{n}x")
        await bot.send_message(uid, f"1 {C.MONTHS_GEN[n - 1]} уже настало, тож ось твій лист одразу 🕯")
        await send_letter(uid, n)


# ---------------------------------------------------------------- команди адміна

def is_admin(message: Message) -> bool:
    return ADMIN_ID is not None and message.from_user.id == ADMIN_ID


@dp.message(Command("help"))
async def cmd_help(message: Message):
    if not is_admin(message):
        await cmd_start(message)
        return
    await message.answer(
        "<b>Команди адміністратора</b>\n"
        "/stats — скільки учасниць і як проходять ночі\n"
        "/orders — останні 15 замовлень\n"
        "/recheck — перевірити в monobank неоплачені замовлення за 2 доби\n"
        "/grant ID — видати доступ вручну (напр. подарунок); <code>/grant me</code> — собі\n"
        "/broadcast текст — надіслати повідомлення всім учасницям\n\n"
        "<b>Тестування</b>\n"
        "/test — увімкнути/вимкнути тестовий режим для себе (усі ночі відкриті, розклад не діє)\n"
        "/send ключ — надіслати собі подію: <code>prologue</code>, <code>m3</code> (ранок 3), "
        "<code>e3</code> (вечір 3), <code>closing</code>, <code>L3</code> (лист 3-ї ночі)\n"
        "/reset_me — стерти свої карти, нотатки й розсилки\n"
        "/myid — твій Telegram ID"
    )


@dp.message(Command("stats"))
async def cmd_stats(message: Message):
    if not is_admin(message):
        return
    paid = db.execute("SELECT COUNT(*) FROM users WHERE paid_at IS NOT NULL").fetchone()[0]
    blocked = db.execute("SELECT COUNT(*) FROM users WHERE paid_at IS NOT NULL AND blocked=1").fetchone()[0]
    lines = [f"<b>Учасниць:</b> {paid} (заблокували бота: {blocked})", "", "Ніч · карт · листів"]
    for n in range(1, 13):
        drawn = db.execute("SELECT COUNT(*) FROM draws WHERE night=?", (n,)).fetchone()[0]
        sealed = db.execute("SELECT COUNT(*) FROM draws WHERE night=? AND sealed_at IS NOT NULL", (n,)).fetchone()[0]
        lines.append(f"{n} · {drawn} · {sealed}")
    await message.answer("\n".join(lines))


@dp.message(Command("orders"))
async def cmd_orders(message: Message):
    if not is_admin(message):
        return
    rows = db.execute("SELECT * FROM invoices ORDER BY created_at DESC LIMIT 15").fetchall()
    if not rows:
        await message.answer("Замовлень ще немає.")
        return
    status_ua = {"pending": "⏳ очікує", "success": "✅ оплачено", "failure": "❌ помилка",
                 "expired": "⌛ прострочено", "reversed": "↩️ повернено"}
    lines = ["<b>Останні замовлення</b> (час — Київ):"]
    for r in rows:
        t = datetime.fromtimestamp(r["created_at"], KYIV).strftime("%d.%m %H:%M")
        lines.append(f"{t} · {r['amount'] // 100} грн · {status_ua.get(r['status'], r['status'])} · ID <code>{r['user_id']}</code>")
    await message.answer("\n".join(lines))


@dp.message(Command("recheck"))
async def cmd_recheck(message: Message):
    if not is_admin(message):
        return
    rows = db.execute(
        "SELECT invoice_id FROM invoices WHERE status!='success' AND created_at>?", (int(time.time()) - 2 * 86400,)
    ).fetchall()
    found = 0
    for r in rows:
        try:
            if await mono_status(r["invoice_id"]) == "success":
                paid = mark_invoice_paid(r["invoice_id"])
                if paid:
                    found += 1
                    await on_paid(*paid)
        except Exception:
            log.exception("recheck %s", r["invoice_id"])
    await message.answer(f"Перевірено замовлень: {len(rows)}. Знайдено нових оплат: {found}.")


@dp.message(Command("grant"))
async def cmd_grant(message: Message):
    if not is_admin(message):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not (parts[1].isdigit() or parts[1] == "me"):
        await message.answer("Формат: <code>/grant ID</code> або <code>/grant me</code>")
        return
    uid = message.from_user.id if parts[1] == "me" else int(parts[1])
    try:
        await grant_access(uid)
    except Exception as e:
        await message.answer(f"Не вдалося написати людині: {esc(str(e))}\nМожливо, вона ще не натискала Start у боті.")
        return
    await message.answer(f"✅ Доступ видано: {await user_label(uid)}")


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: Message):
    if not is_admin(message):
        return
    text = (message.text or "").partition(" ")[2].strip()
    if not text:
        await message.answer("Формат: <code>/broadcast текст повідомлення</code>")
        return
    ok = 0
    for r in db.execute("SELECT user_id FROM users WHERE paid_at IS NOT NULL AND blocked=0").fetchall():
        try:
            await bot.send_message(r["user_id"], esc(text))
            ok += 1
        except TelegramForbiddenError:
            set_user(r["user_id"], blocked=1)
        except Exception:
            log.exception("broadcast %s", r["user_id"])
        await asyncio.sleep(0.05)
    await message.answer(f"Надіслано: {ok}")


@dp.message(Command("test"))
async def cmd_test(message: Message):
    if not is_admin(message):
        return
    uid = message.from_user.id
    ensure_user(uid)
    u = get_user(uid)
    new = 0 if u["test_mode"] else 1
    set_user(uid, test_mode=new)
    if new and not u["paid_at"]:
        set_user(uid, paid_at=int(time.time()), tz_offset=DEFAULT_OFFSET)
    await message.answer(
        "🧪 Тестовий режим увімкнено: усі ночі відкриті, розклад для тебе не діє. Команди: /help"
        if new else "Тестовий режим вимкнено."
    , reply_markup=member_kb() if new else None)


@dp.message(Command("send"))
async def cmd_send(message: Message):
    if not is_admin(message):
        return
    key = (message.text or "").partition(" ")[2].strip()
    if key not in EVENT_TIME and key != "L1":
        await message.answer("Ключі: prologue, m1…m12, e1…e12, closing, L1…L12")
        return
    if key[0] == "L":
        await send_letter(message.from_user.id, int(key[1:]))
    else:
        await run_event(message.from_user.id, key)


@dp.message(Command("reset_me"))
async def cmd_reset_me(message: Message):
    if not is_admin(message):
        return
    uid = message.from_user.id
    for table in ("draws", "notes", "sent"):
        db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
    db.commit()
    set_user(uid, writing_night=None)
    await message.answer("Твої карти, нотатки й розсилки стерто 🧹")


# ---------------------------------------------------------------- покупка

@dp.callback_query(F.data == "buy")
async def cb_buy(cb: CallbackQuery):
    uid = cb.from_user.id
    ensure_user(uid)
    if is_paid(uid):
        await cb.answer("Ти вже в грі ✨")
        await bot.send_message(uid, "Ти вже в грі 🕯", reply_markup=member_kb())
        return
    if kyiv_today() > SALES_UNTIL:
        await cb.answer()
        await bot.send_message(uid, esc(C.SALES_CLOSED))
        return
    price = current_price()
    row = db.execute(
        "SELECT invoice_id, page_url FROM invoices WHERE user_id=? AND amount=? AND status='pending' AND created_at>? "
        "ORDER BY created_at DESC LIMIT 1",
        (uid, price * 100, int(time.time()) - INVOICE_VALIDITY + 300),
    ).fetchone()
    if row:
        invoice_id, page_url = row["invoice_id"], row["page_url"]
    else:
        try:
            invoice_id, page_url = await mono_create_invoice(uid, price)
        except Exception:
            log.exception("Не вдалося створити рахунок")
            await cb.answer("Не вдалося створити рахунок. Спробуй, будь ласка, за кілька хвилин.", show_alert=True)
            return
        now = int(time.time())
        db.execute(
            "INSERT INTO invoices (invoice_id, user_id, amount, page_url, status, created_at) VALUES (?,?,?,?, 'pending', ?)",
            (invoice_id, uid, price * 100, page_url, now),
        )
        db.commit()
        start_polling(invoice_id, now)
    await cb.answer()
    await bot.send_message(
        uid,
        f"<b>12 чарівних ночей</b> — {price} грн\n\n"
        "Натисни «Оплатити», щоб перейти на захищену сторінку оплати monobank. "
        "Після оплати бот привітає тебе в цьому чаті протягом хвилини.\n\n"
        "Посилання на оплату дійсне 1 годину.\n\n"
        f'<i>Оплата є підтвердженням приєднання до <a href="{OFFER_URL}">публічної оферти</a>.</i>',
        reply_markup=kb(
            [Btn(text=f"💳 Оплатити {price} грн", url=page_url)],
            [Btn(text="✅ Я оплатила — перевірити", callback_data=f"check:{invoice_id}")],
        ),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


@dp.callback_query(F.data.startswith("check:"))
async def cb_check(cb: CallbackQuery):
    invoice_id = cb.data.split(":", 1)[1]
    row = db.execute("SELECT user_id, status FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
    if not row or row["user_id"] != cb.from_user.id:
        await cb.answer("Рахунок не знайдено", show_alert=True)
        return
    if row["status"] == "success":
        await cb.answer("Оплату вже підтверджено ✅", show_alert=True)
        return
    try:
        status = await check_invoice(invoice_id)
    except Exception:
        log.exception("Помилка перевірки рахунку")
        await cb.answer("Не вдалося перевірити оплату. Спробуй за хвилину.", show_alert=True)
        return
    if status == "success":
        await cb.answer("Оплату підтверджено ✅")
    elif status in PENDING_STATUSES:
        await cb.answer("Оплату ще не отримано. Якщо ти щойно оплатила — зачекай хвилину.", show_alert=True)
    elif status == "failure":
        await cb.answer("Оплата не пройшла. Спробуй ще раз — можна іншою карткою.", show_alert=True)
    else:
        await cb.answer("Цей рахунок уже недійсний. Натисни «Приєднатися» ще раз.", show_alert=True)


# ---------------------------------------------------------------- повідомлення: нотатки і час

@dp.message()
async def on_message(message: Message):
    uid = message.from_user.id
    u = get_user(uid)
    if not u or not u["paid_at"]:
        await cmd_start(message)
        return
    if u["awaiting_time"]:
        offset = offset_from_local_time(message.text or "")
        if offset is None:
            await message.answer("Не вдалося розпізнати час 🙈 Напиши, будь ласка, так: <code>14:30</code>")
            return
        await apply_offset(uid, offset)
        return
    n = u["writing_night"]
    draw = get_draw(uid, n) if n else None
    if not n or not draw or draw["sealed_at"] or not writing_allowed(u):
        await message.answer(
            "Щоб записати нотатки, відкрий потрібну ніч у меню «Мої ночі» і натисни «Записати нотатки».",
            reply_markup=member_kb(),
        )
        return
    kind, text, file_id = None, message.text or message.caption, None
    if message.text:
        kind = "text"
    elif message.photo:
        kind, file_id = "photo", message.photo[-1].file_id
    elif message.voice:
        kind, file_id = "voice", message.voice.file_id
    elif message.video_note:
        kind, file_id = "video_note", message.video_note.file_id
    elif message.video:
        kind, file_id = "video", message.video.file_id
    elif message.audio:
        kind, file_id = "audio", message.audio.file_id
    elif message.document:
        kind, file_id = "document", message.document.file_id
    if not kind:
        await message.answer("Такий формат не вдасться зберегти 🙈 Надішли текст, голосове, фото чи відео.")
        return
    db.execute(
        "INSERT INTO notes (user_id, night, kind, text, file_id, created_at) VALUES (?,?,?,?,?,?)",
        (uid, n, kind, text, file_id, int(time.time())),
    )
    db.commit()
    count = len(get_notes(uid, n))
    await message.answer(
        f"✍️ Записала (у цьому листі: {count}). Можеш додати ще або запечатати.",
        reply_markup=seal_kb(n),
    )


# ---------------------------------------------------------------- запуск

async def main():
    global http, bot_username
    http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
    me = await bot.get_me()
    bot_username = me.username
    log.info("Бот @%s запущено, база: %s", bot_username, DB_PATH)

    since = int(time.time()) - INVOICE_VALIDITY - 120
    for r in db.execute(
        "SELECT invoice_id, created_at FROM invoices WHERE status IN ('pending','failure') AND created_at>?", (since,)
    ).fetchall():
        start_polling(r["invoice_id"], r["created_at"])

    asyncio.create_task(scheduler())
    try:
        await dp.start_polling(bot)
    finally:
        await http.close()


if __name__ == "__main__":
    asyncio.run(main())
