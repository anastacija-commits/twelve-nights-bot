"""Telegram-бот «12 чарівних ночей»: гра на 12 ночей з картами, притчами, банкою бажань і листами в майбутнє.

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

Розклад гри (за часом учасниці):
  24.12 19:00          пролог + банка бажань (13 бажань)
  25.12–5.01 08:45     ранок: притча, налаштування, питання дня, карта
  25.12–5.01 20:45     вечір: нотатки, бажання з банки наосліп + стихія, запечатати лист
  6.01 10:00           завершення: карти року, 13-те бажання, підсумок
  7.01 10:00           лист січня
  29.01 12:00          нагадування тим, у кого лишилися незавершені ночі
  1.02 09:00           автоматичне запечатування відкритих конвертів
  1 число 10:00        лист місяця, з лютого (нотатки, фото, карта)
  21.12.2027 19:00     усі бажання списком — тим, хто про це попросив
  останній день 19:00  конверт місяця: бажання, витягнуте наосліп
"""

import asyncio
import secrets
import calendar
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
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton as Btn,
    InputMediaPhoto,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

import collage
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
MET_API = "https://collectionapi.metmuseum.org/public/collection/v1/objects/"
HTTP_HEADERS = {"User-Agent": "twelve-nights-bot/1.0 (Telegram bot; art cards from The Met Open Access)"}

MONO_API = "https://api.monobank.ua/api/merchant"
INVOICE_VALIDITY = 3600
POLL_INTERVAL = 10
PENDING_STATUSES = {"created", "processing", "hold"}

# ---------------------------------------------------------------- календар гри

GAME_START = date(2026, 12, 25)      # ніч 1: з 25 на 26 грудня
LETTER_YEAR = 2027
WISHES_TOTAL = 13
EVENING_HOUR, LETTER_HOUR, WISH_HOUR = 19, 10, 19
MORNING = (8, 45)          # ранкове повідомлення; особистий час окремої людини: /morning
NIGHT_EVENING = (20, 45)   # вечірнє нагадування 25.12–5.01
NOTES_DEADLINE = datetime(2027, 1, 31, 23, 59)   # до коли можна наздогнати ночі
DEFAULT_OFFSET = 120                 # Київ, UTC+2
STALE = timedelta(hours=20)          # пропущені ранки/вечори старші за це не надсилаємо (є в меню)
KYIV = timezone(timedelta(hours=2))


def night_date(n: int) -> date:
    return GAME_START + timedelta(days=n - 1)


def at(d: date, hour: int, minute: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, hour, minute)


def month_last_day(m: int) -> date:
    return date(LETTER_YEAR, m, calendar.monthrange(LETTER_YEAR, m)[1])


def letter_day(n: int) -> str:
    """Коли приходить лист: січневий — 7 січня, наступного дня після завершення гри, решта — 1 числа свого місяця."""
    return f"{7 if n == 1 else 1} {C.MONTHS_GEN[n - 1]}"


def night_label(n: int) -> str:
    """«25 на 26 грудня» / «31 грудня на 1 січня»."""
    a, b = night_date(n), night_date(n) + timedelta(days=1)
    if a.month == b.month:
        return f"{a.day} на {b.day} {C.MONTHS_GEN[a.month - 1]}"
    return f"{a.day} {C.MONTHS_GEN[a.month - 1]} на {b.day} {C.MONTHS_GEN[b.month - 1]}"


# Розкриття бажання в останній день місяця. Вимкнено: бажання відпущені, як у німецькій традиції.
SHOW_WISH_REVEAL = False


def reveal_label(m: int) -> str:
    return f"{month_last_day(m).day} {C.MONTHS_GEN[m - 1]} {LETTER_YEAR}"


EVENTS: list[tuple[str, datetime]] = sorted(
    [("prologue", at(date(2026, 12, 24), EVENING_HOUR))]
    + [(f"m{n}", at(night_date(n), *MORNING)) for n in range(1, 13)]
    + [(f"e{n}", at(night_date(n), *NIGHT_EVENING)) for n in range(1, 13)]
    + [("closing", at(date(2027, 1, 6), LETTER_HOUR))]
    + [("wishlist", at(date(LETTER_YEAR, 12, 21), EVENING_HOUR))]   # ніч зимового сонцестояння
    + [("nudge", at(date(2027, 1, 29), 12))]
    + [("autoseal", at(date(2027, 2, 1), LETTER_HOUR - 1))]   # після NOTES_DEADLINE і до листа лютого
    + [(f"L{m}", at(date(LETTER_YEAR, m, 7 if m == 1 else 1), LETTER_HOUR)) for m in range(1, 13)]
    + ([(f"W{m}", at(month_last_day(m), WISH_HOUR)) for m in range(1, 13)] if SHOW_WISH_REVEAL else []),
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
card_thumbs: dict[int, bytes] = {}
picture_file_ids: dict[str, str] = {}
PICTURES = Path(__file__).with_name("assets") / "pics"
collage_busy: set[int] = set()
card_image_urls: dict[int, str | None] = {}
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
    CREATE TABLE IF NOT EXISTS wishes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        kind TEXT NOT NULL,
        text TEXT,
        file_id TEXT,
        created_at INTEGER NOT NULL,
        night INTEGER,
        drawn_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS chest_picks (
        user_id INTEGER NOT NULL,
        night INTEGER NOT NULL,
        idx INTEGER NOT NULL,
        picked_at INTEGER NOT NULL,
        PRIMARY KEY (user_id, night),
        UNIQUE (user_id, idx)
    );
    CREATE TABLE IF NOT EXISTS sent (
        user_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        sent_at INTEGER NOT NULL,
        PRIMARY KEY (user_id, key)
    );
    """
)
# Нові колонки для бази, створеної попередньою версією бота
_user_cols = {r[1] for r in db.execute("PRAGMA table_info(users)")}
if "collecting_wishes" not in _user_cols:
    db.execute("ALTER TABLE users ADD COLUMN collecting_wishes INTEGER NOT NULL DEFAULT 0")
if "wish_recall" not in _user_cols:  # 1 — надіслати всі бажання 21.12.2027, 0 — лишити таємницею, NULL — ще не обрала
    db.execute("ALTER TABLE users ADD COLUMN wish_recall INTEGER")
db.execute("""CREATE TABLE IF NOT EXISTS gifts (
    code TEXT PRIMARY KEY, note TEXT, created_at INTEGER, used_by INTEGER, used_at INTEGER)""")
if "morning_min" not in _user_cols:  # особистий час ранку, хвилини від півночі; NULL — звичайний час
    db.execute("ALTER TABLE users ADD COLUMN morning_min INTEGER")
if "past_open" not in _user_cols:  # 1 — людині відкрито минулі дні (/open); past_night — день, який зараз надолужує
    db.execute("ALTER TABLE users ADD COLUMN past_open INTEGER NOT NULL DEFAULT 0")
    db.execute("ALTER TABLE users ADD COLUMN past_night INTEGER")
if "dream_night" not in _user_cols:  # ніч, до листа якої зараз дописуємо сон
    db.execute("ALTER TABLE users ADD COLUMN dream_night INTEGER")
if "dream" not in {r[1] for r in db.execute("PRAGMA table_info(notes)")}:
    db.execute("ALTER TABLE notes ADD COLUMN dream INTEGER NOT NULL DEFAULT 0")
if "status" not in {r[1] for r in db.execute("PRAGMA table_info(sent)")}:  # ok — Telegram прийняв, fail — збій, skip — не надсилали
    db.execute("ALTER TABLE sent ADD COLUMN status TEXT")
if "element" not in {r[1] for r in db.execute("PRAGMA table_info(wishes)")}:
    db.execute("ALTER TABLE wishes ADD COLUMN element TEXT")
db.commit()

ELEMENT_KEYS = ["fire", "water", "earth", "air"]


def get_user(user_id: int) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def ensure_user(user_id: int):
    db.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
    db.execute("UPDATE users SET blocked=0 WHERE user_id=?", (user_id,))
    db.commit()


def set_user(user_id: int, **fields):
    if ("writing_night" in fields or "collecting_wishes" in fields) and "dream_night" not in fields:
        fields["dream_night"] = None  # почала писати щось інше — запис сну завершено
    if ("writing_night" in fields or "collecting_wishes" in fields) and "past_night" not in fields:
        fields["past_night"] = None   # так само з минулим днем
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


def set_sent_status(user_id: int, key: str, status: str):
    db.execute("UPDATE sent SET status=? WHERE user_id=? AND key=?", (status, user_id, key))
    db.commit()


NO_CARD = -1   # конверт запечатано без картини: учасниця її не брала


def has_card(draw: sqlite3.Row | None) -> bool:
    return bool(draw) and draw["card"] != NO_CARD


def get_draw(user_id: int, n: int) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM draws WHERE user_id=? AND night=?", (user_id, n)).fetchone()


def get_notes(user_id: int, n: int) -> list[sqlite3.Row]:
    return db.execute("SELECT * FROM notes WHERE user_id=? AND night=? ORDER BY id", (user_id, n)).fetchall()


def wish_for_night(user_id: int, n: int) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM wishes WHERE user_id=? AND night=?", (user_id, n)).fetchone()


def wishes_in_jar(user_id: int) -> list[sqlite3.Row]:
    return db.execute("SELECT * FROM wishes WHERE user_id=? AND night IS NULL ORDER BY id", (user_id,)).fetchall()


def wishes_total(user_id: int) -> int:
    return db.execute("SELECT COUNT(*) FROM wishes WHERE user_id=?", (user_id,)).fetchone()[0]


def wishes_drawn(user_id: int) -> int:
    return db.execute("SELECT COUNT(*) FROM wishes WHERE user_id=? AND night IS NOT NULL", (user_id,)).fetchone()[0]


def morning_at(u: sqlite3.Row, d: date) -> datetime:
    """Ранок цієї людини: звичайно 8:45, але можна змінити через /morning."""
    m = u["morning_min"]
    return at(d, *MORNING) if m is None else at(d, m // 60, m % 60)


def events_for(u: sqlite3.Row) -> list[tuple[str, datetime]]:
    """Розклад з урахуванням особистого часу ранку."""
    if u["morning_min"] is None:
        return EVENTS
    return sorted(((k, morning_at(u, w.date()) if k[0] == "m" else w) for k, w in EVENTS), key=lambda e: e[1])


def morning_open(u: sqlite3.Row, n: int) -> bool:
    return bool(u["test_mode"]) or local_now(u) >= morning_at(u, night_date(n))


def evening_open(u: sqlite3.Row, n: int) -> bool:
    return bool(u["test_mode"]) or local_now(u) >= at(night_date(n), *NIGHT_EVENING)


def seal_time(u: sqlite3.Row, n: int) -> datetime:
    """Лист дня n запечатується сам наступного ранку; сон дописують кнопкою."""
    return morning_at(u, night_date(n) + timedelta(days=1))


def current_night(u: sqlite3.Row) -> int | None:
    """У лист якого дня зараз іде все, що пише учасниця: від ранку цього дня до ранку наступного."""
    if u["test_mode"]:
        return u["writing_night"]
    now = local_now(u)
    for n in range(1, 13):
        if morning_at(u, night_date(n)) <= now < seal_time(u, n):
            return n
    return None


def seal_due(user_id: int, u: sqlite3.Row):
    """Тихо запечатує листи ночей, чий час минув. Порожні теж: картину чи нотатки туди вже не покласти."""
    if u["test_mode"]:
        return
    now = local_now(u)
    stamp = int(time.time())
    for n in range(1, 13):
        if now < seal_time(u, n):
            break
        draw = get_draw(user_id, n)
        if draw and draw["sealed_at"]:
            continue
        if not draw:
            db.execute("INSERT OR IGNORE INTO draws (user_id, night, card, drawn_at) VALUES (?,?,?,?)",
                       (user_id, n, NO_CARD, stamp))
        db.execute("UPDATE draws SET sealed_at=? WHERE user_id=? AND night=?", (stamp, user_id, n))
    db.commit()


def seal_now(user_id: int, n: int):
    """Для тестів: запечатати лист ночі n одразу."""
    stamp = int(time.time())
    db.execute("INSERT OR IGNORE INTO draws (user_id, night, card, drawn_at) VALUES (?,?,?,?)", (user_id, n, NO_CARD, stamp))
    db.execute("UPDATE draws SET sealed_at=? WHERE user_id=? AND night=? AND sealed_at IS NULL", (stamp, user_id, n))
    db.commit()


def catch_up_allowed(u: sqlite3.Row) -> bool:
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


async def send_stored(chat_id: int, row: sqlite3.Row):
    """Надсилає збережену нотатку чи бажання: текст, фото, голосове тощо."""
    kind, fid = row["kind"], row["file_id"]
    caption = esc(row["text"])[:1024] if row["text"] else None
    if kind == "text":
        await send_long(chat_id, esc(row["text"]))
    elif kind == "photo":
        await bot.send_photo(chat_id, fid, caption=caption)
    elif kind == "voice":
        await bot.send_voice(chat_id, fid, caption=caption)
    elif kind == "video":
        await bot.send_video(chat_id, fid, caption=caption)
    elif kind == "video_note":
        await bot.send_video_note(chat_id, fid)
    elif kind == "audio":
        await bot.send_audio(chat_id, fid, caption=caption)
    elif kind == "document":
        await bot.send_document(chat_id, fid, caption=caption)


def extract_content(message: Message) -> tuple[str | None, str | None, str | None]:
    text = message.text or message.caption
    if message.text:
        return "text", text, None
    if message.photo:
        return "photo", text, message.photo[-1].file_id
    if message.voice:
        return "voice", text, message.voice.file_id
    if message.video_note:
        return "video_note", text, message.video_note.file_id
    if message.video:
        return "video", text, message.video.file_id
    if message.audio:
        return "audio", text, message.audio.file_id
    if message.document:
        return "document", text, message.document.file_id
    return None, None, None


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


async def card_image_url(card_id: int, refresh: bool = False) -> str | None:
    """Посилання на зображення картини з відкритої колекції The Met (лише суспільне надбання)."""
    if card_id in card_image_urls and not refresh:
        return card_image_urls[card_id]
    url = None
    try:
        async with http.get(f"{MET_API}{C.CARDS[card_id]['met_id']}", headers=HTTP_HEADERS) as resp:
            data = await resp.json(content_type=None)
        if resp.status == 200 and data.get("isPublicDomain"):
            url = data.get("primaryImageSmall") or data.get("primaryImage") or None
    except Exception:
        log.exception("Met API для карти %s", card_id)
        return None  # не кешуємо збій мережі
    card_image_urls[card_id] = url
    return url


async def send_card(chat_id: int, card_id: int, caption: str):
    if card_id in card_file_ids:
        await bot.send_photo(chat_id, card_file_ids[card_id], caption=caption)
        return
    url = await card_image_url(card_id) if http else None
    if not url:
        await bot.send_message(chat_id, caption)
        return
    try:
        msg = await bot.send_photo(chat_id, url, caption=caption)
    except TelegramBadRequest:
        # Telegram не зміг сам завантажити картинку — завантажуємо й надсилаємо файлом
        async with http.get(url, headers=HTTP_HEADERS) as resp:
            data = await resp.read()
        msg = await bot.send_photo(chat_id, BufferedInputFile(data, filename="card.jpg"), caption=caption)
    card_file_ids[card_id] = msg.photo[-1].file_id


async def send_picture(chat_id: int, name: str, text: str, reply_markup=None):
    """Картинка з assets/pics із текстом. Якщо текст не влазить у підпис, іде окремо; без картинки текст однаково дійде."""
    as_caption = len(re.sub(r"<[^>]+>", "", html.unescape(text))) <= 1000
    try:
        msg = await bot.send_photo(
            chat_id, picture_file_ids.get(name) or FSInputFile(PICTURES / f"{name}.jpg"),
            caption=text if as_caption else None, reply_markup=reply_markup if as_caption else None,
        )
        if msg.photo:
            picture_file_ids[name] = msg.photo[-1].file_id
        if as_caption:
            return
    except TelegramForbiddenError:
        raise
    except Exception:
        picture_file_ids.pop(name, None)
        log.exception("Картинка %s", name)
    await send_long(chat_id, text, reply_markup=reply_markup)


async def card_input(card_id: int, download: bool = False):
    """Картина для альбому: збережений file_id, посилання або сам файл (якщо Telegram не впорався з посиланням)."""
    if card_id in card_file_ids:
        return card_file_ids[card_id]
    url = await card_image_url(card_id) if http else None
    if not url or not download:
        return url
    async with http.get(url, headers=HTTP_HEADERS) as resp:
        resp.raise_for_status()
        return BufferedInputFile(await resp.read(), filename="card.jpg")


async def send_album(chat_id: int, items: list[tuple[int, str]]):
    """Надсилає картини одним альбомом. items — пари (номер картини, підпис), не більше 10."""
    for attempt in range(3):
        media, ids = [], []
        for card_id, caption in items:
            source = await card_input(card_id, download=attempt > 0)
            if source:
                media.append(InputMediaPhoto(media=source, caption=esc(caption)))
                ids.append(card_id)
        if not media:
            break
        try:
            if len(media) == 1:  # альбом у Telegram — щонайменше дві картинки
                sent = [await bot.send_photo(chat_id, media[0].media, caption=media[0].caption)]
            else:
                sent = await bot.send_media_group(chat_id, media)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
            continue
        except TelegramBadRequest:
            log.warning("Альбом не надіслано, спроба %s", attempt + 1)
            continue
        for card_id, msg in zip(ids, sent):
            if msg.photo:
                card_file_ids[card_id] = msg.photo[-1].file_id
        return
    # Зображення недоступні — краще назви, ніж нічого
    await bot.send_message(chat_id, esc("\n".join(caption for _, caption in items)))


async def card_thumb(card_id: int) -> bytes:
    """Зменшене зображення картини для колажу."""
    if card_id not in card_thumbs:
        url = await card_image_url(card_id) if http else None
        if not url:
            raise RuntimeError(f"немає зображення для картини {card_id}")
        async with http.get(url, headers=HTTP_HEADERS) as resp:
            resp.raise_for_status()
            data = await resp.read()
        card_thumbs[card_id] = await asyncio.to_thread(collage.make_thumb, data)
    return card_thumbs[card_id]


def card_signature(card_id: int) -> str:
    card = C.CARDS[card_id]
    return f"«{card['title']}», {card['artist']}, {card['year']}"


def card_caption(card_id: int, body: str = "", extra: str = "", header: str = "Твоя картина дня") -> str:
    caption = f"🖼 <b>{esc(header)}</b>\n{esc(card_signature(card_id))}"
    if body:
        caption += f"\n\n{esc(body)}"
    if extra:
        caption += f"\n\n<i>{esc(extra)}</i>"
    return caption if len(caption) <= 1024 else caption[:1020] + "…"


def element_of(n: int) -> dict:
    return C.ELEMENTS[C.NIGHT_ELEMENTS[n - 1]]


# ---------------------------------------------------------------- клавіатури

def kb(*rows: list[Btn]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def guest_kb() -> InlineKeyboardMarkup:
    return kb(
        [Btn(text=f"✨ Приєднатись за {current_price()} грн", callback_data="buy")],
        [Btn(text="📄 Публічна оферта", url=OFFER_URL)],
    )


def member_kb() -> InlineKeyboardMarkup:
    return kb(
        [Btn(text="🫙 Банка бажань", callback_data="jar")],
        [Btn(text="📖 Як це працює", callback_data="how")],
    )


def tz_kb() -> InlineKeyboardMarkup:
    return kb(
        [Btn(text="🇺🇦 Україна (Київ)", callback_data="tz:120")],
        [Btn(text="Польща, Німеччина, Італія, Іспанія…", callback_data="tz:60")],
        [Btn(text="Велика Британія, Португалія", callback_data="tz:0")],
        [Btn(text="Інша країна", callback_data="tz:other")],
    )


def picture_row(uid: int, n: int) -> list[Btn]:
    return [Btn(text="✓ Картина дня" if has_card(get_draw(uid, n)) else "🖼 Отримати картину дня", callback_data=f"draw:{n}")]


def wish_row(uid: int, n: int) -> list[Btn]:
    """Кнопка завжди на тому самому місці: банка, недовідпущене бажання або позначка, що все зроблено."""
    wish = wish_for_night(uid, n)
    if not wish:
        return [Btn(text="🫙 Банка бажань", callback_data=f"wish:{n}")]
    if not wish["element"]:
        return [Btn(text="🫙 Кому віддати бажання", callback_data=f"relq:{n}")]
    if not has_sent(uid, f"burn{n}"):
        return [Btn(text=C.RITUAL_BUTTON[wish["element"]], callback_data=f"burn:{n}")]
    return [Btn(text="✓ Бажання відпущено", callback_data=f"wish:{n}")]


def evening_kb(uid: int, n: int, with_notes: bool = True) -> InlineKeyboardMarkup:
    rows = [[Btn(text="✍️ Записати нотатки дня", callback_data=f"write:{n}")]] if with_notes else []
    rows.append(picture_row(uid, n))
    rows.append(wish_row(uid, n))
    if SHOW_CHEST and tale_pick(uid, n) is None and chest_left(uid):
        rows.append([Btn(text="🗝 Заглянути в Скриню мудрості", callback_data=f"chest:{n}")])
    rows.append([Btn(text=f"✉️ Запечатати конверт {C.MONTHS_GEN[n - 1]}", callback_data=f"seal:{n}")])
    return kb(*rows)


def menu_kb() -> InlineKeyboardMarkup:
    return kb([Btn(text="🌙 Мої ночі", callback_data="nights")])


# ---------------------------------------------------------------- події гри

def morning_text(n: int) -> str:
    night = C.NIGHTS[n - 1]
    return (
        f"☀️ <b>{n}-й день · {esc(night['title'])}</b>\n"
        f"<i>{night_date(n).day} {C.MONTHS_GEN[night_date(n).month - 1]} · дзеркало {C.MONTHS_GEN[n - 1]} {LETTER_YEAR}</i>\n\n"
        f"{esc(night['morning_text'])}\n\n"
        f"<b>Питання дня:</b>\n{esc(night['day_question'])}"
    )


def dream_row(n: int) -> list[Btn]:
    return [Btn(text="💤 Записати сон у вчорашній лист", callback_data=f"dream:{n}")]


def morning_kb(uid: int, n: int) -> InlineKeyboardMarkup:
    rows = [[Btn(text="📖 Налаштування на день", callback_data=f"arch:{n}")]]
    rows.append([Btn(text="🖼 Моя картина дня" if has_card(get_draw(uid, n)) else "🖼 Отримати картину дня", callback_data=f"draw:{n}")])
    if n >= 2:
        rows.append(dream_row(n - 1))
    return kb(*rows)


async def send_morning(user_id: int, n: int):
    if get_user(user_id)["test_mode"]:
        set_user(user_id, writing_night=n)
    set_user(user_id, past_night=None)
    text = C.MORNING_GREETING.format(n=n, month_gen=C.MONTHS_GEN[n - 1], year=LETTER_YEAR)
    rows = [] if get_draw(user_id, n) else [[Btn(text="🖼 Отримати картину дня", callback_data=f"draw:{n}")]]
    if n >= 2:
        rows.append(dream_row(n - 1))
    await bot.send_message(user_id, esc(text), reply_markup=kb(*rows) if rows else None)


def evening_text(n: int) -> str:
    return (
        f"🌙 <b>Вечір {n}-ї ночі</b>\n"
        f"<i>Ніч з {night_label(n)} належить {C.MONTHS_DAT[n - 1]}.</i>\n\n"
        + esc(C.EVENING_NOTES.format(month_nom=C.MONTHS_NOM[n - 1], year=LETTER_YEAR))
    )


# Прикраси гри. Зараз приховані: щоб повернути, поставити True.
SHOW_CHEST = False      # Скриня мудрості
SHOW_ELEMENTS = False   # практика стихії після бажання
SHOW_PORTRAIT = False   # персональний портрет у фіналі


def chest_ready() -> list[int]:
    """Індекси історій скрині, у яких уже є текст."""
    return [i for i, t in enumerate(C.CHEST) if t.get("text", "").strip()]


def tale_pick(uid: int, n: int) -> int | None:
    row = db.execute("SELECT idx FROM chest_picks WHERE user_id=? AND night=?", (uid, n)).fetchone()
    return row["idx"] if row else None


def chest_left(uid: int) -> list[int]:
    used = {r["idx"] for r in db.execute("SELECT idx FROM chest_picks WHERE user_id=?", (uid,))}
    return [i for i in chest_ready() if i not in used]


def tale_text(idx: int) -> str:
    t = C.CHEST[idx]
    source = f"\n<i>{esc(t['source'])}</i>" if t.get("source") else ""
    return f"📜 <b>{esc(t['title'])}</b>{source}\n\n{esc(t['text'])}"


async def send_chest(user_id: int, n: int):
    await bot.send_message(
        user_id, esc(C.CHEST_INTRO), reply_markup=kb([Btn(text="🗝 Відчинити скриню", callback_data=f"chest:{n}")])
    )


async def send_tale_or_picker(user_id: int, n: int, then_evening: bool = False):
    """Показує історію ночі або пропонує відчинити скриню, якщо ще не відчиняла."""
    idx = tale_pick(user_id, n)
    if idx is not None:
        await send_long(user_id, tale_text(idx))
    elif chest_left(user_id):
        await send_chest(user_id, n)
        return
    else:
        await send_long(user_id, esc(C.TALE_MISSING))
    if then_evening:
        await asyncio.sleep(1)
        await bot.send_message(user_id, "Що ще хочеш зробити цього вечора?", reply_markup=evening_kb(user_id, n))


async def send_evening(user_id: int, n: int, with_parable: bool = True):
    """Вечірнє нагадування: нотатки, бажання, за бажанням скриня, запечатування. Будь-що в будь-якому порядку."""
    set_user(user_id, writing_night=n, collecting_wishes=0)
    if with_parable:
        text = C.EVENING_MENU.format(month_nom=C.MONTHS_NOM[n - 1], year=LETTER_YEAR)
        markup = None
        if not wish_for_night(user_id, n) and wishes_in_jar(user_id):
            text += "\n\n" + C.WISH_NIGHT_INTRO.format(text=C.WISH_NIGHTS[n - 1][1])
            markup = kb([Btn(text=C.WISH_NIGHTS[n - 1][2], callback_data=f"wish:go:{n}")])
        elif not wish_for_night(user_id, n) and wishes_total(user_id) < WISHES_TOTAL:
            text += "\n\n" + C.JAR_EMPTY_EVENING
            markup = kb([Btn(text="🫙 Наповнити банку", callback_data="jar_add")])
        await send_picture(user_id, f"night_{n}", esc(text), reply_markup=markup)
        return
    await bot.send_message(user_id, evening_text(n), reply_markup=evening_kb(user_id, n, with_notes=False))


async def send_letter(user_id: int, n: int):
    draw = get_draw(user_id, n)
    if not draw or not draw["sealed_at"]:
        return
    if not has_card(draw) and not get_notes(user_id, n):
        return  # цього дня нічого не поклали в лист: порожнього листа не надсилаємо
    night = C.NIGHTS[n - 1]
    # Січневий лист може прийти й пізніше 7 січня, якщо ніч запечатали із запізненням.
    today = f"{kyiv_today().day} {C.MONTHS_GEN[kyiv_today().month - 1]}" if n == 1 else letter_day(n)
    intro = C.LETTER_INTRO.format(
        today=today, night_label=night_label(n), month_dat=C.MONTHS_DAT[n - 1]
    )
    await send_picture(user_id, "letter", f"✉️ <b>Лист із {n}-ї ночі</b>\n\n{esc(intro)}")
    notes = get_notes(user_id, n)
    day_notes = [x for x in notes if not x["dream"]]
    dreams = [x for x in notes if x["dream"]]
    if not day_notes and not dreams:
        await bot.send_message(user_id, esc(C.LETTER_NO_NOTES if has_card(draw) else C.LETTER_EMPTY))
    for note in day_notes:
        await send_stored(user_id, note)
        await asyncio.sleep(0.05)
    if dreams:
        await bot.send_message(user_id, esc(C.LETTER_DREAM))
        for note in dreams:
            await send_stored(user_id, note)
            await asyncio.sleep(0.05)
    if has_card(draw):
        await send_card(user_id, draw["card"], card_caption(draw["card"], C.CARD_LETTER, header="Картина цього місяця"))


async def send_wish_reveal(user_id: int, n: int):
    wish = wish_for_night(user_id, n)
    if not wish:
        return
    intro = C.WISH_REVEAL.format(month_gen=C.MONTHS_GEN[n - 1], night_label=night_label(n))
    await bot.send_message(user_id, esc(intro))
    await send_stored(user_id, wish)
    await bot.send_message(user_id, esc(C.WISH_REVEAL_AFTER))


async def maybe_reveal_13th(user_id: int):
    """13-те бажання відкриваємо, коли гру завершено і всі 12 ночей отримали своє бажання."""
    if has_sent(user_id, "W13") or not has_sent(user_id, "closing"):
        return
    if wishes_drawn(user_id) < 12:
        return
    left = wishes_in_jar(user_id)
    if not left:
        return
    mark_sent(user_id, "W13")
    await bot.send_message(user_id, esc(C.WISH_13))
    for wish in left:
        await send_wish_card(user_id, wish)


async def send_wish_card(user_id: int, wish: sqlite3.Row):
    """13-те бажання на фірмовій листівці 1080×1920 для сторіс. Якщо щось не вийде, бажання однаково дійде."""
    try:
        text, photo = None, None
        if wish["kind"] == "photo":
            buf = await bot.download(wish["file_id"])
            photo = buf.read()
        elif wish["kind"] == "text":
            text = wish["text"]
        else:
            text = C.WISH_13_VOICE
        data = await asyncio.to_thread(
            collage.build_wish, text, photo, C.WISH_CARD_KICKER, C.WISH_CARD_TITLE, C.COLLAGE_FOOTER, C.WISH_CARD_PLEDGE
        )
        await bot.send_photo(user_id, BufferedInputFile(data, filename="13-bazhannia.jpg"))
        await bot.send_document(user_id, BufferedInputFile(data, filename="13-bazhannia.jpg"),
                                caption=esc(C.WISH_CARD_FILE), disable_content_type_detection=True)
        if wish["kind"] not in ("text", "photo"):
            await send_stored(user_id, wish)
    except TelegramForbiddenError:
        raise
    except Exception:
        log.exception("Листівка 13-го бажання для %s", user_id)
        await send_stored(user_id, wish)


STOPWORDS = set("""
і й та а але або чи що щоб як коли де куди звідки тому тоді там тут теж також ще вже лише тільки навіть дуже
так ні не ні́ без для від до на по за під над при про через між із зі з у в о об ось оце це цей ця ці цього цієї цих
той та те ті того тієї тих мене мені мною тебе тобі тобою його йому ним неї їй нею нас нам нами вас вам вами їх їм ними
мій моя моє мої мого моєї моїх твій твоя твоє твої свій своя своє свої себе собі собою
я ти він вона воно ми ви вони був була було були буде будуть бути є була б би би ж же ну от аж хоч хоча
який яка яке які якої якого яких весь вся все всі всього всієї всіх сьогодні вчора завтра день дня дні днів
дуже трохи багато мало більше менше можна треба потрібно хочу хочеться було знову просто зараз потім
""".split())

EMOTIONS = [
    ("радості", ("радіс", "радо", "щаст", "весел", "тішу", "тішил", "втіх")),
    ("спокою", ("спок", "тиш", "умиротв", "гармоні")),
    ("вдячності", ("вдячн", "дякую", "дякувал")),
    ("любові й тепла", ("люб", "ніжн", "тепл", "обійм")),
    ("втоми", ("втом", "висна", "виснаж", "змуч", "сонн")),
    ("тривоги", ("трив", "хвилюв", "страх", "боюс", "боял", "напруж")),
    ("смутку", ("сум", "сльоз", "плак", "плач", "туг")),
    ("злості й роздратування", ("злі", "злост", "злюс", "роздрат", "бісил", "бішу", "гнів")),
    ("надії", ("наді", "мрі", "віру", "вірю")),
    ("легкості й свободи", ("легк", "вільн", "свобод", "простор")),
]


def build_portrait(user_id: int) -> str | None:
    """Персональний підсумок гри з того, що учасниця сама записала. Без оцінок і діагнозів."""
    draws = db.execute("SELECT * FROM draws WHERE user_id=? ORDER BY night", (user_id,)).fetchall()
    notes = db.execute("SELECT * FROM notes WHERE user_id=?", (user_id,)).fetchall()
    if not draws and not notes:
        return None
    sealed = sum(1 for d in draws if d["sealed_at"])
    nights = len({d["night"] for d in draws} | {x["night"] for x in notes})
    parts = [f"Ти пройшла {nights} з 12 ночей і запечатала {sealed} {'конверт' if sealed == 1 else 'конверти' if 2 <= sealed <= 4 else 'конвертів'}."]

    words_by_night: dict[int, int] = {}
    counts: dict[str, int] = {}
    emo: dict[str, int] = {}
    for x in notes:
        if not x["text"]:
            continue
        tokens = re.findall(r"[а-щьюяґєіїʼ'’-]+", x["text"].lower())
        words_by_night[x["night"]] = words_by_night.get(x["night"], 0) + len(tokens)
        for t in tokens:
            t = t.strip("-'’ʼ")
            for name, stems in EMOTIONS:
                if t.startswith(stems):
                    emo[name] = emo.get(name, 0) + 1
            if len(t) >= 5 and t not in STOPWORDS:
                counts[t] = counts.get(t, 0) + 1

    top = [w for w, c in sorted(counts.items(), key=lambda kv: -kv[1]) if c >= 2][:3]
    if top:
        parts.append("Слова, які найчастіше поверталися у твоїх нотатках: " + ", ".join(f"«{w}»" for w in top) + ". Можливо, вони про те, що для тебе зараз найважливіше.")
    top_emo = [name for name, c in sorted(emo.items(), key=lambda kv: -kv[1])][:2]
    if top_emo:
        parts.append("Найбільше в твоїх записах було " + " і ".join(top_emo) + ".")
    if words_by_night and len(words_by_night) >= 2:
        n = max(words_by_night, key=words_by_night.get)
        parts.append(f"Найбільше слів ти написала в ніч, що належить {C.MONTHS_DAT[n - 1]}. Схоже, тоді щось важливе просилося назовні. Перечитай цей лист {letter_day(n)} особливо уважно.")
    photos = sum(1 for x in notes if x["kind"] in ("photo", "video", "video_note"))
    voices = sum(1 for x in notes if x["kind"] in ("voice", "audio"))
    if photos >= 2:
        parts.append(f"Ти зберегла {photos} фото й відео: ти вмієш ловити мить очима.")
    if voices >= 2:
        parts.append(f"А ще {voices} голосових: твій голос теж чекатиме на тебе в листах.")
    seen: dict[int, list[int]] = {}
    for d in draws:
        if has_card(d):
            seen.setdefault(d["card"], []).append(d["night"])
    for card, ns in seen.items():
        if len(ns) >= 2:
            months = " і ".join(C.MONTHS_DAT[k - 1] for k in ns[:2])
            parts.append(f"Картина «{C.CARDS[card]['title']}» приходила до тебе двічі, у ночі, що належать {months}. Можливо, в ній є підказка, до якої варто повернутися.")
            break
    if not any(x["text"] for x in notes):
        parts.append("Ти проходила ці ночі здебільшого мовчки. Іноді тиша каже більше за слова, і твої картини збережуть цей рік за тебе.")
    return "\n\n".join(parts)


def progress(user_id: int) -> tuple[int, int, list[list[Btn]]]:
    """Скільки бажань відпущено і кнопки до ночей, де бажання ще чекає."""
    released = 0
    rows = []
    for n in range(1, 13):
        if wish_for_night(user_id, n):
            released += 1
        elif wishes_in_jar(user_id):
            rows.append([Btn(text=f"✨ Відпустити бажання {C.MONTHS_GEN[n - 1]}", callback_data=f"wish:{n}")])
    return 0, released, rows[:3]


async def send_progress(user_id: int, template: str):
    sealed, released, rows = progress(user_id)
    if not rows:
        return
    text = template.format(sealed=sealed, released=released)
    if released < 12:
        text += f"\n\n{C.PROGRESS_WISH_13}"
    await bot.send_message(user_id, esc(text), reply_markup=kb(*rows))


async def send_nudge(user_id: int):
    u = get_user(user_id)
    if u and catch_up_allowed(u):
        await send_progress(user_id, C.PROGRESS_NUDGE)


async def autoseal(user_id: int) -> bool:
    """Після 31 січня запечатуємо відкриті конверти, де є картина або нотатки, щоб листи не загубилися."""
    months = []
    for n in range(1, 13):
        draw = get_draw(user_id, n)
        if (draw and draw["sealed_at"]) or not (draw or get_notes(user_id, n)):
            continue
        now = int(time.time())
        if not draw:  # нотатки є, а картину не брали — запечатуємо без картини
            db.execute("INSERT INTO draws (user_id, night, card, drawn_at) VALUES (?,?,?,?)", (user_id, n, NO_CARD, now))
        db.execute("UPDATE draws SET sealed_at=? WHERE user_id=? AND night=?", (now, user_id, n))
        months.append(n)
    db.commit()
    set_user(user_id, writing_night=None)
    if not months:
        return False
    await bot.send_message(user_id, esc(C.AUTOSEALED.format(months=", ".join(C.MONTHS_NOM[n - 1] for n in months))))
    if 1 in months and has_sent(user_id, "L1") and not has_sent(user_id, "L1x"):
        mark_sent(user_id, "L1x")
        await send_letter(user_id, 1)
    return True


async def release_leftover_wishes(user_id: int):
    """1 лютого: бажання, які так і не дісталися своїм ночам, відпускаємо тихо, щоб тринадцяте таки прийшло."""
    if has_sent(user_id, "W13") or wishes_total(user_id) < WISHES_TOTAL:
        return
    rnd = random.SystemRandom()
    released = 0
    for n in range(1, 13):
        jar = wishes_in_jar(user_id)
        if len(jar) <= 1:
            break
        if wish_for_night(user_id, n):
            continue
        wish = rnd.choice(jar)
        db.execute("UPDATE wishes SET night=?, drawn_at=?, element=? WHERE id=?",
                   (n, int(time.time()), C.WISH_NIGHTS[n - 1][0], wish["id"]))
        mark_sent(user_id, f"burn{n}")
        released += 1
    db.commit()
    if released:
        await bot.send_message(user_id, esc(C.WISHES_RELEASED_QUIETLY))
    await maybe_reveal_13th(user_id)


def collage_row() -> list[Btn]:
    return [Btn(text=C.COLLAGE_BUTTON, callback_data="collage")]


@dp.callback_query(F.data == "collage")
async def cb_collage(cb: CallbackQuery):
    uid = cb.from_user.id
    draws = [(n, get_draw(uid, n)) for n in range(1, 13)]
    draws = [(n, d) for n, d in draws if has_card(d)]
    if not is_paid(uid) or not draws:
        await cb.answer()
        return
    if uid in collage_busy:
        await cb.answer("Уже складаю, ще мить ✨")
        return
    collage_busy.add(uid)
    try:
        await cb.answer("Складаю колаж ✨")
        await bot.send_chat_action(uid, "upload_photo")
        try:
            pictures = []
            for n, d in draws:
                for attempt in range(2):
                    try:
                        pictures.append((C.MONTHS_NOM[n - 1], await card_thumb(d["card"])))
                        break
                    except Exception:  # одна недоступна картина не має зірвати весь колаж
                        log.exception("Колаж: картина %s, спроба %s", d["card"], attempt + 1)
            if not pictures:
                raise RuntimeError("жодної картини не завантажено")
            data = await asyncio.to_thread(
                collage.build, pictures, C.COLLAGE_TITLE, C.COLLAGE_FOOTER
            )
        except Exception:
            log.exception("Колаж для %s", uid)
            await bot.send_message(uid, esc(C.COLLAGE_FAILED), reply_markup=kb(collage_row()))
            return
        # Фото зручно переглянути, але Telegram його стискає, тому додаємо й файл
        await bot.send_photo(uid, BufferedInputFile(data, filename="mij-2027.jpg"), caption=esc(C.COLLAGE_READY))
        await bot.send_document(uid, BufferedInputFile(data, filename="mij-2027.jpg"), caption=esc(C.COLLAGE_FILE),
                                disable_content_type_detection=True)
    finally:
        collage_busy.discard(uid)


async def send_closing(user_id: int):
    draws = [(n, get_draw(user_id, n)) for n in range(1, 13)]
    pictures = [(d["card"], f"{C.MONTHS_NOM[n - 1].capitalize()} · {card_signature(d['card'])}") for n, d in draws if has_card(d)]
    if pictures:
        await send_long(user_id, esc(C.CLOSING))
        for i in range(0, len(pictures), 6):
            try:
                await send_album(user_id, pictures[i:i + 6])
            except TelegramForbiddenError:
                raise
            except Exception:
                log.exception("Картини року для %s", user_id)
            await asyncio.sleep(1)
        await bot.send_message(user_id, esc(C.COLLAGE_OFFER), reply_markup=kb(collage_row()))
    else:
        await send_long(user_id, esc(C.CLOSING_NO_PICTURES))
    all_done = not progress(user_id)[2]
    if all_done:
        await bot.send_message(user_id, esc(C.PROGRESS_DONE))
    portrait = build_portrait(user_id) if SHOW_PORTRAIT else None
    if portrait:
        await asyncio.sleep(1.5)
        await send_long(user_id, f"🌿 <b>{esc(C.PORTRAIT_TITLE)}</b>\n\n{esc(portrait)}")
    await asyncio.sleep(1.5)
    await maybe_reveal_13th(user_id)
    await send_long(user_id, esc(C.CLOSING_AFTER))
    await bot.send_message(user_id, esc(C.DREAM_LAST), reply_markup=kb(dream_row(12)))
    if not all_done:
        await asyncio.sleep(1.5)
        await send_progress(user_id, C.PROGRESS_LEFT)


async def send_prologue(user_id: int):
    await send_picture(user_id, "prologue", f"🌙 {esc(C.PROLOGUE)}")
    await start_collecting(user_id)


def waiting_nights(user_id: int) -> list[int]:
    """Дні, що вже настали, а бажання для них ще не відпущене."""
    u = get_user(user_id)
    return [n for n in range(1, 13) if morning_open(u, n) and not wish_for_night(user_id, n)] if catch_up_allowed(u) else []


async def send_jar_full(user_id: int):
    """Банку наповнено. Якщо учасниця ще не обирала, питаємо, чи нагадати про бажання на зимове сонцестояння."""
    waiting = waiting_nights(user_id) if wishes_in_jar(user_id) else []
    text = C.WISHES_FULL_LATE if get_user(user_id) and morning_open(get_user(user_id), 1) else C.WISHES_FULL
    markup = kb(*[[Btn(text=f"✨ Відпустити бажання {C.MONTHS_GEN[n - 1]}", callback_data=f"wish:{n}")] for n in waiting[:3]]) if waiting else None
    if get_user(user_id)["wish_recall"] is not None:
        await bot.send_message(user_id, esc(text), reply_markup=markup or member_kb())
        return
    await bot.send_message(user_id, esc(text), reply_markup=markup)
    await bot.send_message(user_id, esc(C.RECALL_ASK), reply_markup=kb(
        [Btn(text=C.RECALL_YES_BUTTON, callback_data="recall:1")],
        [Btn(text=C.RECALL_NO_BUTTON, callback_data="recall:0")],
    ))


async def send_wishlist(user_id: int):
    """Усі бажання одним списком; фото й голосові — слідом, з тим самим номером."""
    u = get_user(user_id)
    wishes = db.execute("SELECT * FROM wishes WHERE user_id=? ORDER BY id", (user_id,)).fetchall()
    if not u or not u["wish_recall"] or not wishes:
        return
    names = {"photo": "фото", "voice": "голосове", "video_note": "відео"}
    lines = []
    for i, w in enumerate(wishes, 1):
        media = "" if w["kind"] == "text" else f"({names.get(w['kind'], 'файл')} нижче)"
        lines.append(f"{i}. " + " ".join(x for x in (w["text"] or "", media) if x))
    await send_picture(user_id, "solstice", esc(C.RECALL_LETTER))
    await send_long(user_id, esc("\n\n".join(lines)))
    for i, w in enumerate(wishes, 1):
        if w["kind"] != "text":
            await bot.send_message(user_id, f"Бажання {i}:")
            await send_stored(user_id, w)
            await asyncio.sleep(0.05)


@dp.callback_query(F.data.startswith("recall:"))
async def cb_recall(cb: CallbackQuery):
    uid = cb.from_user.id
    if not is_paid(uid):
        await cb.answer()
        return
    recall = int(cb.data.split(":")[1] == "1")
    set_user(uid, wish_recall=recall)
    await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    if recall and has_sent(uid, "wishlist"):  # передумала вже після 21 грудня
        await send_wishlist(uid)
        return
    await bot.send_message(
        uid, esc(f"{C.RECALL_YES if recall else C.RECALL_NO}\n\n{C.RECALL_CHANGE}"), reply_markup=member_kb()
    )


async def start_collecting(user_id: int):
    have = wishes_total(user_id)
    if have >= WISHES_TOTAL:
        await send_jar_full(user_id)
        return
    set_user(user_id, collecting_wishes=int(time.time()))   # час останньої дії: див. filling_now
    if have == 0:
        await send_picture(user_id, "jar", f"{esc(C.WISHES_INTRO)}\n\n<b>Надішли перше бажання 👇</b>")
    else:
        await bot.send_message(user_id, f"🫙 У банці вже {have} з {WISHES_TOTAL}. Надішли наступне бажання 👇")


async def run_event(user_id: int, key: str):
    if key == "prologue":
        await send_prologue(user_id)
    elif key == "closing":
        await send_closing(user_id)
    elif key == "nudge":
        await send_nudge(user_id)
    elif key == "wishlist":
        await send_wishlist(user_id)
    elif key == "autoseal":
        await release_leftover_wishes(user_id)
    elif key[0] == "m":
        await send_morning(user_id, int(key[1:]))
    elif key[0] == "e":
        await send_evening(user_id, int(key[1:]))
    elif key[0] == "L":
        await send_letter(user_id, int(key[1:]))
    elif key[0] == "W":
        await send_wish_reveal(user_id, int(key[1:]))


async def catch_up(user_id: int):
    """Для тих, хто приєднався пізніше: минулі події не розсилаємо, вони чекають у «Моїх ночах»."""
    u = get_user(user_id)
    now = local_now(u)
    due = [k for k, when in events_for(u) if now >= when and not has_sent(user_id, k)]
    for k in due:
        mark_sent(user_id, k)
        set_sent_status(user_id, k, "skip")
    opened = [n for n in range(1, 13) if morning_open(u, n)]
    if "prologue" in due and not opened:
        await send_picture(user_id, "prologue", f"🌙 {esc(C.PROLOGUE)}")
    if not opened and "prologue" not in due:
        await bot.send_message(
            user_id,
            esc(C.BEFORE_START),
            reply_markup=kb(
                [Btn(text="🫙 Наповнити банку бажань", callback_data="jar_add")],
                [Btn(text="📖 Як це працює", callback_data="how")],
            ),
        )
        return
    if opened:
        seal_due(user_id, get_user(user_id))
        n = len(opened)
        text = C.LATE_JOIN.format(n=n) + "\n\n" + (C.LATE_JOIN_EVENING if evening_open(u, n) else C.LATE_JOIN_DAY)
        await bot.send_message(user_id, esc(text), reply_markup=kb(picture_row(user_id, n)))
    if "prologue" in due and now < EVENT_TIME["closing"]:
        await start_collecting(user_id)


# ---------------------------------------------------------------- розклад

send_tries: dict[tuple[int, str], int] = {}


def requeue_interrupted():
    """Бот перезапустили між позначкою і надсиланням: такі ранки й вечори надсилаємо знову."""
    db.execute("DELETE FROM sent WHERE status IS NULL AND sent_at>? AND (key GLOB 'm[0-9]*' OR key GLOB 'e[0-9]*' OR key='prologue')",
               (int(time.time()) - 180,))
    db.commit()


def filling_now(u: sqlite3.Row) -> bool:
    """Людина саме записує бажання (остання дія менш ніж 10 хвилин тому)."""
    return time.time() - (u["collecting_wishes"] or 0) < 600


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
        seal_due(uid, u)
        now = local_now(u)
        for key, when in events_for(u):
            if now < when:
                break
            if has_sent(uid, key):
                continue
            if key[0] == "e" and filling_now(get_user(uid)):
                break  # вечірнє повідомлення прийде, щойно банку дозаповнять: інакше бажання стали б нотатками
            mark_sent(uid, key)
            if (key[0] in "me" or key == "prologue") and now - when > STALE:
                set_sent_status(uid, key, "skip")
                continue
            try:
                await run_event(uid, key)
                set_sent_status(uid, key, "ok")
            except TelegramForbiddenError:
                set_sent_status(uid, key, "fail")
                set_user(uid, blocked=1)
                log.info("Користувач %s заблокував бота", uid)
                break
            except Exception:
                set_sent_status(uid, key, "fail")
                log.exception("Подія %s для %s", key, uid)
                # ранок, вечір і пролог — одне повідомлення, тож після збою пробуємо ще: до 5 разів, раз на 30 с
                tries = send_tries[(uid, key)] = send_tries.get((uid, key), 0) + 1
                if tries < 5 and (key[0] in "me" or key == "prologue"):
                    db.execute("DELETE FROM sent WHERE user_id=? AND key=?", (uid, key))
                    db.commit()
                    break  # наступні події цієї людини — після повторної спроби
            await asyncio.sleep(0.05)


async def scheduler():
    requeue_interrupted()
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
    await notify_admin(f"💰 Нова учасниця «12 ночей» — {amount // 100} грн\n{await user_label(user_id)}")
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
    arg = (message.text or "").split(maxsplit=1)[1:] 
    if arg and arg[0].startswith("gift_"):
        await redeem_gift(message, arg[0][5:])
        return
    if is_paid(uid):
        await message.answer("Ти в грі 🌙", reply_markup=member_kb())
    else:
        await send_picture(uid, "welcome", C.ABOUT, reply_markup=guest_kb())


async def redeem_gift(message: Message, code: str):
    """Подарункове посилання: одноразове, відкриває гру й вітає особливими словами."""
    uid = message.from_user.id
    gift = db.execute("SELECT * FROM gifts WHERE code=?", (code,)).fetchone()
    if not gift:
        await message.answer(esc(C.GIFT_UNKNOWN))
        await send_picture(uid, "welcome", C.ABOUT, reply_markup=guest_kb())
        return
    if gift["used_by"] and gift["used_by"] != uid:
        await message.answer(esc(C.GIFT_USED))
        if not is_paid(uid):
            await send_picture(uid, "welcome", C.ABOUT, reply_markup=guest_kb())
        return
    if is_paid(uid) and not gift["used_by"]:
        await message.answer("Ти вже в грі 🌙 Цей подарунок можна передати комусь іншому.", reply_markup=member_kb())
        return
    if gift["used_by"] == uid:
        await message.answer("Ти в грі 🌙", reply_markup=member_kb())
        return
    db.execute("UPDATE gifts SET used_by=?, used_at=? WHERE code=? AND used_by IS NULL", (uid, int(time.time()), code))
    db.commit()
    await send_picture(uid, "welcome", esc(gift["note"] or C.GIFT_WELCOME))
    await asyncio.sleep(1.5)
    await notify_admin(f"🎁 Подарунок активовано\n{await user_label(uid)}")
    await grant_access(uid)


@dp.message(Command("gift"))
async def cmd_gift(message: Message):
    """/gift — одне посилання; /gift 5 — п'ять; /gift 1 Текст — посилання з власним привітанням."""
    if not is_admin(message):
        return
    parts = (message.text or "").split(maxsplit=2)
    count, note = 1, None
    if len(parts) >= 2 and parts[1].isdigit():
        count = max(1, min(30, int(parts[1])))
        note = parts[2].strip() if len(parts) > 2 else None
    elif len(parts) >= 2:
        note = (message.text or "").split(maxsplit=1)[1].strip()
    links = []
    for _ in range(count):
        code = secrets.token_urlsafe(6).replace("-", "x").replace("_", "y")
        db.execute("INSERT INTO gifts (code, note, created_at) VALUES (?,?,?)", (code, note, int(time.time())))
        links.append(f"https://t.me/{bot_username}?start=gift_{code}")
    db.commit()
    head = "🎁 Подарункові посилання. Кожне спрацює для однієї людини:" if count > 1 else "🎁 Подарункове посилання для однієї людини:"
    tail = "\n\nПривітання: власне ✍️" if note else "\n\nПривітання: стандартне подарункове (/gift_text, щоб подивитися)"
    await message.answer(head + "\n\n" + "\n".join(links) + tail, disable_web_page_preview=True)


@dp.message(Command("gift_text"))
async def cmd_gift_text(message: Message):
    if is_admin(message):
        await message.answer(esc(C.GIFT_WELCOME))


@dp.message(Command("gifts"))
async def cmd_gifts(message: Message):
    if not is_admin(message):
        return
    rows = db.execute("SELECT * FROM gifts ORDER BY created_at DESC LIMIT 30").fetchall()
    if not rows:
        await message.answer("Подарунків ще немає. Створити: /gift")
        return
    lines = ["<b>Подарунки</b> (останні 30)"]
    for g in rows:
        who = await user_label(g["used_by"]) if g["used_by"] else "ще не активовано"
        lines.append(f"<code>{g['code']}</code> · {who}")
    await send_long(message.chat.id, "\n".join(lines))


@dp.message(Command("myid"))
async def cmd_myid(message: Message):
    await message.answer(f"Твій Telegram ID: <code>{message.from_user.id}</code>")


@dp.callback_query(F.data == "how")
async def cb_how(cb: CallbackQuery):
    await cb.answer()
    if is_paid(cb.from_user.id):  # часовий пояс змінюють рідко, тож кнопка живе тут, а не в головному меню
        markup = kb(
            [Btn(text="🫙 Банка бажань", callback_data="jar")],
            [Btn(text="🕰 Змінити часовий пояс", callback_data="tzmenu")],
        )
    else:
        markup = guest_kb()
    await send_long(cb.from_user.id, C.HOW_IT_WORKS, reply_markup=markup)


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
        await bot.send_message(uid, "Напиши, котра в тебе зараз година, наприклад <code>14:30</code>")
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


# ---------------------------------------------------------------- банка бажань

@dp.callback_query(F.data == "jar")
async def cb_jar(cb: CallbackQuery):
    uid = cb.from_user.id
    await cb.answer()
    u = get_user(uid)
    if not u or not u["paid_at"]:
        return
    total, drawn = wishes_total(uid), wishes_drawn(uid)
    in_jar = total - drawn
    text = f"🫙 <b>Банка бажань</b>\n\nУсього бажань: {total} з {WISHES_TOTAL}\nУ банці: {in_jar}\nУ конвертах місяців: {drawn}"
    rows = []
    # Ночі, які вже настали, а бажання для них ще не відпущене: кнопки просто тут, без пошуку по меню
    waiting = [n for n in range(1, 13) if morning_open(u, n) and not wish_for_night(uid, n)]
    if waiting and in_jar and catch_up_allowed(u):
        text += "\n\n✨ Чекають на своє бажання: " + ", ".join(C.MONTHS_NOM[n - 1] for n in waiting) + "."
        for n in waiting[:3]:
            rows.append([Btn(text=f"✨ Відпустити бажання {C.MONTHS_GEN[n - 1]}", callback_data=f"wish:{n}")])
    if total < WISHES_TOTAL:
        rows.append([Btn(text="➕ Додати бажання", callback_data="jar_add")])
    if total and not drawn:
        rows.append([Btn(text="🔄 Переписати всі бажання", callback_data="jar_reset")])
    if total:
        if u["wish_recall"]:
            text += "\n\n💌 21 грудня 2027 року, в ніч зимового сонцестояння, всі бажання повернуться до тебе."
            rows.append([Btn(text=C.RECALL_NO_BUTTON, callback_data="recall:0")])
        else:
            if u["wish_recall"] == 0:
                text += "\n\n🌬 Бажання лишаться таємницею."
            rows.append([Btn(text=C.RECALL_YES_BUTTON, callback_data="recall:1")])
    await bot.send_message(uid, text, reply_markup=kb(*rows) if rows else None)


@dp.callback_query(F.data == "jar_add")
async def cb_jar_add(cb: CallbackQuery):
    await cb.answer()
    if is_paid(cb.from_user.id):
        await start_collecting(cb.from_user.id)


@dp.callback_query(F.data == "tonote")
async def cb_tonote(cb: CallbackQuery):
    """Досить бажань на зараз: наступне повідомлення піде в лист дня."""
    uid = cb.from_user.id
    await cb.answer()
    if not is_paid(uid):
        return
    set_user(uid, collecting_wishes=0)
    n = current_night(get_user(uid))
    if n:
        await bot.send_message(uid, esc(C.TO_NOTE.format(month_nom=C.MONTHS_NOM[n - 1])))


@dp.callback_query(F.data == "jar_reset")
async def cb_jar_reset(cb: CallbackQuery):
    uid = cb.from_user.id
    if not is_paid(uid) or wishes_drawn(uid):
        await cb.answer("Перші бажання вже відпущено, тому переписати банку не можна", show_alert=True)
        return
    await cb.answer()
    db.execute("DELETE FROM wishes WHERE user_id=?", (uid,))
    db.commit()
    await start_collecting(uid)


@dp.callback_query(F.data.startswith("wish:"))
async def cb_wish(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[-1])
    u = get_user(uid)
    if not u or not u["paid_at"]:
        await cb.answer()
        return
    if not morning_open(u, n):
        await cb.answer("Цей день ще не настав 🌙", show_alert=True)
        return
    if wish_for_night(uid, n):
        await cb.answer(f"Бажання для {C.MONTHS_GEN[n - 1]} вже відпущено ✨", show_alert=True)
        return
    if not catch_up_allowed(u):
        await cb.answer("Час гри завершився 31 січня 🌙", show_alert=True)
        return
    jar = wishes_in_jar(uid)
    if not jar:
        await cb.answer()
        await bot.send_message(
            uid, esc(C.WISHES_EMPTY), reply_markup=kb([Btn(text="➕ Покласти бажання в банку", callback_data="jar_add")])
        )
        return
    element, line, button = C.WISH_NIGHTS[n - 1]
    if not cb.data.startswith("wish:go:"):
        await cb.answer()
        await bot.send_message(
            uid, esc(C.WISH_NIGHT_INTRO.format(text=line)),
            reply_markup=kb([Btn(text=button, callback_data=f"wish:go:{n}")]),
        )
        return
    wish = random.SystemRandom().choice(jar)
    cur = db.execute(
        "UPDATE wishes SET night=?, drawn_at=?, element=? WHERE id=? AND night IS NULL",
        (n, int(time.time()), element, wish["id"]),
    )
    db.commit()
    if cur.rowcount != 1 or wish_for_night(uid, n)["id"] != wish["id"]:
        await cb.answer()
        return
    await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await play_release(uid, n)
    # Якщо день розкриття вже минув (наздоганяння), відкриваємо конверт одразу
    if SHOW_WISH_REVEAL and has_sent(uid, f"W{n}") and not has_sent(uid, f"W{n}x"):
        mark_sent(uid, f"W{n}x")
        await send_wish_reveal(uid, n)
    await maybe_reveal_13th(uid)


async def send_release_question(uid: int, n: int):
    question, options = C.WISH_RELEASE[n - 1]
    rows = [[Btn(text=label, callback_data=f"rel:{n}:{key}")] for key, label in zip(ELEMENT_KEYS, options)]
    await bot.send_message(uid, esc(C.WISH_RELEASE_INTRO.format(question=question)), reply_markup=kb(*rows))


@dp.callback_query(F.data.startswith("relq:"))
async def cb_release_q(cb: CallbackQuery):
    n = int(cb.data.split(":")[1])
    await cb.answer()
    w = wish_for_night(cb.from_user.id, n)
    if w and not w["element"]:
        await send_release_question(cb.from_user.id, n)


@dp.callback_query(F.data.startswith("rel:"))
async def cb_release(cb: CallbackQuery):
    uid = cb.from_user.id
    _, n, key = cb.data.split(":")
    n = int(n)
    wish = wish_for_night(uid, n)
    if not wish or key not in ELEMENT_KEYS:
        await cb.answer()
        return
    if wish["element"]:
        await cb.answer("Це бажання вже відпущено ✨")
        return
    db.execute("UPDATE wishes SET element=? WHERE id=?", (key, wish["id"]))
    db.commit()
    await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    label = C.WISH_RELEASE[n - 1][1][ELEMENT_KEYS.index(key)]
    await bot.send_message(
        uid, esc(C.WISH_CHOSEN.format(label=label)),
        reply_markup=kb([Btn(text=C.RITUAL_BUTTON[key], callback_data=f"burn:{n}")]),
    )


RITUAL_DELAY = 0.7


@dp.callback_query(F.data.startswith("burn:"))
async def cb_burn(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    wish = wish_for_night(uid, n)
    if not wish or not wish["element"]:
        await cb.answer()
        return
    if has_sent(uid, f"burn{n}"):
        await cb.answer("Це бажання вже летить ✨")
        return
    await cb.answer()
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await play_release(uid, n)


async def play_release(uid: int, n: int):
    """Маленька анімація відпускання бажання і фінальні слова стихії."""
    wish = wish_for_night(uid, n)
    if not wish or not wish["element"] or has_sent(uid, f"burn{n}"):
        return
    mark_sent(uid, f"burn{n}")
    key = wish["element"]
    frames = C.RITUAL_FRAMES[key]
    msg = await bot.send_message(uid, frames[0])
    for frame in frames[1:]:
        await asyncio.sleep(RITUAL_DELAY)
        try:
            await bot.edit_message_text(frame, chat_id=uid, message_id=msg.message_id)
        except Exception:
            pass
    await asyncio.sleep(RITUAL_DELAY)
    text = f"{esc(C.WISH_RELEASED[key])}\n\n{esc(C.WISH_RELEASED_AFTER)}"
    if SHOW_ELEMENTS:
        el = element_of(n)
        practice = el["practice"].format(month_gen=C.MONTHS_GEN[n - 1])
        text += f"\n\n{el['icon']} <b>{esc(el['name'])}</b>\n\n{esc(practice)}\n\n<i>{esc(C.ELEMENT_OUTRO)}</i>"
    # з 2-го вечора: м'яко нагадуємо про нотатку, поки лист цього дня відкритий
    if n >= 2 and current_night(get_user(uid)) == n:
        wrote = any(not x["dream"] for x in get_notes(uid, n))
        line = C.NOTE_ALREADY if wrote else C.NOTE_REMINDER
        text += "\n\n" + esc(line.format(month_nom=C.MONTHS_NOM[n - 1], month_gen=C.MONTHS_GEN[n - 1]))
    await send_long(uid, text)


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
        icon = "✉️" if draw and draw["sealed_at"] else "🌙"
        rows.append([Btn(text=f"{icon} Ніч {n} · {C.NIGHTS[n - 1]['title']}", callback_data=f"night:{n}")])
    if not rows:
        await bot.send_message(uid, esc(C.BEFORE_START), reply_markup=member_kb())
        return
    if has_sent(uid, "closing") and any(has_card(get_draw(uid, n)) for n in range(1, 13)):
        rows.append(collage_row())
    await bot.send_message(
        uid, "Твої ночі 🌙\n🌙 день відкрито · ✉️ конверт запечатано", reply_markup=kb(*rows)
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
    rows = []
    rows.append(picture_row(uid, n))
    if tale_pick(uid, n) is not None:
        rows.append([Btn(text="📜 Історія зі скрині", callback_data=f"parable:{n}")])
    if draw and draw["sealed_at"]:
        footer = f"✉️ Конверт запечатано. Лист прийде {letter_day(n)} {LETTER_YEAR}."
        rows.append(wish_row(uid, n))
    else:
        footer = "Цей день відкрито. Порядок обираєш ти."
        rows.append([Btn(text="✍️ Записати нотатки дня", callback_data=f"write:{n}")])
        rows.append(wish_row(uid, n))
        if SHOW_CHEST and tale_pick(uid, n) is None and chest_left(uid):
            rows.append([Btn(text="🗝 Заглянути в Скриню мудрості", callback_data=f"chest:{n}")])
        rows.append([Btn(text=f"✉️ Запечатати конверт {C.MONTHS_GEN[n - 1]}", callback_data=f"seal:{n}")])
    rows.append([Btn(text="⬅️ Усі ночі", callback_data="nights")])
    await send_long(uid, f"{morning_text(n)}\n\n<i>{footer}</i>", reply_markup=kb(*rows))


@dp.callback_query(F.data.startswith("arch:"))
async def cb_arch(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    await cb.answer()
    u = get_user(uid)
    if not u or not u["paid_at"] or not morning_open(u, n):
        return
    rows = [] if get_draw(uid, n) else [[Btn(text="🖼 Отримати картину дня", callback_data=f"draw:{n}")]]
    await send_long(uid, morning_text(n), reply_markup=kb(*rows) if rows else None)


async def pick_card(uid: int) -> int:
    """Випадкова картина, якої в цієї людини ще не було."""
    used = {r["card"] for r in db.execute("SELECT card FROM draws WHERE user_id=?", (uid,)).fetchall()}
    fresh = [i for i in range(len(C.CARDS)) if i not in used]   # без повторів
    for card_id in random.SystemRandom().sample(fresh, min(3, len(fresh))):
        if card_id in card_file_ids or not http or await card_image_url(card_id):
            break   # зображення на місці; якщо музей його не віддав, беремо іншу картину
    return card_id


@dp.callback_query(F.data.startswith("draw:"))
async def cb_draw(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    if not u or not u["paid_at"]:
        await cb.answer()
        return
    if not morning_open(u, n):
        await cb.answer(f"Ця ніч відкриється о {morning_at(u, night_date(n)):%-H:%M} 🌙", show_alert=True)
        return
    existing = get_draw(uid, n)
    past = n in past_nights(u)
    if past and not has_card(existing):
        db.execute("DELETE FROM draws WHERE user_id=? AND night=? AND card=?", (uid, n, NO_CARD))
        db.commit()
        existing = None
    if not past and (existing and not has_card(existing)) or not past and (not existing and not u["test_mode"] and local_now(u) >= seal_time(u, n)):
        await cb.answer("Лист цього дня вже запечатано ✉️", show_alert=True)
        return
    if existing:
        await cb.answer()
        await send_card(uid, existing["card"], card_caption(existing["card"]))
        return
    if not catch_up_allowed(u):
        await cb.answer("Час гри завершився 31 січня 🌙", show_alert=True)
        return
    card_id = await pick_card(uid)
    try:
        db.execute("INSERT INTO draws (user_id, night, card, drawn_at) VALUES (?,?,?,?)", (uid, n, card_id, int(time.time())))
        db.commit()
    except sqlite3.IntegrityError:  # подвійне натискання
        await cb.answer()
        return
    await cb.answer()
    earlier = db.execute(
        "SELECT night FROM draws WHERE user_id=? AND card=? AND night!=? ORDER BY night LIMIT 1", (uid, card_id, n)
    ).fetchone()
    extra = C.CARD_REPEAT.format(month_dat=C.MONTHS_DAT[earlier["night"] - 1]) if earlier else ""
    await bot.send_message(uid, esc(C.CARD_INTRO))
    await asyncio.sleep(2)
    if past:
        seal_now(uid, n)   # лист минулого дня лишається запечатаним і прийде у свій час
    await send_card(uid, card_id, card_caption(card_id, extra=extra))


def past_nights(u: sqlite3.Row) -> list[int]:
    """Минулі дні, які ця людина може надолужити: їх відкрито через /open, а лист ще не прийшов."""
    if not u["past_open"] or not catch_up_allowed(u):
        return []
    return [n for n in range(1, 13) if local_now(u) >= seal_time(u, n) and not has_sent(u["user_id"], f"L{n}")]


async def send_past_menu(uid: int):
    nights = past_nights(get_user(uid))
    if not nights:
        return
    rows = []
    for n in nights:
        done = has_card(get_draw(uid, n)) or bool(get_notes(uid, n))
        d = night_date(n)
        rows.append([Btn(text=f"{'✓ ' if done else ''}{d.day} {C.MONTHS_GEN[d.month - 1]} · {C.MONTHS_NOM[n - 1]}", callback_data=f"past:{n}")])
    await bot.send_message(uid, esc(C.PAST_MENU), reply_markup=kb(*rows))


def past_kb(uid: int, n: int) -> InlineKeyboardMarkup:
    rows = [] if has_card(get_draw(uid, n)) else [picture_row(uid, n)]
    return kb(*rows, [Btn(text="✓ Готово", callback_data="past:0")])


@dp.callback_query(F.data.startswith("past:"))
async def cb_past(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    await cb.answer()
    if not u or not u["paid_at"]:
        return
    if n == 0:
        set_user(uid, past_night=None)
        await send_past_menu(uid)
        return
    if n not in past_nights(u):
        await bot.send_message(uid, "Лист цього дня вже прийшов ✉️")
        return
    set_user(uid, collecting_wishes=0, past_night=n)
    d = night_date(n)
    text = C.PAST_DAY.format(day=f"{d.day} {C.MONTHS_GEN[d.month - 1]}", month_nom=C.MONTHS_NOM[n - 1], year=LETTER_YEAR)
    await bot.send_message(uid, esc(text), reply_markup=past_kb(uid, n))


@dp.callback_query(F.data.startswith("parable:"))
async def cb_parable(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    await cb.answer()
    if is_paid(uid):
        await send_tale_or_picker(uid, n)


@dp.callback_query(F.data.startswith("chest:"))
async def cb_chest(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    if not u or not u["paid_at"] or not morning_open(u, n):
        await cb.answer()
        return
    if tale_pick(uid, n) is not None:
        await cb.answer("Цього вечора скриня вже відчинялась 🗝")
        await send_long(uid, tale_text(tale_pick(uid, n)))
        return
    left = chest_left(uid)
    if not left:
        await cb.answer()
        await send_long(uid, esc(C.TALE_MISSING))
        return
    # Історію обирає випадок, і жодна не повторюється для однієї учасниці
    idx = random.SystemRandom().choice(left)
    try:
        db.execute("INSERT INTO chest_picks (user_id, night, idx, picked_at) VALUES (?,?,?,?)", (uid, n, idx, int(time.time())))
        db.commit()
    except sqlite3.IntegrityError:
        await cb.answer()
        return
    await cb.answer("Скриня відчиняється… 🗝")
    await bot.send_message(uid, esc(C.CHEST_OPENED))
    await asyncio.sleep(1.5)
    await send_long(uid, tale_text(idx))
    draw = get_draw(uid, n)
    if not (draw and draw["sealed_at"]) and catch_up_allowed(u):
        set_user(uid, writing_night=n, collecting_wishes=0)
        await asyncio.sleep(1)
        await bot.send_message(uid, "Що ще хочеш зробити цього вечора?", reply_markup=evening_kb(uid, n))


@dp.callback_query(F.data.startswith("dream:"))
async def cb_dream(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    await cb.answer()
    if not u or not u["paid_at"] or not 1 <= n <= 12 or has_sent(uid, f"L{n}"):
        return
    set_user(uid, dream_night=n)
    await bot.send_message(uid, esc(C.DREAM_ASK.format(month_gen=C.MONTHS_GEN[n - 1])))


@dp.callback_query(F.data.startswith("write:"))
async def cb_write(cb: CallbackQuery):
    uid = cb.from_user.id
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    draw = get_draw(uid, n)
    if not u or not u["paid_at"] or not morning_open(u, n) or (draw and draw["sealed_at"]):
        await cb.answer()
        return
    if not catch_up_allowed(u):
        await cb.answer("Час гри завершився 31 січня 🌙", show_alert=True)
        return
    await cb.answer()
    await send_evening(uid, n, with_parable=False)


async def send_seal_check(uid: int, n: int):
    """Перед запечатуванням нагадуємо, що має бути в конверті."""
    notes = get_notes(uid, n)
    words = sum(1 for x in notes if x["kind"] in ("text", "voice", "audio"))
    media = sum(1 for x in notes if x["kind"] in ("photo", "video", "video_note", "document"))
    wish = wish_for_night(uid, n)
    ok, no = "✓", "○"
    lines = [
        f"✉️ <b>Перш ніж запечатати лист на {C.MONTHS_NOM[n - 1]}</b>, поглянь, чи все на місці:",
        "",
        f"{ok} Картина дня" if has_card(get_draw(uid, n)) else f"{no} Картина дня: не обрана, і це теж можна",
        f"{ok if words else no} Нотатки дня" + (f" ({words})" if words else ": ще порожньо"),
        f"{ok if media else no} Фото" + (f" ({media})" if media else ": поки немає"),
        f"{ok if wish else no} Бажання з банки" + (": відпущено" if wish else ": ще в банці"),
        "",
        "Після запечатування можна буде дописати хіба що сон, який насниться цієї ночі.",
    ]
    rows = []
    if not wish:
        rows.append([Btn(text="🫙 Банка бажань", callback_data=f"wish:{n}")])
    if not get_draw(uid, n):
        rows.append([Btn(text="🖼 Отримати картину дня", callback_data=f"draw:{n}")])
    rows.append([Btn(text="✍️ Додати нотатки чи фото", callback_data=f"write:{n}")])
    rows.append([Btn(text="✉️ Усе є, запечатати", callback_data=f"seal!:{n}")])
    await bot.send_message(uid, "\n".join(lines), reply_markup=kb(*rows))


@dp.callback_query(F.data.startswith("seal"))
async def cb_seal(cb: CallbackQuery):
    uid = cb.from_user.id
    force = cb.data.startswith("seal!")
    n = int(cb.data.split(":")[1])
    u = get_user(uid)
    if not u or not u["paid_at"]:
        await cb.answer()
        return
    draw = get_draw(uid, n)
    if draw and draw["sealed_at"]:
        await cb.answer(f"Лист уже запечатано. Він прийде {letter_day(n)} ✉️", show_alert=True)
        return
    if not catch_up_allowed(u):
        await cb.answer("Час гри завершився 31 січня 🌙", show_alert=True)
        return
    if not force:
        await cb.answer()
        await send_seal_check(uid, n)
        return
    now = int(time.time())
    if not draw:  # запечатує без картини
        db.execute("INSERT OR IGNORE INTO draws (user_id, night, card, drawn_at) VALUES (?,?,?,?)", (uid, n, NO_CARD, now))
    db.execute("UPDATE draws SET sealed_at=? WHERE user_id=? AND night=?", (now, uid, n))
    db.commit()
    if u["writing_night"] == n:
        set_user(uid, writing_night=None)
    await cb.answer("Запечатано ✉️")
    rows = []
    if not wish_for_night(uid, n):
        rows.append([Btn(text="🫙 Банка бажань", callback_data=f"wish:{n}")])
    rows.append([Btn(text="🌙 Мої ночі", callback_data="nights")])
    await bot.send_message(
        uid,
        f"✉️ Лист запечатано. Він прийде до тебе {letter_day(n)} {LETTER_YEAR}.",
        reply_markup=kb(*rows),
    )
    letter_key = f"L{n}x"
    if has_sent(uid, f"L{n}") and not has_sent(uid, letter_key):
        mark_sent(uid, letter_key)
        await bot.send_message(uid, f"{letter_day(n)} уже настало, тож ось твій лист одразу 🌙")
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
        "/people — хто в грі: часовий пояс, банка, скільки днів із записами (без змісту записів)\n"
        "/check ім'я, @нік або ID — що бот надсилав людині востаннє і що прийде далі\n"
        "/resend ім'я, @нік або ID — надіслати людині ще раз її останнє повідомлення\n"
        "/morning ім'я 6 — змінити одній людині час ранкового повідомлення\n"
        "/newcard ім'я, @нік або ID — замінити людині сьогоднішню картину дня\n"
        "/open ім'я, @нік або ID — відкрити людині минулі дні, щоб надолужила\n"
        "/orders — останні 15 замовлень\n"
        "/recheck — перевірити в monobank неоплачені замовлення за 2 доби\n"
        "/grant ID — видати доступ вручну; <code>/grant me</code> — собі\n"
        "/gift — подарункове посилання (одноразове, з особливим привітанням); <code>/gift 5</code> — п'ять посилань; "
        "<code>/gift 1 Твій текст</code> — посилання з власним привітанням\n"
        "/gifts — хто активував подарунки · /gift_text — стандартне привітання\n"
        "/broadcast текст — надіслати повідомлення всім учасницям\n\n"
        "<b>Тестування</b>\n"
        "/test — увімкнути/вимкнути тестовий режим для себе (розклад не діє, усе викликаєш сама)\n"
        "/send ключ — надіслати собі подію: <code>prologue</code>, <code>m3</code> (ранок 3-го дня), "
        "<code>e3</code> (вечір 3-го дня), <code>closing</code> (фінал 6 січня), <code>nudge</code> (нагадування 29 січня), "
        "<code>autoseal</code> (1 лютого: тихо відпустити бажання, що лишились), <code>wishlist</code> (усі бажання 21 грудня 2027), "
        "<code>L3</code> (лист 3-го дня)\n"
        "/reset_me — стерти свої картини, нотатки, бажання й розсилки\n"
        "/check_cards — перевірити, що всі картини колоди доступні\n"
        "/myid — твій Telegram ID"
    )


@dp.message(Command("stats"))
async def cmd_stats(message: Message):
    if not is_admin(message):
        return
    paid = db.execute("SELECT COUNT(*) FROM users WHERE paid_at IS NOT NULL").fetchone()[0]
    blocked = db.execute("SELECT COUNT(*) FROM users WHERE paid_at IS NOT NULL AND blocked=1").fetchone()[0]
    jars = db.execute(
        f"SELECT COUNT(*) FROM (SELECT user_id FROM wishes GROUP BY user_id HAVING COUNT(*) >= {WISHES_TOTAL})"
    ).fetchone()[0]
    started = db.execute("SELECT COUNT(DISTINCT user_id) FROM wishes").fetchone()[0]
    lines = [f"<b>Учасниць:</b> {paid} (заблокували бота: {blocked})",
             f"Банка повна: {jars} · почали наповнювати: {started}",
             "", "День · картин · з нотатками · снів · бажань відпущено"]
    for n in range(1, 13):
        pics = db.execute("SELECT COUNT(*) FROM draws WHERE night=? AND card != ?", (n, NO_CARD)).fetchone()[0]
        wrote = db.execute("SELECT COUNT(DISTINCT user_id) FROM notes WHERE night=? AND dream=0", (n,)).fetchone()[0]
        dreams = db.execute("SELECT COUNT(DISTINCT user_id) FROM notes WHERE night=? AND dream=1", (n,)).fetchone()[0]
        wishes = db.execute("SELECT COUNT(*) FROM wishes WHERE night=?", (n,)).fetchone()[0]
        lines.append(f"{n} · {pics} · {wrote} · {dreams} · {wishes}")
    await message.answer("\n".join(lines))


@dp.message(Command("people"))
async def cmd_people(message: Message):
    """Хто в грі і як іде: лише лічильники, без змісту записів (записи приватні)."""
    if not is_admin(message):
        return
    rows = db.execute("SELECT * FROM users WHERE paid_at IS NOT NULL ORDER BY paid_at").fetchall()
    if not rows:
        await message.answer("Поки що нікого немає.")
        return
    lines = ["<b>Учасники</b> (банка · відпущено бажань · днів із записами · картин)"]
    for u in rows:
        uid = u["user_id"]
        total = wishes_total(uid)
        released = db.execute("SELECT COUNT(*) FROM wishes WHERE user_id=? AND night IS NOT NULL", (uid,)).fetchone()[0]
        days = db.execute("SELECT COUNT(DISTINCT night) FROM notes WHERE user_id=?", (uid,)).fetchone()[0]
        pics = db.execute("SELECT COUNT(*) FROM draws WHERE user_id=? AND card != ?", (uid, NO_CARD)).fetchone()[0]
        tz = "—" if u["tz_offset"] is None else f"UTC{u['tz_offset'] // 60:+d}"
        flags = (" · 🚫 заблокував бота" if u["blocked"] else "") + (" · 🧪 тест" if u["test_mode"] else "")
        lines.append(f"{await user_label(uid)} · {tz}\n   🫙 {total}/13 · ✨ {released} · ✍️ {days} · 🖼 {pics}{flags}")
    await send_long(message.chat.id, "\n".join(lines))


def event_name(key: str) -> str:
    fixed = {"prologue": "пролог", "closing": "фінал", "nudge": "нагадування про бажання",
             "autoseal": "завершення бажань", "wishlist": "список бажань"}
    if key in fixed:
        return fixed[key]
    n = int(key[1:])
    return {"m": f"ранок {n}-го дня", "e": f"вечір {n}-го дня", "L": f"лист {C.MONTHS_GEN[n - 1]}"}.get(key[0], key)


async def find_people(query: str) -> list[tuple[sqlite3.Row, str]]:
    found = []
    for r in db.execute("SELECT * FROM users WHERE paid_at IS NOT NULL").fetchall():
        label = await user_label(r["user_id"])
        if query == str(r["user_id"]) or (not query.isdigit() and query in re.sub(r"\(ID.*", "", label).lower()):
            found.append((r, label))
    return found


@dp.message(Command("morning"))
async def cmd_morning(message: Message):
    """/morning Світлана 6 — особистий час ранкового повідомлення; разом із ним зсувається й межа дня."""
    if not is_admin(message):
        return
    m = re.match(r"/morning\S*\s+(.+?)\s+(\d{1,2})(?::(\d{2}))?\s*$", message.text or "")
    minutes = int(m[2]) * 60 + int(m[3] or 0) if m else -1
    if not m or not 4 * 60 <= minutes <= 12 * 60 or int(m[3] or 0) > 59:
        await message.answer("Формат: <code>/morning Світлана 6</code> або <code>/morning @нік 6:30</code>. Година від 4 до 12, за часом людини.")
        return
    found = await find_people(m[1].strip().lstrip("@").lower())
    if len(found) != 1:
        await message.answer("Знайшлося кілька людей, вкажи ID." if found else "Такої людини серед учасників немає.")
        return
    u, label = found[0]
    set_user(u["user_id"], morning_min=None if minutes == MORNING[0] * 60 + MORNING[1] else minutes)
    u = get_user(u["user_id"])
    nxt = next((w for k, w in events_for(u) if k[0] == "m" and not has_sent(u["user_id"], k)), None)
    text = f"☀️ {label}: ранок тепер о {minutes // 60}:{minutes % 60:02d} за часом людини."
    if nxt and u["tz_offset"] is not None:
        text += f"\nНайближчий: {nxt + timedelta(minutes=120 - u['tz_offset']):%d.%m о %H:%M} за Києвом."
    await message.answer(text)


@dp.message(Command("open"))
async def cmd_open(message: Message):
    """Відкрити одній людині минулі дні: картина й нотатка для кожного, поки лист не прийшов."""
    if not is_admin(message):
        return
    query = (message.text or "").partition(" ")[2].strip().lstrip("@").lower()
    found = await find_people(query) if query else []
    if len(found) != 1:
        await message.answer("Знайшлося кілька людей, вкажи ID." if found else "Формат: <code>/open Ім'я</code>, @нік або ID. Людина вже має бути в грі.")
        return
    u, label = found[0]
    uid = u["user_id"]
    set_user(uid, past_open=1)
    if u["tz_offset"] is None or not past_nights(get_user(uid)):
        await message.answer(f"{label}: минулих днів поки немає.")
        return
    seal_due(uid, get_user(uid))
    try:
        await send_past_menu(uid)
    except Exception as e:
        await message.answer(f"❌ Не дійшло: {esc(str(e))}")
        return
    await message.answer(f"✅ {label}: минулі дні відкрито, меню надіслано")


@dp.message(Command("newcard"))
async def cmd_newcard(message: Message):
    """Замінити людині сьогоднішню картину дня на нову (або дати, якщо ще не брала)."""
    if not is_admin(message):
        return
    query = (message.text or "").partition(" ")[2].strip().lstrip("@").lower()
    found = await find_people(query) if query else []
    if len(found) != 1:
        await message.answer("Знайшлося кілька людей, вкажи ID." if found else "Формат: <code>/newcard Ім'я</code>, @нік або ID")
        return
    u, label = found[0]
    uid = u["user_id"]
    n = current_night(u) if u["tz_offset"] is not None else None
    if not n:
        await message.answer("Зараз у людини немає відкритого дня гри.")
        return
    card_id = await pick_card(uid)
    try:
        await bot.send_message(uid, esc(C.CARD_NEW))
        await send_card(uid, card_id, card_caption(card_id))
    except Exception as e:
        await message.answer(f"❌ Не дійшло, картина лишилася стара: {esc(str(e))}")
        return
    db.execute("INSERT INTO draws (user_id, night, card, drawn_at) VALUES (?,?,?,?) "
               "ON CONFLICT(user_id, night) DO UPDATE SET card=excluded.card, drawn_at=excluded.drawn_at", (uid, n, card_id, int(time.time())))
    db.commit()
    await message.answer(f"✅ {label}: нова картина {n}-го дня, {esc(card_signature(card_id))}")


@dp.message(Command("resend"))
async def cmd_resend(message: Message):
    """Надіслати людині ще раз її останнє повідомлення за розкладом (ранок, вечір або пролог)."""
    if not is_admin(message):
        return
    query = (message.text or "").partition(" ")[2].strip().lstrip("@").lower()
    found = await find_people(query) if query else []
    if len(found) != 1:
        await message.answer("Знайшлося кілька людей, вкажи ID." if found else "Формат: <code>/resend Світлана</code>, @нік або ID")
        return
    u, label = found[0]
    uid = u["user_id"]
    if u["tz_offset"] is None:
        await message.answer("Людина ще не обрала часовий пояс.")
        return
    now = local_now(u)
    due = [k for k, w in events_for(u) if w <= now and (k[0] in "me" or k == "prologue")]
    if not due or now >= EVENT_TIME["closing"]:
        await message.answer("Зараз немає що надсилати повторно.")
        return
    key = due[-1]
    mark_sent(uid, key)
    try:
        await run_event(uid, key)
    except Exception as e:
        set_sent_status(uid, key, "fail")
        await message.answer(f"❌ Не дійшло: {esc(str(e))}")
        return
    set_sent_status(uid, key, "ok")
    await message.answer(f"✅ {label}: надіслано ще раз, {event_name(key)}")


@dp.message(Command("check"))
async def cmd_check(message: Message):
    """Останні розсилки одній людині: лише час і назви, без змісту її записів."""
    if not is_admin(message):
        return
    query = (message.text or "").partition(" ")[2].strip().lstrip("@").lower()
    if not query:
        await message.answer("Формат: <code>/check Світлана</code>, <code>/check @нік</code> або <code>/check ID</code>")
        return
    found = await find_people(query)
    if not found:
        await message.answer("Такої людини серед учасників немає. Імена можна глянути в /people")
        return
    kyiv = lambda ts: datetime.fromtimestamp(ts, KYIV).strftime("%d.%m %H:%M")
    for u, label in found[:5]:
        uid = u["user_id"]
        if u["tz_offset"] is None:
            await message.answer(f"👤 {label}\nЩе не обрано часовий пояс.")
            continue
        to_kyiv = timedelta(minutes=120 - u["tz_offset"])
        lines = [f"👤 {label}", f"UTC{u['tz_offset'] // 60:+d}, зараз там {local_now(u):%d.%m %H:%M}"]
        if u["morning_min"] is not None:
            lines.append(f"☀️ Особистий ранок о {morning_at(u, night_date(1)):%-H:%M}")
        if u["blocked"]:
            lines.append("🚫 Бот вважає, що його заблоковано. Хай людина натисне /start.")
        if u["test_mode"]:
            lines.append("🧪 Тестовий режим: розклад не діє.")
        lines += ["", "<b>Останнє</b> (час київський)"]
        rows = {r["key"]: r for r in db.execute("SELECT * FROM sent WHERE user_id=?", (uid,)).fetchall()}
        past = [(k, w) for k, w in events_for(u) if k in rows][-5:]
        for k, w in past:
            r = rows[k]
            late = datetime.fromtimestamp(r["sent_at"], timezone.utc).replace(tzinfo=None) - (w - timedelta(minutes=u["tz_offset"])) > STALE
            if r["status"] == "skip" or (r["status"] is None and late):
                lines.append(f"➖ {event_name(k)}: не надсилали, минуло до приєднання")
            elif r["status"] == "fail":
                lines.append(f"❌ {kyiv(r['sent_at'])} {event_name(k)}: не дійшло")
            else:
                lines.append(f"{'✅' if r['status'] == 'ok' else '☑️'} {kyiv(r['sent_at'])} {event_name(k)}")
        if not past:
            lines.append("ще нічого")
        if any(rows[k]["status"] is None for k, _ in past):
            lines.append("<i>☑️ надсилали, але без підтвердження: його бот веде з 26 грудня</i>")
        nxt = next(((k, w) for k, w in events_for(u) if k not in rows), None)
        if nxt:
            lines += ["", f"<b>Далі:</b> {nxt[1] + to_kyiv:%d.%m %H:%M} {event_name(nxt[0])}"]
        acts = [db.execute(q, (uid,)).fetchone()[0] for q in (
            "SELECT MAX(created_at) FROM notes WHERE user_id=?", "SELECT MAX(drawn_at) FROM draws WHERE user_id=? AND card>=0",
            "SELECT MAX(drawn_at) FROM wishes WHERE user_id=?", "SELECT MAX(created_at) FROM wishes WHERE user_id=?")]
        last = max((a for a in acts if a), default=None)
        if last:
            lines.append(f"Остання дія в грі: {kyiv(last)}")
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
        "🧪 Тестовий режим увімкнено: усі ночі відкриті, розклад для тебе не діє.\n"
        "Почни з <code>/send prologue</code> — наповни банку бажань. Решта команд: /help"
        if new else "Тестовий режим вимкнено.",
        reply_markup=member_kb() if new else None,
    )


@dp.message(Command("send"))
async def cmd_send(message: Message):
    if not is_admin(message):
        return
    key = (message.text or "").partition(" ")[2].strip()
    if key not in EVENT_TIME:
        await message.answer("Ключі: prologue, m1…m12, e1…e12, closing, nudge, autoseal, wishlist, L1…L12, W1…W12")
        return
    if key[0] == "L":
        seal_now(message.from_user.id, int(key[1:]))
        await send_letter(message.from_user.id, int(key[1:]))
    elif key == "autoseal":
        await release_leftover_wishes(message.from_user.id)
    elif key == "wishlist" and not (get_user(message.from_user.id)["wish_recall"] and wishes_total(message.from_user.id)):
        await message.answer("Список не прийде: банка порожня або нагадування не обрано.")
    elif key == "nudge" and not progress(message.from_user.id)[2]:
        await message.answer("Нагадування не потрібне: усі бажання відпущено.")
    else:
        if key == "closing":
            mark_sent(message.from_user.id, "closing")
        await run_event(message.from_user.id, key)


@dp.message(Command("check_cards"))
async def cmd_check_cards(message: Message):
    if not is_admin(message):
        return
    await message.answer(f"Перевіряю {len(C.CARDS)} карт у музейній колекції…")
    bad = []
    for i in range(len(C.CARDS)):
        if not await card_image_url(i, refresh=True):
            bad.append(f"{i + 1}. {esc(card_signature(i))} (met_id {C.CARDS[i]['met_id']})")
        await asyncio.sleep(0.2)
    if bad:
        await message.answer("Без зображення або не у вільному доступі:\n" + "\n".join(bad))
    else:
        await message.answer(f"✅ Усі {len(C.CARDS)} карт на місці.")


@dp.message(Command("reset_me"))
async def cmd_reset_me(message: Message):
    if not is_admin(message):
        return
    uid = message.from_user.id
    for table in ("draws", "notes", "wishes", "sent", "chest_picks"):
        db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
    db.commit()
    set_user(uid, writing_night=None, collecting_wishes=0, wish_recall=None)
    await message.answer("Твої картини, нотатки, бажання й розсилки стерто 🧹")


# ---------------------------------------------------------------- покупка

@dp.callback_query(F.data == "buy")
async def cb_buy(cb: CallbackQuery):
    uid = cb.from_user.id
    ensure_user(uid)
    if is_paid(uid):
        await cb.answer("Ти вже в грі ✨")
        await bot.send_message(uid, "Ти вже в грі 🌙", reply_markup=member_kb())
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
        f"<b>12 чарівних ночей</b>, {price} грн\n\n"
        "Натисни «Оплатити», щоб перейти на захищену сторінку оплати monobank. "
        "Після оплати бот привітає тебе в цьому чаті протягом хвилини.\n\n"
        "Посилання на оплату дійсне 1 годину.\n\n"
        f'<i>Оплата є підтвердженням приєднання до <a href="{OFFER_URL}">публічної оферти</a>.</i>',
        reply_markup=kb(
            [Btn(text=f"💳 Оплатити {price} грн", url=page_url)],
            [Btn(text="✅ Я оплатила, перевірити", callback_data=f"check:{invoice_id}")],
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
        await cb.answer("Оплату ще не отримано. Якщо ти щойно оплатила, зачекай, будь ласка, хвилину.", show_alert=True)
    elif status == "failure":
        await cb.answer("Оплата не пройшла. Спробуй, будь ласка, ще раз або іншою карткою.", show_alert=True)
    else:
        await cb.answer("Цей рахунок уже недійсний. Натисни «Приєднатися» ще раз.", show_alert=True)


# ---------------------------------------------------------------- повідомлення: бажання, нотатки, час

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

    kind, text, file_id = extract_content(message)

    if u["collecting_wishes"]:
        if kind not in {"text", "photo", "voice", "video_note"}:
            await message.answer("Бажання можна покласти текстом, голосовим або фото, по одному в кожному повідомленні 🫙")
            return
        have = wishes_total(uid)
        if have >= WISHES_TOTAL:
            set_user(uid, collecting_wishes=0)
        else:
            db.execute(
                "INSERT INTO wishes (user_id, kind, text, file_id, created_at) VALUES (?,?,?,?,?)",
                (uid, kind, text, file_id, int(time.time())),
            )
            db.commit()
            have += 1
            if have < WISHES_TOTAL:
                set_user(uid, collecting_wishes=int(time.time()))
                night = current_night(u)
                markup = kb([Btn(text="✍️ Далі нотатка", callback_data="tonote")]) if night else None
                await message.answer(f"🫙 Бажання {have} з {WISHES_TOTAL} у банці. Надсилай наступне.", reply_markup=markup)
            else:
                set_user(uid, collecting_wishes=0)
                await send_jar_full(uid)
            return

    if u["dream_night"] and not has_sent(uid, f"L{u['dream_night']}"):
        n = u["dream_night"]
        if not kind:
            await message.answer("Такий формат не вдасться зберегти 🙈 Надішли текст, голосове, фото чи відео.")
            return
        db.execute(
            "INSERT INTO notes (user_id, night, kind, text, file_id, created_at, dream) VALUES (?,?,?,?,?,?,1)",
            (uid, n, kind, text, file_id, int(time.time())),
        )
        db.commit()
        set_user(uid, dream_night=None)   # один сон — одне натискання, далі все йде в сьогоднішній лист
        await message.answer(esc(C.DREAM_SAVED.format(month_gen=C.MONTHS_GEN[n - 1])))
        return

    n = u["past_night"]
    if n and n in past_nights(u) and kind:
        db.execute(
            "INSERT INTO notes (user_id, night, kind, text, file_id, created_at) VALUES (?,?,?,?,?,?)",
            (uid, n, kind, text, file_id, int(time.time())),
        )
        db.commit()
        seal_now(uid, n)
        await message.answer(esc(C.NOTE_SAVED.format(month_gen=C.MONTHS_GEN[n - 1])), reply_markup=past_kb(uid, n))
        return

    n = current_night(u)
    draw = get_draw(uid, n) if n else None
    if not n or (draw and draw["sealed_at"]):
        now = local_now(u)
        if u["test_mode"] or now < morning_at(u, night_date(1)):
            note = C.NO_LETTER_YET
        else:
            note = C.NO_LETTER_AFTER
        await message.answer(esc(note), reply_markup=member_kb())
        return
    if not kind:
        await message.answer("Такий формат не вдасться зберегти 🙈 Надішли текст, голосове, фото чи відео.")
        return
    db.execute(
        "INSERT INTO notes (user_id, night, kind, text, file_id, created_at) VALUES (?,?,?,?,?,?)",
        (uid, n, kind, text, file_id, int(time.time())),
    )
    db.commit()
    await message.answer(esc(C.NOTE_SAVED.format(month_gen=C.MONTHS_GEN[n - 1])))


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
