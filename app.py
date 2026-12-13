import os, sqlite3, smtplib, secrets, time, re
import requests
from urllib.parse import urlencode
from email.message import EmailMessage
from functools import wraps
from flask import Flask, request, redirect, url_for, session, flash, render_template_string, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "mavero.db")
app = Flask(__name__)
app.secret_key = os.environ.get("MAVERO_SECRET", "change-me-before-deploy")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
ADMIN_EMAIL = os.environ.get("MAVERO_ADMIN_EMAIL", "").strip().lower()
OWNER_EMAIL = os.environ.get("MAVERO_OWNER_EMAIL", "").strip().lower()
OWNER_PREFIX = os.environ.get("MAVERO_OWNER_PREFIX", "ВЛАДЕЛЕЦ").strip() or "ВЛАДЕЛЕЦ"
ADMIN_KEY = os.environ.get("MAVERO_ADMIN_KEY", "")
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
SMTP_FROM = os.environ.get("SMTP_FROM", SMTP_USER)
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "http://127.0.0.1:5000/auth/google/callback").strip()
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
SUPPORT_TELEGRAM = "https://t.me/MaveroSupport"
UPLOAD_DIR = os.path.join(BASE, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

CATEGORIES = {
 "Steam": ["Аккаунты", "Игры", "Ключи", "Предметы", "Скины", "Предметы CS2", "Услуги", "Подарки", "Пополнение кошелька"],
 "Epic Games": ["Аккаунты", "Игры", "Ключи", "Предметы", "V-Bucks", "Услуги", "Подарки"],
 "Counter-Strike 2": ["Аккаунты", "Prime", "Скины", "Ножи", "Перчатки", "Кейсы", "Услуги", "Буст", "Прочее"],
 "Dota 2": ["Аккаунты", "Immortal-предметы", "Скины", "Арканы", "Буст рейтинга", "Услуги", "Прочее"],
 "Valorant": ["Аккаунты", "VP", "Скины", "Ножи", "Ранг", "Услуги", "Прочее"],
 "Genshin Impact": ["Аккаунты", "Примогемы", "Кристаллы", "Услуги", "Прокачка", "Прочее"],
 "World of Warcraft": ["Аккаунты", "Золото", "Услуги", "Буст", "Предметы", "Прочее"],
 "Discord": ["Аккаунты", "Nitro", "Бусты сервера", "Украшения", "Услуги", "Прочее"],
 "Standoff 2": ["Аккаунты", "Голда", "Скины", "Ножи", "Перчатки", "Услуги", "Буст", "Кланы", "Прочее"],
 "PUBG": ["Аккаунты", "UC", "Скины", "Предметы", "Услуги", "Буст", "Прочее"],
 "Black Russia": ["Аккаунты", "Игровая валюта", "Голда", "Предметы", "Имущество", "Автомобили", "Донат", "Услуги", "Прочее"],
 "Pompeii": ["Аккаунты", "Игровая валюта", "Предметы", "Имущество", "Донат", "Услуги", "Прочее"],
 "Minecraft": ["Аккаунты", "Лицензии", "Сервера", "Java Edition", "Bedrock Edition", "FunTime", "Spacetime", "ReallyWorld", "HolyWorld", "BlockCrash", "MineBlaze", "SunRise", "DexLand", "Cristalix", "Валюта", "Верты", "Привилегии", "Предметы", "Донат", "Ключи", "Скины", "Плащи", "Коды", "Услуги", "Game Pass", "Конфиги", "Гайды", "Ресурс-паки", "Twitch Drops", "Онлайн-активации", "Прочее"],
 "Roblox": ["Аккаунты", "Robux", "Предметы", "Blox Fruits", "Adopt Me", "Grow a Garden", "Pet Simulator 99", "Услуги", "Прочее"],
 "Telegram": ["Аккаунты", "NFT-подарки", "NFT-имена", "Подарки", "Звёзды", "Premium", "Юзернеймы", "Каналы", "Услуги", "Прочее"],
}
# Компактные текстовые логотипы-плашки: не подменяют официальные логотипы брендов.
ICONS = {"Steam":"steam", "Epic Games":"epic", "Standoff 2":"standoff", "PUBG":"pubg", "Black Russia":"blackrussia", "Pompeii":"pompeii", "Minecraft":"minecraft", "Roblox":"roblox", "Telegram":"telegram"}

def game_icon(game):
    # Локальные SVG-иконки: не зависят от CDN и всегда отображаются даже без интернета.
    shapes = {
      "steam": '<circle cx="25" cy="25" r="17"/><circle cx="31" cy="19" r="6"/><path d="M10 28l10 5 5-7"/>',
      "epic": '<path d="M9 8h32v34H9z"/><text x="25" y="29" text-anchor="middle" class="word">EPIC</text><path d="M16 34h17"/>',
      "standoff": '<path d="M10 10h30v30H10z"/><path d="M17 17h16v16H17z"/><path d="M20 20l10 10m0-10L20 30"/>',
      "pubg": '<path d="M7 14h36v22H7z"/><text x="25" y="29" text-anchor="middle" class="word">PUBG</text>',
      "blackrussia": '<path d="M25 5L43 15v20L25 45 7 35V15z"/><text x="25" y="29" text-anchor="middle" class="word">BR</text>',
      "pompeii": '<circle cx="25" cy="25" r="18"/><path d="M15 31l10-17 10 17z"/>',
      "minecraft": '<path d="M8 16l17-10 17 10v19L25 45 8 35z"/><path d="M8 16l17 10 17-10M25 26v19M17 11l17 10"/>',
      "roblox": '<path d="M14 7l29 7-7 29-29-7z"/><path d="M23 22l8 2-2 8-8-2z"/>',
      "telegram": '<path d="M6 24L44 8 35 43 24 32 17 38 18 27z"/><path d="M18 27l17-12-11 17"/>'
    }
    key=ICONS.get(game, "pompeii")
    return f'<span class="game-icon {key}"><svg viewBox="0 0 50 50" aria-hidden="true">{shapes[key]}</svg></span>'


def is_owner_email(email):
    return bool(OWNER_EMAIL and (email or "").strip().lower() == OWNER_EMAIL)

def assign_public_id(c, user_id, email):
    """Owner gets reserved ID 1; everyone else gets a unique six-digit public ID."""
    if is_owner_email(email):
        public_id = 1
    else:
        while True:
            public_id = secrets.randbelow(900000) + 100000
            if not c.execute("SELECT 1 FROM users WHERE public_id=? AND id<>?", (public_id, user_id)).fetchone():
                break
    c.execute("UPDATE users SET public_id=? WHERE id=?", (public_id, user_id))
    return public_id

def chat_name_html(row):
    from markupsafe import escape
    email = str(row["email"] or "")
    nickname = str(row["nickname"] or email.split("@")[0])
    if is_owner_email(email):
        return f'<span class="owner-prefix">{escape(OWNER_PREFIX)}</span> <strong class="owner-name">{escape(nickname)}</strong>'
    return f'<strong class="chat-user-name">{escape(nickname)}</strong>'

def conn():
    c=sqlite3.connect(DB_PATH); c.row_factory=sqlite3.Row; return c

def init_db():
    c=conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, password TEXT, verified INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP, google_sub TEXT UNIQUE, nickname TEXT, avatar TEXT);
    CREATE TABLE IF NOT EXISTS codes(email TEXT PRIMARY KEY, code TEXT, expires INTEGER);
    CREATE TABLE IF NOT EXISTS listings(id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, game TEXT, kind TEXT, description TEXT, price INTEGER, status TEXT DEFAULT 'На проверке', created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, user_id INTEGER, subject TEXT, message TEXT, status TEXT DEFAULT 'Открыт', created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, ticket_id INTEGER, sender TEXT, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS game_visits(user_id INTEGER, game TEXT, visits INTEGER DEFAULT 0, last_visit TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id,game));
    CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, listing_id INTEGER, buyer_id INTEGER, seller_id INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(listing_id,buyer_id));
    CREATE TABLE IF NOT EXISTS chat_messages(id INTEGER PRIMARY KEY, chat_id INTEGER, sender_id INTEGER, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS game_chat_messages(id INTEGER PRIMARY KEY, game TEXT, sender_id INTEGER, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS promo_codes(id INTEGER PRIMARY KEY, code TEXT UNIQUE COLLATE NOCASE, bonus REAL NOT NULL, max_uses INTEGER DEFAULT 0, uses INTEGER DEFAULT 0, active INTEGER DEFAULT 1, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS promo_redemptions(id INTEGER PRIMARY KEY, promo_id INTEGER, user_id INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(promo_id,user_id));
    CREATE TABLE IF NOT EXISTS wallet_requests(id INTEGER PRIMARY KEY, user_id INTEGER, request_type TEXT, amount REAL, method TEXT, details TEXT, status TEXT DEFAULT 'На рассмотрении', created TEXT DEFAULT CURRENT_TIMESTAMP, tx_hash TEXT, credited_amount REAL);
    CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, reporter_id INTEGER, listing_id INTEGER, reason TEXT, details TEXT, status TEXT DEFAULT 'Новая', created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, listing_id INTEGER, buyer_id INTEGER, seller_id INTEGER, status TEXT DEFAULT 'На рассмотрении', created TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    cols=[r["name"] for r in c.execute("PRAGMA table_info(users)").fetchall()]
    if "google_sub" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub)")
    if "nickname" not in cols: c.execute("ALTER TABLE users ADD COLUMN nickname TEXT")
    if "avatar" not in cols: c.execute("ALTER TABLE users ADD COLUMN avatar TEXT")
    if "balance" not in cols: c.execute("ALTER TABLE users ADD COLUMN balance REAL DEFAULT 0")
    if "public_id" not in cols: c.execute("ALTER TABLE users ADD COLUMN public_id INTEGER")
    # Только владелец получает ID 1. Остальные получают уникальные случайные 6 цифр.
    owner_row=c.execute("SELECT id FROM users WHERE lower(email)=lower(?)",(OWNER_EMAIL,)).fetchone() if OWNER_EMAIL else None
    # Сначала освобождаем ID 1, чтобы миграция не конфликтовала с UNIQUE-индексом.
    if owner_row:
        for other in c.execute("SELECT id,email FROM users WHERE public_id=1 AND id<>?",(owner_row["id"],)).fetchall():
            assign_public_id(c,other["id"],other["email"])
        c.execute("UPDATE users SET public_id=1 WHERE id=?",(owner_row["id"],))
    for urow in c.execute("SELECT id,email,public_id FROM users ORDER BY id").fetchall():
        if owner_row and urow["id"] == owner_row["id"]: continue
        pid=urow["public_id"]
        valid = pid is not None and 100000 <= int(pid) <= 999999
        duplicate = valid and c.execute("SELECT 1 FROM users WHERE public_id=? AND id<>?",(pid,urow["id"])).fetchone()
        if not valid or duplicate:
            assign_public_id(c,urow["id"],urow["email"])
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_public_id ON users(public_id)")
    wallet_cols=[r["name"] for r in c.execute("PRAGMA table_info(wallet_requests)").fetchall()]
    if "tx_hash" not in wallet_cols: c.execute("ALTER TABLE wallet_requests ADD COLUMN tx_hash TEXT")
    if "credited_amount" not in wallet_cols: c.execute("ALTER TABLE wallet_requests ADD COLUMN credited_amount REAL")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_wallet_tx_hash_unique ON wallet_requests(tx_hash) WHERE tx_hash IS NOT NULL AND tx_hash <> ''")
    c.commit(); c.close()

def send_code(email, code):
    if not all([SMTP_HOST, SMTP_USER, SMTP_PASS, SMTP_FROM]):
        return False
    msg=EmailMessage()
    msg["Subject"]="Код подтверждения MAVERO"
    msg["From"]=SMTP_FROM; msg["To"]=email
    msg.set_content(f"Ваш код подтверждения MAVERO: {code}\nКод действует 10 минут. Если вы не регистрировались, проигнорируйте письмо.")
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as s:
        s.starttls(); s.login(SMTP_USER, SMTP_PASS); s.send_message(msg)
    return True

CSS = """
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#0b0c0f;color:#f4f4f5;font:15px Inter,Arial,sans-serif;background-image:radial-gradient(ellipse at 75% -10%,#2b1708 0,transparent 38%)}a{color:inherit;text-decoration:none}
header{min-height:76px;padding:0 max(4%,calc((100% - 1320px)/2));display:flex;align-items:center;gap:20px;border-bottom:1px solid #292a30;background:#101115;position:sticky;top:0;z-index:20;box-shadow:0 8px 25px #0005}
.logo{font-size:28px;font-weight:950;letter-spacing:-1.5px;white-space:nowrap}.logo b,.accent{color:#ff850e}.search{flex:1;max-width:680px;margin-left:12px}.search input{width:100%;margin:0;background:#1a1b20;border:1px solid #34353d;border-radius:12px;padding:14px 17px}
.head-chat{width:46px;height:46px;border-radius:50%;display:grid;place-items:center;background:#202126;border:1px solid #41434b;flex-shrink:0;transition:.2s}.head-chat svg{width:22px;height:22px;fill:none;stroke:#ff9b32;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}.head-chat:hover{border-color:#ff850e;color:#ff9b32;transform:translateY(-2px)}.head-support{white-space:nowrap;color:#ddd;font-weight:700}.head-support:hover{color:#ff9b32}.head-profile{display:flex;align-items:center;gap:10px;max-width:210px;white-space:nowrap;overflow:hidden;padding:5px 12px 5px 6px;border-radius:28px;background:#202126;border:1px solid #45464d;transition:.2s}.head-profile:hover{border-color:#ff850e}.head-profile img,.avatar-fallback{width:44px;height:44px;border-radius:50%;object-fit:cover;background:#292a30;border:2px solid #ff850e;display:grid;place-items:center;flex-shrink:0}.head-profile b{overflow:hidden;text-overflow:ellipsis;font-size:14px}.head-login{white-space:nowrap}.head-logout{white-space:nowrap}
.wrap{max-width:1540px;width:calc(100% - 48px);margin:28px auto;padding:0 12px}.layout{display:block;min-width:0}.side{display:none}
.hero{padding:48px 46px;min-height:290px;position:relative;overflow:hidden;background:linear-gradient(90deg,rgba(8,9,12,.98),rgba(8,9,12,.68)),url('/static/mavero-bg.png') center/cover;border:1px solid #63350e;border-radius:20px;box-shadow:0 18px 55px #0006}.hero:after{content:'M';position:absolute;right:8%;top:-65px;font-size:300px;font-weight:1000;color:#ff850e0c;pointer-events:none}.hero h1{font-size:clamp(38px,5vw,62px);line-height:1.04;margin:7px 0 15px;letter-spacing:-2px}.hero p{font-size:17px;max-width:590px;line-height:1.6}.eyebrow{color:#ff9a32;text-transform:uppercase;letter-spacing:3px;font-size:12px;font-weight:800}
.promo-strip{display:flex;align-items:center;justify-content:space-between;gap:14px;margin:16px 0 26px;padding:15px 20px;background:#17181d;border:1px solid #34353a;border-radius:14px}.promo-strip b{color:#ff9b32}.promo-strip span{color:#b9bac0}
.home-global-chat{display:flex;align-items:center;gap:22px;width:100%;margin:0 0 28px;padding:25px 28px;background:linear-gradient(112deg,#2b1a0d 0%,#1b1b20 48%,#15161b 100%);border:1px solid #75451f;border-radius:18px;box-shadow:0 14px 36px #0005;transition:transform .2s,border-color .2s,box-shadow .2s}.home-global-chat:hover{transform:translateY(-3px);border-color:#ff850e;box-shadow:0 18px 42px #0007,0 0 28px #ff850e12}.home-global-chat-icon{width:68px;height:68px;flex:0 0 68px;border-radius:19px;display:grid;place-items:center;background:linear-gradient(145deg,#ff9a24,#f16a00);font-size:32px;box-shadow:0 9px 24px #ff790033}.home-global-chat-copy{min-width:0;flex:1}.home-global-chat-copy h2{margin:5px 0;font-size:clamp(23px,3vw,30px)}.home-global-chat-copy p{margin:0;color:#c0c0c5;line-height:1.5}.home-global-chat-action{white-space:nowrap;padding:13px 18px;border-radius:11px;background:#ff850e;color:#17100a;font-weight:900}.home-global-chat-action b{margin-left:8px;font-size:18px}
.btn{display:inline-block;background:linear-gradient(135deg,#ff9a24,#ff6d00);color:#17100a;padding:13px 19px;border:0;border-radius:11px;font-weight:900;cursor:pointer;box-shadow:0 7px 22px #ff79002e;transition:transform .2s,filter .2s}.btn:hover{transform:translateY(-2px);filter:brightness(1.08)}.btn2{background:#25262c;color:#fff;border:1px solid #444}
input,textarea,select{width:100%;padding:14px;margin:7px 0 15px;background:#101115;color:white;border:1px solid #393a41;border-radius:11px;outline:none}input:focus,textarea:focus{border-color:#ff850e;box-shadow:0 0 0 3px #ff850e1a}
.cats,.grid,.chips{display:grid;gap:15px;margin:20px 0 32px}.cats{grid-template-columns:repeat(4,1fr)}.grid{grid-template-columns:repeat(3,1fr)}.chips{grid-template-columns:repeat(3,1fr)}.game-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:13px;margin:18px 0 30px}.game-link{display:flex;align-items:center;gap:14px;padding:16px;border:1px solid #303137;border-radius:15px;background:linear-gradient(145deg,#1c1d22,#121317);transition:.22s;min-height:82px}.game-link:hover{border-color:#ff850e;transform:translateY(-3px);box-shadow:0 12px 28px #0006}.game-link .game-icon{width:64px;height:64px;border-radius:18px;flex-shrink:0;margin:0}.game-link b{font-size:16px}.game-link small{display:block;color:#999;margin-top:4px}.cat{text-align:center;padding:24px 12px;cursor:pointer;transition:.22s;min-height:150px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px}.cat:hover,.product:hover{transform:translateY(-4px);border-color:#a85a17;box-shadow:0 15px 35px #0008}.bubble{width:76px;height:76px;border-radius:23px;margin:0 auto;background:linear-gradient(145deg,#282a30,#15161a);border:1px solid #4b3b2b;display:grid;place-items:center;font-size:22px;font-weight:950;color:#ff9b37;box-shadow:inset 0 0 22px #ff850e12,0 8px 20px #0005}.game-icon{width:82px;height:82px;border-radius:23px;display:grid;place-items:center;flex-shrink:0;background:linear-gradient(145deg,#292b31,#17181d);border:1px solid #44464e;box-shadow:0 9px 22px #0005,inset 0 1px #ffffff0b;position:relative;overflow:hidden}.game-icon:after{content:"";position:absolute;inset:auto 10px 0;height:3px;border-radius:5px;background:#ff8a18;opacity:.85}.game-icon svg{width:72%;height:72%;fill:none;stroke:#f2f2f4;stroke-width:2.8;stroke-linecap:round;stroke-linejoin:round}.game-icon .word{font:900 11px Arial,sans-serif;fill:#fff;stroke:none;letter-spacing:-.4px}.game-icon.minecraft{background:linear-gradient(145deg,#345c35,#17291b);border-color:#527e4d}.game-icon.roblox{background:linear-gradient(145deg,#34363c,#191a1f)}.game-icon.telegram{background:linear-gradient(145deg,#1476a9,#12344b);border-color:#287eaa}.game-icon.steam{background:linear-gradient(145deg,#253b56,#151c29)}.game-icon.epic{background:linear-gradient(145deg,#37383e,#191a20)}.game-icon.pubg{background:linear-gradient(145deg,#77613a,#2c261b)}.game-icon.blackrussia{background:linear-gradient(145deg,#49301f,#1c1714)}.game-icon.pompeii{background:linear-gradient(145deg,#50321e,#1e1713)}
.cat b{font-size:15px}.product{display:block;padding:16px;transition:.2s;background:linear-gradient(145deg,#191a1f,#111216);border:1px solid #2d2e33;border-radius:18px;box-shadow:0 12px 35px #0003}.product .pic{height:150px;border-radius:13px;display:grid;place-items:center;background:linear-gradient(135deg,#282a30,#3b210e);display:grid;place-items:center;color:#ff9a32;font-size:42px;font-weight:950;letter-spacing:-2px;border:1px solid #49321e}.product .pic .game-icon{width:88px;height:88px}.muted{color:#a7a7ad}.price{font-size:21px;font-weight:900;color:#ff9b32}.box,.card{background:linear-gradient(145deg,#191a1f,#111216);border:1px solid #2d2e33;border-radius:18px;box-shadow:0 12px 35px #0003}.box{padding:25px;margin:14px 0}.notice{background:#33200e;border:1px solid #70400d;padding:13px;border-radius:11px;margin:12px 0}.section-head{display:flex;align-items:end;justify-content:space-between;gap:15px;margin-top:34px}.section-head h2{margin-bottom:0}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:24px 0}.stat{padding:17px;border-radius:14px;background:#202126;border:1px solid #34353a}.stat strong{display:block;font-size:25px;color:#ff9b32;margin-top:7px}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;border-bottom:1px solid #333}footer{text-align:center;color:#777;padding:35px}.game-chat-banner{display:flex;align-items:center;justify-content:space-between;gap:15px;padding:18px 20px;margin:18px 0;background:linear-gradient(120deg,#21170f,#17181d);border:1px solid #694019;border-radius:16px}.game-chat-banner p{margin:5px 0 0;color:#aaa}.profile-shell{max-width:1050px;margin:12px auto}.profile-cover{padding:30px 32px;background:linear-gradient(120deg,#24170d,#17181d);border:1px solid #62401f;border-radius:20px 20px 0 0}.profile-cover h1{font-size:clamp(30px,5vw,46px);margin:8px 0}.profile-cover p{color:#aaa;margin:0}.profile-box{border-radius:0 0 20px 20px;margin-top:0}.avatar-preview{width:88px;height:88px;border-radius:50%;object-fit:cover;border:2px solid #ff850e}.chat-stream{display:flex;flex-direction:column;gap:10px;max-height:62vh;overflow:auto;padding:6px}.chat-message{padding:13px 15px;border:1px solid #34353a;background:#1a1b20;border-radius:14px}.chat-message b{color:#ffab50}.chat-message p{margin:7px 0;white-space:pre-wrap;overflow-wrap:anywhere}.chat-compose{position:sticky;bottom:0;background:#141519;padding-top:10px}.owner-prefix{display:inline-block;margin-right:5px;padding:3px 7px;border-radius:6px;background:#ff850e20;border:1px solid #ff850e80;color:#ff9a32;font-size:10px;font-weight:950;letter-spacing:1px;text-transform:uppercase;vertical-align:2px}.owner-name{color:#ff941f!important;text-shadow:0 0 12px #ff850e55;font-weight:950}.chat-user-name{color:#f4f4f5}.chat-author{display:flex;align-items:center;gap:5px;margin-bottom:5px}
@media(max-width:1100px){.game-grid{grid-template-columns:repeat(3,1fr)}}
@media(max-width:850px){.game-grid{grid-template-columns:repeat(2,1fr)}.cats{grid-template-columns:repeat(3,1fr)}.grid{grid-template-columns:repeat(2,1fr)}.chips{grid-template-columns:repeat(2,1fr)}header{gap:12px}}
@media(max-width:560px){.home-global-chat{gap:12px;padding:16px;align-items:flex-start;flex-wrap:wrap}.home-global-chat-icon{width:52px;height:52px;flex-basis:52px;border-radius:15px;font-size:25px}.home-global-chat-copy{flex:1 1 calc(100% - 70px)}.home-global-chat-copy p{font-size:13px}.home-global-chat-action{margin-left:64px;padding:10px 14px}.home-global-chat{margin-bottom:22px}header{min-height:62px;padding:8px 10px;gap:8px;flex-wrap:wrap}.logo{font-size:21px}.search{order:10;flex:0 0 100%;max-width:none;margin:0}.head-chat{width:39px;height:39px;font-size:17px;margin-left:auto}.head-support{font-size:12px}.head-profile{max-width:132px;gap:6px;padding:4px 9px 4px 4px;font-size:12px}.head-profile img,.avatar-fallback{width:39px;height:39px}.head-profile b{font-size:12px}.head-login,.head-logout{padding:9px 11px;font-size:12px}.wrap{width:calc(100% - 20px);margin:13px auto;padding:0}.hero{padding:29px 21px;min-height:245px;border-radius:16px}.hero h1{font-size:36px}.hero p{font-size:14px}.promo-strip{padding:13px;align-items:flex-start;flex-direction:column}.game-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.game-link{padding:11px;gap:9px;min-height:76px;font-size:13px}.game-link .game-icon{width:52px;height:52px;border-radius:14px}.game-link .game-icon svg{width:75%;height:75%}.game-link b{font-size:13px}.game-link small{font-size:10px}.cats{grid-template-columns:repeat(2,1fr);gap:10px}.cat{padding:16px 7px;min-height:126px}.bubble{width:62px;height:62px}.grid{grid-template-columns:1fr}.stats{grid-template-columns:1fr}.box{padding:17px}.game-chat-banner{padding:14px;align-items:flex-start;flex-direction:column}.section-head{margin-top:25px}}
.locked-nickname{padding:13px 15px;border:1px solid #41434b;border-radius:11px;background:#202126;font-weight:800;display:flex;align-items:center;justify-content:space-between;gap:10px}.locked-nickname span{font-size:11px;color:#ff9b32;white-space:nowrap}
.profile-grid{display:grid;grid-template-columns:minmax(0,.9fr) minmax(0,1.1fr);gap:18px;margin-top:18px}.profile-id{display:flex;align-items:center;gap:16px;margin-bottom:20px}.profile-id h2{margin:0 0 5px}.avatar-preview{width:88px;height:88px;border-radius:50%;object-fit:cover;border:3px solid #ff850e}.avatar-empty{display:grid;place-items:center;font-size:30px;background:#24252b}.wallet-balance{font-size:42px;font-weight:950;color:#ff9b32;margin-top:16px}.wallet-actions{display:grid;grid-template-columns:1fr 1fr;gap:14px}.wallet-actions form{padding:16px;background:#15161b;border:1px solid #33353d;border-radius:14px}.wallet-actions input,.wallet-actions select,.promo-create input{width:100%;margin:7px 0 10px}.wallet-actions .btn{width:100%}.wallet-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;padding:13px 0;border-bottom:1px solid #303138}.wallet-row small{width:100%;color:#9b9ca4}.profile-links{margin-top:18px}.profile-link{display:flex;align-items:center;justify-content:space-between;padding:16px 14px;margin:8px 0;background:#191a20;border:1px solid #34353a;border-radius:12px;transition:.18s}.profile-link:hover{border-color:#ff850e;transform:translateX(3px)}.promo-activate{margin:20px 0}.promo-activate>div{display:flex;gap:10px}.promo-activate input{flex:1}.owner-tools{border-color:#8a4b13}.promo-create{max-width:560px}.promo-create label{display:block;margin-top:12px}.big-chat{background:#121318;border:1px solid #34353b;border-radius:18px;overflow:hidden;box-shadow:0 18px 55px #0006;min-height:calc(100vh - 150px);display:flex;flex-direction:column}.chat-heading{padding:24px 28px;background:linear-gradient(110deg,#1d1e24,#17181d);border-bottom:1px solid #303139;display:flex;justify-content:space-between;align-items:center;gap:15px}.chat-heading h1{margin:5px 0}.chat-heading p{margin:0;color:#a6a7af}.chat-live{font-size:12px;color:#b9bac0;white-space:nowrap}.chat-live i{display:inline-block;width:8px;height:8px;background:#37c978;border-radius:50%;margin-right:7px}.chat-stream{height:min(64vh,720px);min-height:420px;overflow:auto;padding:20px 26px;background:radial-gradient(ellipse at 50% 0,#1d1a17 0,transparent 55%),#111216;scroll-behavior:smooth}.chat-message{display:flex;gap:12px;padding:13px 0;border-bottom:1px solid #282930}.chat-avatar{width:40px;height:40px;flex:0 0 40px;border-radius:50%;background:#27282f;border:1px solid #484951;display:grid;place-items:center;overflow:hidden;color:#ff9b32}.chat-avatar img{width:100%;height:100%;object-fit:cover}.chat-content{min-width:0;flex:1}.chat-top{display:flex;justify-content:space-between;align-items:center;gap:10px}.chat-top time{font-size:11px;color:#7f818a;white-space:nowrap}.chat-message p{margin:6px 0 0;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.55}.chat-compose{display:flex;align-items:stretch;gap:12px;padding:18px 22px;background:#191a20;border-top:1px solid #303139}.chat-compose textarea{flex:1;min-height:58px;max-height:150px;resize:vertical;margin:0;background:#101115;border:1px solid #393a43;border-radius:12px;padding:15px}.chat-compose button{align-self:stretch;min-width:145px}.chat-footer{display:flex;justify-content:space-between;gap:12px;padding:12px 22px;color:#858791;font-size:12px}.chat-footer a{color:#ff9b32}.chat-empty{text-align:center;padding:80px 10px;color:#a0a1a8}.chat-empty b{font-size:22px;color:#fff}.notice{line-height:1.55}
.inline-form{display:inline-block;margin:4px 6px 4px 0}.inline-form .btn{padding:9px 13px;font-size:12px}.owner-wallet-row{align-items:flex-start}.chat-compose button:disabled{opacity:.55;cursor:wait}.chat-login-note{padding:18px 22px}.head-chat:hover svg{stroke:#fff}
@media(max-width:760px){.profile-grid{grid-template-columns:1fr}.wallet-actions{grid-template-columns:1fr}.chat-heading{padding:18px;align-items:flex-start;flex-direction:column}.chat-stream{height:60vh;min-height:340px;padding:14px}.chat-compose{padding:12px;flex-direction:column}.chat-compose button{min-height:48px}.chat-footer{padding:10px 14px;flex-direction:column}.chat-avatar{width:34px;height:34px;flex-basis:34px}.chat-top{align-items:flex-start}.chat-top time{font-size:10px}.promo-activate>div{flex-direction:column}}

.payment-requisite{padding:16px;margin:12px 0;background:#17181e;border:1px solid #3a3b43;border-radius:12px;display:flex;flex-direction:column;gap:7px}.payment-requisite small{color:#a5a6ae}.payment-requisite b{font-size:18px;color:#ffad55}.payment-requisite+form{margin-top:16px}
"""
PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#101115"><title>{{title}} — MAVERO</title><style>{{css}}</style></head><body>
<header><a class="logo" href="/">MAVERO<b>.</b></a><form class="search" action="/search"><input name="q" placeholder="Найти игру, аккаунт или товар..." value="{{q}}"></form><a class="head-chat" href="/chats" title="Общий чат" aria-label="Общий чат"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-5 4v-4.4A2.5 2.5 0 0 1 4 13.5z"/></svg></a><a href="https://t.me/MaveroSupport" class="head-support" title="Поддержка в Telegram" target="_blank" rel="noopener">Поддержка</a>{% if uid %}<a class="head-profile" href="/profile" title="Мой профиль">{% if avatar %}<img src="{{avatar}}" alt="Аватар">{% else %}<span class="avatar-fallback">◉</span>{% endif %}<b>{% if owner %}<span class="owner-prefix">{{owner_prefix}}</span>{% endif %}{{nickname or user}}</b></a>{% else %}<a class="btn head-login" href="/login">Войти</a>{% endif %}</header>
<div class="wrap"><div class="layout"><main>{% for m in get_flashed_messages() %}<div class="notice">{{m}}</div>{% endfor %}{{body|safe}}</main></div></div><footer>MAVERO MARKET · V8</footer></body></html>"""

def page(title, body, q=""):
    user_data=None
    if session.get("uid"):
        c=conn(); user_data=c.execute("SELECT email,nickname,avatar FROM users WHERE id=?",(session["uid"],)).fetchone(); c.close()
    return render_template_string(PAGE,title=title,body=body,css=CSS,user=(user_data["email"].split("@")[0] if user_data else ""),nickname=(user_data["nickname"] if user_data else ""),avatar=(user_data["avatar"] if user_data else ""),uid=session.get("uid"),q=q,owner=(is_owner_email(user_data["email"]) if user_data else False),owner_prefix=OWNER_PREFIX)


def safe_next_url(value):
    """Allow only local relative paths for post-login redirects."""
    value=(value or "").strip()
    if value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return url_for("profile")

def login_required(fn):
    @wraps(fn)
    def w(*a,**k):
        if not session.get("uid"): flash("Сначала войдите в аккаунт."); return redirect(url_for("login"))
        return fn(*a,**k)
    return w

def admin_required(fn):
    @wraps(fn)
    def w(*a,**k):
        if not session.get("admin") and not session.get("owner"): return redirect(url_for("admin_login"))
        return fn(*a,**k)
    return w

def owner_required(fn):
    @wraps(fn)
    def w(*a,**k):
        if not session.get("uid"):
            flash("Войдите под аккаунтом владельца."); return redirect(url_for("login"))
        c=conn(); row=c.execute("SELECT email FROM users WHERE id=?",(session["uid"],)).fetchone(); c.close()
        if not row or not is_owner_email(row["email"]): abort(403)
        return fn(*a,**k)
    return w

@app.route("/")
def home():
    c=conn()
    if session.get("uid"):
        fav=c.execute("SELECT game FROM game_visits WHERE user_id=? ORDER BY visits DESC,last_visit DESC LIMIT 8",(session["uid"],)).fetchall()
        your=[r["game"] for r in fav]
    else: your=[]
    top=c.execute("SELECT game,COUNT(*) n FROM listings WHERE status='Одобрено' GROUP BY game ORDER BY n DESC LIMIT 8").fetchall()
    ps=c.execute("SELECT * FROM listings WHERE status='Одобрено' ORDER BY id DESC LIMIT 6").fetchall(); c.close()
    def game_links(names):
        return ''.join(f'<a class="game-link" href="/game/{g}">{game_icon(g)}<span class="game-label"><b>{g}</b><small>Аккаунты · Предметы · Услуги</small></span></a>' for g in names)
    your_html=game_links(your) if your else '<p class="muted">Открывай игры и категории — недавно просмотренные площадки появятся здесь.</p>'
    top_html=game_links([r['game'] for r in top] or list(CATEGORIES)[:8])
    pshtml=''.join(f'<a class="card product" href="/listing/{p["id"]}"><div class="pic">{game_icon(p["game"])}</div><h3>{p["title"]}</h3><p class="muted">{p["game"]} · {p["kind"]}</p><span class="price">{p["price"]} ₽</span></a>' for p in ps) or '<div class="card box"><h3>Пока нет объявлений</h3><p class="muted">Здесь появятся предложения продавцов после модерации.</p></div>'
    body=f'''<section class="hero"><div class="eyebrow">MAVERO MARKET</div><h1>Покупай и продавай<br><span class="accent">в игровом мире</span></h1><p class="muted">Аккаунты, внутриигровая валюта, предметы и услуги. Выбирай площадку, находи предложения и общайся с продавцами.</p><div style="display:flex;gap:12px;flex-wrap:wrap"><a class="btn" href="/catalog">Перейти в каталог →</a>{('<a class="btn" style="background:#e87912" href="/profile#wallet">Пополнить баланс</a>' if session.get("uid") else '<a class="btn" style="background:#e87912" href="/login">Пополнить баланс</a>')}</div></section><a class="promo-strip" href="https://t.me/MaveroSite" target="_blank" rel="noopener"><span><b>🎁 Розыгрыши MAVERO в Telegram</b><br><span>Новости, акции и розыгрыши — присоединяйся к каналу @MaveroSite</span></span><strong class="accent">Открыть канал →</strong></a>
    <a class="home-global-chat" href="/chats" aria-label="Открыть общий чат MAVERO">
      <div class="home-global-chat-icon" aria-hidden="true">💬</div>
      <div class="home-global-chat-copy"><span class="eyebrow">СООБЩЕСТВО MAVERO</span><h2>Общий чат</h2><p>Общайся со всеми пользователями MAVERO. Сообщения и история переписки сохраняются.</p></div>
      <span class="home-global-chat-action">Открыть чат <b>→</b></span>
    </a>
    <div class="section-head"><div><div class="eyebrow">Твоя история</div><h2>Ваши игры</h2></div></div><div class="game-grid">{your_html}</div>
    <div class="section-head"><div><div class="eyebrow">Выбирай площадку</div><h2>Все игры и приложения</h2></div><a class="accent" href="/catalog">Весь каталог →</a></div><div class="game-grid">{game_links(list(CATEGORIES))}</div>
    <div class="section-head"><div><div class="eyebrow">Популярное на MAVERO</div><h2>Топ площадок</h2></div></div><div class="game-grid">{top_html}</div>
    <div class="section-head"><div><div class="eyebrow">Новые предложения</div><h2>Популярные товары</h2></div></div><div class="grid">{pshtml}</div>'''
    return page("Главная",body)

@app.route("/catalog")
def catalog():
    cats="".join(f'<a class="card cat" href="/game/{g}">{game_icon(g)}<b>{g}</b><span class="muted">Смотреть категории</span></a>' for g in CATEGORIES)
    return page("Каталог",f'<div class="eyebrow">MAVERO MARKET</div><h1>Каталог игр и приложений</h1><p class="muted">Сначала выбери площадку — затем нужную категорию товара. Внутри будут только подходящие объявления.</p><div class="cats">{cats}</div>')

@app.route("/game/<game>")
def game(game):
    if game not in CATEGORIES: abort(404)
    if session.get("uid"):
        c=conn(); c.execute("INSERT INTO game_visits(user_id,game,visits,last_visit) VALUES(?,?,1,CURRENT_TIMESTAMP) ON CONFLICT(user_id,game) DO UPDATE SET visits=visits+1,last_visit=CURRENT_TIMESTAMP",(session["uid"],game)); c.commit(); c.close()
    chips="".join(f'<a class="card cat" href="/browse/{game}/{kind}"><div class="bubble">✦</div><b>{kind}</b><span class="muted">Перейти к предложениям →</span></a>' for kind in CATEGORIES[game])
    return page(game,f'<div class="eyebrow"><a href="/catalog">Каталог</a> / {game}</div><h1>{game}</h1><p class="muted">Выбери тип товара, чтобы открыть отдельную витрину объявлений.</p><div class="game-chat-banner"><div><b>💬 Чат сообщества {game}</b><p>Общайся с другими пользователями этой игры.</p></div><a class="btn" href="/game-chat/{game}">Открыть чат →</a></div><div class="chips">{chips}</div><a class="btn btn2" href="/catalog">← Все площадки</a>')

@app.route("/browse/<game>/<kind>")
def browse(game,kind):
    if game not in CATEGORIES or kind not in CATEGORIES[game]: abort(404)
    sort=request.args.get("sort","new")
    min_price=request.args.get("min", "").strip(); max_price=request.args.get("max", "").strip()
    q=request.args.get("q", "").strip()[:100]
    server=request.args.get("server", "").strip()[:80]
    order_sql={"new":"id DESC","old":"id ASC","cheap":"price ASC,id DESC","expensive":"price DESC,id DESC"}.get(sort,"id DESC")
    clauses=["game=?","kind=?","status='Одобрено'"]; params=[game,kind]
    try:
        if min_price: clauses.append("price>=?"); params.append(max(0,int(min_price)))
        if max_price: clauses.append("price<=?"); params.append(max(0,int(max_price)))
    except ValueError: min_price=max_price=""
    if q:
        clauses.append("(title LIKE ? OR description LIKE ?)"); params.extend([f"%{q}%",f"%{q}%"])
    if server:
        clauses.append("(title LIKE ? OR description LIKE ?)"); params.extend([f"%{server}%",f"%{server}%"])
    c=conn(); ps=c.execute("SELECT * FROM listings WHERE "+" AND ".join(clauses)+" ORDER BY "+order_sql,params).fetchall(); c.close()
    cards="".join(f'<a class="card product" href="/listing/{p["id"]}"><div class="pic">{game_icon(game)}</div><h3>{p["title"]}</h3><p class="muted">{p["description"][:150]}</p><p class="muted">Продавец #{p["user_id"]}</p><span class="price">{p["price"]} ₽</span></a>' for p in ps) or '<div class="card box"><h3>Пока нет объявлений</h3><p class="muted">Подходящих предложений не найдено.</p></div>'
    sell=f'<p><a class="btn" href="/sell/{game}/{kind}">＋ Разместить объявление</a></p>' if session.get("uid") else '<p class="muted"><a class="accent" href="/login">Войди</a>, чтобы разместить объявление.</p>'
    server_options={"Minecraft":["Любой сервер","FunTime","Spacetime","ReallyWorld","HolyWorld","BlockCrash","MineBlaze","SunRise","DexLand","Cristalix","Hypixel","UniversCraft","ReallyWorld Lite","Vanilla","Anarchy"],"Black Russia":["Любой сервер"]+[f"Сервер {i}" for i in range(1,31)],"Pompeii":["Любой сервер"]+[f"Сервер {i}" for i in range(1,21)],"Standoff 2":["Любой сервер","Европа","Азия","Россия"],"PUBG":["Любой сервер","Европа","Азия","Северная Америка"],"Roblox":["Любой сервер"]}
    if game in server_options:
        opts="".join(f'<option value="{v}" {"selected" if server==v else ""}>{v}</option>' for v in server_options[game] if v=="Любой сервер" or v==server or v!="Любой сервер")
        server_filter=f'<label>Сервер / проект<select name="server">{opts}</select></label>'
        if server=="Любой сервер": server=""
    else: server_filter=""
    form=f'''<form method="get" class="box" style="display:flex;gap:10px;flex-wrap:wrap;align-items:end">
    <label>Поиск по названию и описанию<input name="q" value="{q}" placeholder="Что именно ищешь?"></label>{server_filter}
    <label>Сортировка<select name="sort"><option value="new" {"selected" if sort=="new" else ""}>Сначала новые</option><option value="old" {"selected" if sort=="old" else ""}>Сначала старые</option><option value="cheap" {"selected" if sort=="cheap" else ""}>Сначала дешевле</option><option value="expensive" {"selected" if sort=="expensive" else ""}>Сначала дороже</option></select></label>
    <label>Цена от<input name="min" type="number" min="0" value="{min_price}" placeholder="0"></label><label>Цена до<input name="max" type="number" min="0" value="{max_price}" placeholder="без лимита"></label><button class="btn">Найти</button><a class="btn btn2" href="/browse/{game}/{kind}">Сбросить</a></form>'''
    return page(kind,f'<div class="eyebrow"><a href="/catalog">Каталог</a> / <a href="/game/{game}">{game}</a> / {kind}</div><h1>{kind} — {game}</h1><p class="muted">Поиск по названию и описанию, фильтры и сортировка предложений.</p>{form}{sell}<div class="grid">{cards}</div>')

@app.route("/search")
def search():
    q=request.args.get("q","").strip()
    if not q: return redirect(url_for("catalog"))
    needle=f"%{q}%"
    c=conn(); ps=c.execute("SELECT * FROM listings WHERE status='Одобрено' AND (title LIKE ? OR game LIKE ? OR kind LIKE ? OR description LIKE ?) ORDER BY id DESC",(needle,needle,needle,needle)).fetchall(); c.close()
    cards="".join(f'<a class="card product" href="/listing/{p["id"]}"><div class="pic">{game_icon(p["game"])}</div><h3>{p["title"]}</h3><p class="muted">{p["game"]} · {p["kind"]}</p><span class="price">{p["price"]} ₽</span></a>' for p in ps)
    matching=[g for g in CATEGORIES if q.lower() in g.lower()]
    shortcuts="".join(f'<a class="card cat" href="/game/{g}">{game_icon(g)}<b>{g}</b><span class="muted">Открыть площадку →</span></a>' for g in matching)
    shortcut_block=('<h2>Игры и приложения</h2><div class="cats">'+shortcuts+'</div>') if shortcuts else ""
    body=f'<div class="eyebrow">Поиск по MAVERO</div><h1>Результаты: {q}</h1>{shortcut_block}<h2>Объявления</h2><div class="grid">{cards or "<p class=muted>Подходящих объявлений пока нет.</p>"}</div>'
    return page("Поиск",body,q)

@app.route("/register",methods=["GET","POST"])
def register():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower(); password=request.form.get("password",""); captcha=request.form.get("captcha","")
        a=session.get("cap_a"); b=session.get("cap_b")
        if not email or len(password)<8 or not a or captcha!=str(a+b):
            flash("Проверьте почту, пароль (минимум 8 символов) и капчу.")
        elif not all([SMTP_HOST,SMTP_USER,SMTP_PASS,SMTP_FROM]):
            flash("Подтверждение почты пока не настроено: добавьте SMTP_HOST, SMTP_USER, SMTP_PASS и SMTP_FROM в окружение Termux.")
        else:
            code=f"{secrets.randbelow(1000000):06d}"
            c=conn(); old=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
            if old and old["verified"]:
                c.close(); flash("Этот адрес уже зарегистрирован. Войдите в аккаунт.")
            else:
                try:
                    if old:
                        c.execute("UPDATE users SET password=? WHERE email=?",(generate_password_hash(password),email))
                    else:
                        cur=c.execute("INSERT INTO users(email,password) VALUES(?,?)",(email,generate_password_hash(password)))
                        assign_public_id(c,cur.lastrowid,email)
                    c.execute("INSERT OR REPLACE INTO codes(email,code,expires) VALUES(?,?,?)",(email,code,int(time.time())+600)); c.commit(); c.close()
                    try: send_code(email,code)
                    except Exception as e:
                        flash("Не удалось отправить письмо. Проверьте SMTP-настройки и попробуйте снова.")
                        return redirect(url_for("register"))
                    session["verify_email"]=email; flash("Код подтверждения отправлен на вашу почту. Он действует 10 минут."); return redirect(url_for("verify"))
                except sqlite3.IntegrityError:
                    c.close(); flash("Не удалось создать аккаунт. Проверьте введённые данные.")
    a,b=secrets.randbelow(8)+1,secrets.randbelow(8)+1; session["cap_a"],session["cap_b"]=a,b
    body=f'<div class="box"><div class="eyebrow">Новый аккаунт</div><h1>Регистрация в MAVERO</h1><p class="muted">Создай аккаунт, подтверди адрес электронной почты и получи доступ к профилю и размещению объявлений.</p><form method="post"><label>Электронная почта</label><input name="email" type="email" autocomplete="email" placeholder="name@example.com" required><label>Пароль</label><input name="password" type="password" minlength="8" autocomplete="new-password" placeholder="Минимум 8 символов" required><label>Проверка: {a} + {b} = ?</label><input name="captcha" inputmode="numeric" required><button class="btn">Создать аккаунт →</button></form><p class="muted">Регистрируясь, вы соглашаетесь с <a class="accent" href="/privacy">политикой конфиденциальности</a>.</p><a class="accent" href="/login">Уже есть аккаунт? Войти</a></div>'
    return page("Регистрация",body)

@app.route("/verify",methods=["GET","POST"])
def verify():
    email=session.get("verify_email")
    if not email: return redirect(url_for("register"))
    if request.method=="POST":
        code=request.form.get("code",""); c=conn(); row=c.execute("SELECT * FROM codes WHERE email=?",(email,)).fetchone()
        if row and row["code"]==code and row["expires"]>int(time.time()):
            c.execute("UPDATE users SET verified=1 WHERE email=?",(email,)); c.execute("DELETE FROM codes WHERE email=?",(email,)); c.commit(); c.close()
            session.pop("verify_email",None); flash("Почта подтверждена. Теперь войдите."); return redirect(url_for("login"))
        c.close(); flash("Неверный или просроченный код.")
    return page("Подтверждение почты",'<div class="box"><div class="eyebrow">Почти готово</div><h1>Подтвердите почту</h1><p class="muted">Введите шестизначный код, отправленный на ваш адрес. Код действует 10 минут.</p><form method="post"><input name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" placeholder="000000" required><button class="btn">Подтвердить почту</button></form><form method="post" action="/resend-code"><button class="btn btn2">Отправить код повторно</button></form></div>')

@app.route("/resend-code",methods=["POST"])
def resend_code():
    email=session.get("verify_email")
    if not email: return redirect(url_for("register"))
    code=f"{secrets.randbelow(1000000):06d}"
    try:
        send_code(email,code)
        c=conn(); c.execute("INSERT OR REPLACE INTO codes(email,code,expires) VALUES(?,?,?)",(email,code,int(time.time())+600)); c.commit(); c.close()
        flash("Новый код отправлен на почту.")
    except Exception:
        flash("Не удалось отправить письмо. Проверьте SMTP-настройки.")
    return redirect(url_for("verify"))

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower(); pw=request.form.get("password","")
        c=conn(); u=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone(); c.close()
        if u and u["password"] and check_password_hash(u["password"],pw) and u["verified"]:
            session["uid"]=u["id"]; session["email"]=u["email"]
            if is_owner_email(u["email"]): session["owner"]=True
            return redirect(safe_next_url(request.args.get("next")))
        flash("Не удалось войти. Используйте Google или старые данные аккаунта V4.")
    body="""<div class="box"><div class="eyebrow">MAVERO MARKET</div><h1>Вход в аккаунт</h1>
    <p class="muted">Войдите через Google. При первом входе профиль создастся автоматически.</p>
    <a class="btn" href="/auth/google?next={{ next_url|urlencode }}">Продолжить с Google →</a>
    <p class="muted" style="margin-top:20px">Есть аккаунт из V4? Можно войти по старой почте и паролю:</p>
    <form method="post"><label>Электронная почта</label><input name="email" type="email" required><label>Пароль</label><input name="password" type="password" required><button class="btn btn2">Войти со старым аккаунтом</button></form></div>"""
    body=body.replace("{{ next_url|urlencode }}", request.args.get("next", ""))
    return page("Вход",body)


@app.route("/auth/google")
def google_login():
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        flash("Google OAuth не настроен. Добавьте GOOGLE_CLIENT_ID и GOOGLE_CLIENT_SECRET в Termux.")
        return redirect(url_for("login"))
    state=secrets.token_urlsafe(32)
    session["google_oauth_state"]=state
    session["google_oauth_next"]=safe_next_url(request.args.get("next")) if request.args.get("next") else url_for("profile")
    params={"client_id":GOOGLE_CLIENT_ID,"redirect_uri":GOOGLE_REDIRECT_URI,
            "response_type":"code","scope":"openid email profile","state":state,
            "prompt":"select_account"}
    return redirect(GOOGLE_AUTH_URL+"?"+urlencode(params))

@app.route("/auth/google/callback")
def google_callback():
    if request.args.get("error"):
        flash("Вход через Google отменён или не выполнен.")
        return redirect(url_for("login"))
    code=request.args.get("code","")
    state=request.args.get("state","")
    expected=session.pop("google_oauth_state",None)
    if not code or not expected or not secrets.compare_digest(state,expected):
        flash("Проверка безопасности Google не пройдена. Попробуйте ещё раз.")
        return redirect(url_for("login"))
    next_url=safe_next_url(session.pop("google_oauth_next", None))
    try:
        token_response=requests.post(GOOGLE_TOKEN_URL,data={
            "code":code,"client_id":GOOGLE_CLIENT_ID,
            "client_secret":GOOGLE_CLIENT_SECRET,"redirect_uri":GOOGLE_REDIRECT_URI,
            "grant_type":"authorization_code"},timeout=15)
        token_response.raise_for_status()
        id_token=token_response.json().get("id_token")
        if not id_token: raise ValueError("Google не вернул ID token")
        info_response=requests.get(GOOGLE_TOKENINFO_URL,params={"id_token":id_token},timeout=15)
        info_response.raise_for_status()
        info=info_response.json()
        if info.get("aud") != GOOGLE_CLIENT_ID or info.get("iss") not in ("accounts.google.com","https://accounts.google.com"):
            raise ValueError("Некорректный токен Google")
        if int(info.get("exp","0")) <= int(time.time()) or info.get("email_verified") not in ("true",True):
            raise ValueError("Почта Google не подтверждена или токен истёк")
        email=info.get("email","").strip().lower()
        sub=info.get("sub","")
        if not email or not sub: raise ValueError("Google не передал email или sub")
        c=conn()
        user=c.execute("SELECT * FROM users WHERE google_sub=?",(sub,)).fetchone()
        if not user:
            user=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
            if user:
                if user["google_sub"] and user["google_sub"] != sub:
                    c.close()
                    raise ValueError("Email связан с другим Google-аккаунтом")
                c.execute("UPDATE users SET google_sub=?, verified=1 WHERE id=?",(sub,user["id"]))
                user=c.execute("SELECT * FROM users WHERE id=?",(user["id"],)).fetchone()
            else:
                cur=c.execute("INSERT INTO users(email,password,verified,google_sub) VALUES(?,NULL,1,?)",(email,sub))
                assign_public_id(c,cur.lastrowid,email)
                user=c.execute("SELECT * FROM users WHERE id=?",(cur.lastrowid,)).fetchone()
        c.commit(); c.close()
        session.clear()
        session["uid"]=user["id"]; session["email"]=user["email"]
        if is_owner_email(user["email"]): session["owner"]=True
        return redirect(next_url)
    except Exception:
        app.logger.exception("Google OAuth callback failed")
        flash("Не удалось завершить вход через Google. Проверьте OAuth-настройки и попробуйте снова.")
        return redirect(url_for("login"))

@app.route("/logout")
def logout():
    session.clear(); return redirect("/")

@app.route("/profile",methods=["GET","POST"])
@login_required
def profile():
    c=conn(); u=c.execute("SELECT * FROM users WHERE id=?",(session["uid"],)).fetchone()
    if u is None:
        c.close(); session.clear(); flash("Аккаунт не найден. Войди заново."); return redirect(url_for("login"))
    if request.method == "POST":
        # Ник можно задать один раз. После сохранения он неизменяемый
        # даже при ручном POST-запросе; аватарку менять по-прежнему можно.
        current_nickname=(u["nickname"] or "").strip()
        nickname=current_nickname
        error=None
        if not current_nickname:
            nickname=(request.form.get("nickname") or "").strip()
            owner=is_owner_email(u["email"])
            valid_owner=bool(re.fullmatch(r"[\w .-]{2,24}",nickname,flags=re.UNICODE))
            valid_user=bool(re.fullmatch(r"[A-Za-z0-9_]{3,24}",nickname))
            if not nickname:
                error="Введи никнейм. Его можно задать только один раз."
            elif not (valid_owner if owner else valid_user):
                error=("Ник владельца: 2–24 символа; разрешены русские/английские буквы, цифры, пробел, _ . -." if owner else "Обычный ник: 3–24 символа, только английские буквы, цифры и _. Русский ник доступен только владельцу.")
        avatar=u["avatar"]
        uploaded=request.files.get("avatar")
        if error is None and uploaded and uploaded.filename:
            ext=os.path.splitext(secure_filename(uploaded.filename))[1].lower()
            if ext not in (".png",".jpg",".jpeg",".webp"):
                error="Аватар должен быть PNG, JPG или WEBP."
            else:
                filename=f"user_{session['uid']}_{secrets.token_hex(8)}{ext}"
                try:
                    uploaded.save(os.path.join(UPLOAD_DIR,filename))
                    avatar="/static/uploads/"+filename
                except Exception:
                    app.logger.exception("Avatar upload failed")
                    error="Не удалось загрузить аватар."
        if error is None:
            try:
                if current_nickname:
                    c.execute("UPDATE users SET avatar=? WHERE id=?",(avatar,session["uid"]))
                    success="Аватарка обновлена. Никнейм изменить нельзя."
                else:
                    c.execute("UPDATE users SET nickname=?,avatar=? WHERE id=?",(nickname,avatar,session["uid"]))
                    success="Никнейм установлен. Изменить его больше нельзя."
                c.commit(); c.close(); flash(success); return redirect(url_for("profile"))
            except sqlite3.Error:
                c.rollback(); app.logger.exception("Profile update failed")
                error="Ошибка базы данных при сохранении профиля."
        flash(error)
    listings=c.execute("SELECT COUNT(*) FROM listings WHERE user_id=?",(session["uid"],)).fetchone()[0]
    tickets=c.execute("SELECT COUNT(*) FROM tickets WHERE user_id=?",(session["uid"],)).fetchone()[0]
    wallet=c.execute("SELECT * FROM wallet_requests WHERE user_id=? ORDER BY id DESC LIMIT 8",(session["uid"],)).fetchall()
    balance=float(u["balance"] or 0); c.close()
    from markupsafe import escape
    avatar_html=f'<img class="avatar-preview" src="{escape(u["avatar"])}">' if u["avatar"] else '<div class="avatar-preview avatar-empty">◉</div>'
    nick=str(u["nickname"] or ""); email=str(u["email"] or ""); own=is_owner_email(email)
    wallet_rows=''.join(f'<div class="wallet-row"><b>{w["request_type"]}</b><span>{w["amount"]:g} ₽ · {w["method"]}</span><small>{w["status"]} · {w["created"]}</small></div>' for w in wallet) or '<p class="muted">Заявок пока нет.</p>'
    owner_link=('<a class="profile-link owner-tools" href="/owner/dashboard">🛡 Панель владельца <span>Открыть →</span></a><a class="profile-link owner-tools" href="/owner/promos">🎟 Управление промокодами <span>→</span></a><a class="profile-link owner-tools" href="/owner/wallet">₽ Заявки кошелька <span>→</span></a>') if own else ''
    return page("Профиль",f'''<div class="profile-shell"><div class="profile-cover"><div class="eyebrow">ЛИЧНЫЙ КАБИНЕТ MAVERO</div><h1>Твой профиль</h1><p>Аккаунт, баланс и настройки.</p></div>
    <div class="profile-grid"><section class="box profile-box"><div class="profile-id">{avatar_html}<div><h2>{escape(nick or email.split('@')[0])}</h2><p class="muted">{escape(email)} · ID: {u["public_id"] or u["id"]}</p></div></div>
    <form method="post" action="/profile" enctype="multipart/form-data">{(f'<label>Никнейм</label><input name="nickname" maxlength="24" value="" placeholder="Например, MAVERO_USER" required><small class="muted">{("Владельцу разрешён русский ник." if own else "Только английские буквы, цифры и _ (3–24 символа).")} Ник можно задать только один раз.</small>' if not nick else f'<label>Никнейм</label><div class="locked-nickname">{escape(nick)} <span>🔒 Не изменяется</span></div><small class="muted">Никнейм закреплён за аккаунтом. Можно менять только аватарку.</small>')}<label>Аватарка</label><input type="file" name="avatar" accept="image/png,image/jpeg,image/webp"><button class="btn">{('Создать ник и сохранить аватарку' if not nick else 'Сохранить аватарку')}</button></form>
    <div class="stats"><div class="stat">Объявления<strong>{listings}</strong></div><div class="stat">Обращения<strong>{tickets}</strong></div></div></section>
    <section class="box wallet-box" id="wallet"><div class="eyebrow">КОШЕЛЁК MAVERO</div><div class="wallet-balance">{balance:.2f} ₽</div><p class="muted">Текущий внутренний баланс</p><div class="wallet-actions"><form method="post" action="/wallet/topup"><h3>Пополнить</h3><input type="number" name="amount" min="1" step="1" placeholder="Сумма в ₽ (эквивалент)" required><select name="method"><option value="СБП / RUB">СБП / рубли</option><option value="USDT">USDT</option><option value="TON">TON</option></select><input name="details" maxlength="180" placeholder="Комментарий (необязательно)"><small class="muted">После нажатия откроются реквизиты выбранного способа оплаты.</small><button class="btn">Перейти к оплате</button></form><form method="post" action="/wallet/withdraw"><h3>Вывести</h3><input type="number" name="amount" min="1000" step="1" placeholder="От 1000 ₽ (эквивалент)" required><select name="method"><option value="RUB">На карту / рубли</option><option value="USDT">USDT</option><option value="TON">TON</option></select><input name="details" maxlength="180" placeholder="Реквизиты / кошелёк" required><button class="btn btn2">Запросить вывод</button><small class="muted">Минимальная сумма вывода — 1000 ₽ в эквиваленте.</small></form></div><div class="notice">Заявки пока только фиксируются в системе. Реальные платежи, автоматическое пополнение и выплаты ещё не подключены. Не отправляй здесь пароли или seed-фразы.</div><h3>История заявок</h3>{wallet_rows}</section></div>
    <section class="box profile-links"><h2>Полезное</h2><a class="profile-link" href="/support">🛟 Поддержка <span>→</span></a><a class="profile-link" href="https://t.me/MaveroSupport" target="_blank" rel="noopener">✉️ Поддержка в Telegram @MaveroSupport <span>→</span></a><a class="profile-link" href="https://t.me/MaveroSite" target="_blank" rel="noopener">📣 Мы в Telegram — @MaveroSite <span>→</span></a><a class="profile-link" href="#promo">🎟 Активировать промокод <span>↓</span></a>{owner_link}<form id="promo" class="promo-activate" method="post" action="/promo/activate"><label>Реферальный промокод</label><div><input name="code" maxlength="32" placeholder="Введи промокод" required><button class="btn">Активировать</button></div></form><a class="btn btn2" href="/logout">Выйти из аккаунта</a></section></div>''')

@app.route("/sell/<game>/<kind>",methods=["GET","POST"])
@login_required
def sell(game,kind):
    if game not in CATEGORIES or kind not in CATEGORIES[game]: abort(404)
    if request.method=="POST":
        title=request.form.get("title","").strip(); desc=request.form.get("description","").strip()
        try: price=int(request.form.get("price","0"))
        except: price=0
        if title and desc and price>0:
            c=conn(); c.execute("INSERT INTO listings(user_id,title,game,kind,description,price) VALUES(?,?,?,?,?,?)",(session["uid"],title,game,kind,desc,price)); c.commit(); c.close()
            flash("Объявление отправлено на проверку администрации."); return redirect(url_for("profile"))
        flash("Заполните все поля корректно.")
    return page("Продать",f'<div class="box"><h1>Продать: {kind}</h1><form method="post"><label>Название объявления</label><input name="title" required><label>Описание</label><textarea name="description" rows="5" required></textarea><label>Цена, ₽</label><input name="price" type="number" min="1" required><button class="btn">Отправить на проверку</button></form></div>')

@app.route("/listing/<int:lid>")
def listing(lid):
    c=conn(); p=c.execute("SELECT * FROM listings WHERE id=? AND status='Одобрено'",(lid,)).fetchone(); c.close()
    if not p: abort(404)
    if session.get("uid") and session["uid"] != p["user_id"]:
        chatbtn=f'<a class="btn btn2" href="/chat/start/{lid}">💬 Написать продавцу</a>'
        order_btn=f'<form method="post" action="/order/create/{lid}" class="inline-form"><button class="btn">Оформить заказ</button></form>'
        report_form=f'<form method="post" action="/report/listing/{lid}" class="inline-form"><input name="reason" maxlength="120" placeholder="Причина жалобы" required><button class="btn btn2">Пожаловаться владельцу</button></form>'
    elif session.get("uid"):
        chatbtn='<p class="muted">Это твоё объявление — написать самому себе нельзя.</p>'
        order_btn=''
        report_form=''
    else:
        next_chat=url_for("chat_start",lid=lid)
        next_order=url_for("create_order",lid=lid)
        chatbtn=f'<a class="btn btn2" href="{url_for("login", next=next_chat)}">Войти, чтобы написать продавцу</a>'
        order_btn=f'<a class="btn" href="{url_for("login", next=next_order)}">Войти и оформить заказ</a>'
        report_form='<p class="muted">Чтобы пожаловаться, войди в аккаунт.</p>'
    support_btn=f'<a class="btn btn2" href="{SUPPORT_TELEGRAM}" target="_blank" rel="noopener">🛟 Проблема с объявлением? Написать в поддержку</a>'
    return page(p["title"],f'<div class="box"><p class="muted">{p["game"]} / {p["kind"]}</p><h1>{p["title"]}</h1><p>{p["description"]}</p><h2 class="price">{p["price"]} ₽</h2>{chatbtn}{order_btn}<div class="notice">Заявка на заказ не списывает деньги. Оплата и автоматическая передача товара пока не подключены.</div><h3>Нужна помощь?</h3>{support_btn}<h3>Пожаловаться на объявление</h3>{report_form}</div>')

@app.route("/chats",methods=["GET","POST"])
def chats():
    if request.method=="POST":
        if not session.get("uid"):
            flash("Войди в аккаунт, чтобы писать в общий чат."); return redirect(url_for("login"))
        body=request.form.get("body","").strip()
        if body and len(body)<=2000:
            c=conn(); c.execute("INSERT INTO game_chat_messages(game,sender_id,body) VALUES('__GLOBAL__',?,?)",(session["uid"],body)); c.commit(); c.close()
        if request.headers.get("X-Requested-With")=="XMLHttpRequest":
            return {"ok":True}, 200
        return redirect(url_for("chats")+"#latest")
    c=conn(); rows=c.execute("SELECT m.*,u.nickname,u.email,u.avatar FROM game_chat_messages m JOIN users u ON u.id=m.sender_id WHERE m.game='__GLOBAL__' ORDER BY m.id DESC LIMIT 250").fetchall(); c.close()
    def render_chat_message(r):
        from markupsafe import escape
        avatar=f'<img src="{escape(r["avatar"])}" alt="">' if r["avatar"] else "◉"
        return f'<article class="chat-message" data-message-id="{r["id"]}"><div class="chat-avatar">{avatar}</div><div class="chat-content"><div class="chat-top"><div class="chat-author">{chat_name_html(r)}</div><time>{escape(r["created"])}</time></div><p>{escape(r["body"])}</p></div></article>'
    transcript="".join(render_chat_message(r) for r in reversed(rows)) or '<div class="chat-empty"><b>Пока тихо</b><p>Начни общение — напиши первое сообщение в MAVERO.</p></div>'
    form='<form class="chat-compose" id="globalChatForm" method="post"><textarea name="body" maxlength="2000" placeholder="Напиши сообщение сообществу MAVERO…" required></textarea><button class="btn" aria-label="Отправить">Отправить ↗</button></form>' if session.get("uid") else '<p class="muted chat-login-note"><a class="accent" href="/login">Войди</a>, чтобы писать в общий чат.</p>'
    return page("Общий чат",f'''<section class="big-chat"><div class="chat-heading"><div><div class="eyebrow">СООБЩЕСТВО MAVERO</div><h1>Общий чат</h1><p>Одна общая комната для всех пользователей MAVERO.</p></div><div class="chat-live"><i></i><span id="chatStatus">Подключено · история сохраняется</span></div></div><div class="chat-stream" id="chatStream">{transcript}</div>{form}<div class="chat-footer"><span>Сообщения сохраняются в базе сайта и остаются после перезапуска.</span><a href="/inbox">Личные переписки →</a></div></section>
    <script>
    (()=>{{const stream=document.getElementById('chatStream');const form=document.getElementById('globalChatForm');let lastId=Number(stream.querySelector('[data-message-id]:last-child')?.dataset.messageId||0);let firstLoad=true;
    const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
    async function poll(){{try{{const r=await fetch('/api/global-chat?after='+lastId,{{headers:{{'Accept':'application/json'}}}});if(!r.ok)throw Error();const data=await r.json();if(data.messages.length)stream.querySelector('.chat-empty')?.remove();for(const m of data.messages){{const el=document.createElement('article');el.className='chat-message';el.dataset.messageId=m.id;const avatar=m.avatar?'<img src="'+esc(m.avatar)+'" alt="">':'◉';el.innerHTML='<div class="chat-avatar">'+avatar+'</div><div class="chat-content"><div class="chat-top"><div class="chat-author">'+m.author_html+'</div><time>'+esc(m.created)+'</time></div><p>'+esc(m.body)+'</p></div>';stream.appendChild(el);lastId=Math.max(lastId,m.id);}}if(data.messages.length&&firstLoad)stream.scrollTop=stream.scrollHeight;firstLoad=false;document.getElementById('chatStatus').textContent='Подключено · обновлено';}}catch(e){{document.getElementById('chatStatus').textContent='Переподключение…';}}}}
    if(stream)stream.scrollTop=stream.scrollHeight;if(form)form.addEventListener('submit',async e=>{{e.preventDefault();const ta=form.querySelector('textarea');const body=ta.value.trim();if(!body)return;const btn=form.querySelector('button');btn.disabled=true;try{{const fd=new FormData(form);const r=await fetch('/chats',{{method:'POST',body:fd,headers:{{'X-Requested-With':'XMLHttpRequest'}}}});if(!r.ok)throw Error();ta.value='';await poll();stream.scrollTop=stream.scrollHeight;}}catch(e){{alert('Не удалось отправить сообщение. Попробуй ещё раз.');}}finally{{btn.disabled=false;ta.focus();}}}});setInterval(poll,4000);}})();
    </script>''')

@app.route("/api/global-chat")
def api_global_chat():
    try: after=max(0,int(request.args.get("after","0")))
    except (TypeError,ValueError): after=0
    c=conn(); rows=c.execute("SELECT m.*,u.nickname,u.email,u.avatar FROM game_chat_messages m JOIN users u ON u.id=m.sender_id WHERE m.game='__GLOBAL__' AND m.id>? ORDER BY m.id ASC LIMIT 100",(after,)).fetchall(); c.close()
    from markupsafe import escape
    result=[]
    for r in rows:
        result.append({"id":r["id"],"body":r["body"],"created":r["created"],"avatar":r["avatar"],"author_html":chat_name_html(r)})
    return {"messages":result}

@app.route("/inbox")
@login_required
def chats_inbox():
    c=conn(); rows=c.execute("SELECT ch.id,ch.listing_id,ch.buyer_id,ch.seller_id,l.title,u.email seller_email,b.email buyer_email FROM chats ch JOIN listings l ON l.id=ch.listing_id JOIN users u ON u.id=ch.seller_id JOIN users b ON b.id=ch.buyer_id WHERE ch.buyer_id=? OR ch.seller_id=? ORDER BY ch.id DESC",(session["uid"],session["uid"])).fetchall(); c.close()
    html=''.join(f'<a class="card box" href="/chat/{r["id"]}"><b>{r["title"]}</b><p class="muted">Собеседник: {r["seller_email"] if session["uid"]==r["buyer_id"] else r["buyer_email"]}</p>Открыть переписку →</a>' for r in rows) or '<p class="muted">Пока нет переписок. Открой объявление и нажми «Написать продавцу».</p>'
    return page("Мои переписки",f'<h1>Мои переписки</h1>{html}')

@app.route("/chat/start/<int:lid>")
@login_required
def chat_start(lid):
    c=conn(); listing=c.execute("SELECT * FROM listings WHERE id=? AND status='Одобрено'",(lid,)).fetchone()
    if not listing: c.close(); abort(404)
    if listing["user_id"]==session["uid"]: c.close(); flash("Нельзя начать чат с самим собой."); return redirect(url_for("listing",lid=lid))
    c.execute("INSERT OR IGNORE INTO chats(listing_id,buyer_id,seller_id) VALUES(?,?,?)",(lid,session["uid"],listing["user_id"]))
    row=c.execute("SELECT id FROM chats WHERE listing_id=? AND buyer_id=?",(lid,session["uid"])).fetchone(); c.commit(); c.close()
    return redirect(url_for("chat_room",chat_id=row["id"]))

@app.route("/chat/<int:chat_id>",methods=["GET","POST"])
@login_required
def chat_room(chat_id):
    c=conn(); ch=c.execute("SELECT ch.*,l.title FROM chats ch JOIN listings l ON l.id=ch.listing_id WHERE ch.id=?",(chat_id,)).fetchone()
    if not ch or session["uid"] not in (ch["buyer_id"],ch["seller_id"]): c.close(); abort(404)
    if request.method=="POST":
        body=request.form.get("body","").strip()
        if body and len(body)<=3000: c.execute("INSERT INTO chat_messages(chat_id,sender_id,body) VALUES(?,?,?)",(chat_id,session["uid"],body)); c.commit()
    msgs=c.execute("SELECT m.*,u.email,u.nickname FROM chat_messages m JOIN users u ON u.id=m.sender_id WHERE m.chat_id=? ORDER BY m.id",(chat_id,)).fetchall(); c.close()
    transcript=''.join(f'<div class="notice"><div class="chat-author">{chat_name_html(m)}</div><p>{__import__("markupsafe").escape(m["body"])}</p><small class="muted">{m["created"]}</small></div>' for m in msgs) or '<p class="muted">Начните переписку с продавцом.</p>'
    return page("Чат",f'<div class="box"><a class="muted" href="/inbox">← Все переписки</a><h1>Чат по объявлению</h1><h3>{ch["title"]}</h3>{transcript}<form method="post"><textarea name="body" placeholder="Напишите сообщение..." required maxlength="3000"></textarea><button class="btn">Отправить</button></form></div>')

@app.route("/game-chat/<game>",methods=["GET","POST"])
@login_required
def game_chat(game):
    if game not in CATEGORIES: abort(404)
    c=conn()
    if request.method=="POST":
        body=request.form.get("body","").strip()
        if body and len(body)<=3000:
            c.execute("INSERT INTO game_chat_messages(game,sender_id,body) VALUES(?,?,?)",(game,session["uid"],body)); c.commit()
    rows=c.execute("SELECT m.*,u.nickname,u.email,u.avatar FROM game_chat_messages m JOIN users u ON u.id=m.sender_id WHERE m.game=? ORDER BY m.id DESC LIMIT 100",(game,)).fetchall(); c.close()
    transcript=''.join(f'<div class="notice"><div class="chat-author">{chat_name_html(r)}</div><p>{__import__("markupsafe").escape(r["body"])}</p><small class="muted">{r["created"]}</small></div>' for r in reversed(rows)) or '<p class="muted">Пока сообщений нет. Начни общение первым!</p>'
    return page("Чат сообщества",f'<div class="box"><a class="muted" href="/game/{game}">← Назад к {game}</a><h1>Чат {game}</h1><p class="muted">Общий чат пользователей этой игры.</p>{transcript}<form method="post"><textarea name="body" maxlength="3000" placeholder="Напиши сообщение..." required></textarea><button class="btn">Отправить</button></form></div>')

@app.route("/promo/activate",methods=["POST"])
@login_required
def promo_activate():
    code=request.form.get("code","").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{3,32}",code): flash("Промокод должен содержать английские буквы, цифры, _ или -."); return redirect(url_for("profile")+"#promo")
    c=conn(); c.execute("BEGIN IMMEDIATE")
    promo=c.execute("SELECT * FROM promo_codes WHERE code=? COLLATE NOCASE AND active=1",(code,)).fetchone()
    if not promo: c.rollback(); c.close(); flash("Промокод не найден или отключён."); return redirect(url_for("profile")+"#promo")
    if promo["max_uses"] and promo["uses"]>=promo["max_uses"]: c.rollback(); c.close(); flash("Лимит активаций этого промокода исчерпан."); return redirect(url_for("profile")+"#promo")
    try:
        c.execute("INSERT INTO promo_redemptions(promo_id,user_id) VALUES(?,?)",(promo["id"],session["uid"]))
    except sqlite3.IntegrityError:
        c.rollback(); c.close(); flash("Ты уже активировал этот промокод."); return redirect(url_for("profile")+"#promo")
    c.execute("UPDATE users SET balance=COALESCE(balance,0)+? WHERE id=?",(promo["bonus"],session["uid"]))
    c.execute("UPDATE promo_codes SET uses=uses+1 WHERE id=?",(promo["id"],)); c.commit(); c.close()
    flash(f"Промокод активирован: начислено {promo['bonus']:g} ₽ на внутренний баланс."); return redirect(url_for("profile"))

@app.route("/wallet/topup",methods=["POST"])
@login_required
def wallet_topup():
    try: amount=float(request.form.get("amount","0"))
    except (TypeError,ValueError): amount=0
    method=request.form.get("method",""); details=request.form.get("details","").strip()[:180]
    if amount<=0 or amount>10000000 or method not in ("СБП / RUB","USDT","TON"):
        flash("Проверь сумму и способ пополнения."); return redirect(url_for("profile")+"#wallet")
    c=conn(); cur=c.execute("INSERT INTO wallet_requests(user_id,request_type,amount,method,details) VALUES(?,?,?,?,?)",(session["uid"],"Пополнение",amount,method,details))
    request_id=cur.lastrowid; c.commit(); c.close()
    return redirect(url_for("wallet_payment",request_id=request_id))

@app.route("/wallet/payment/<int:request_id>")
@login_required
def wallet_payment(request_id):
    c=conn(); row=c.execute("SELECT * FROM wallet_requests WHERE id=? AND user_id=? AND request_type='Пополнение'",(request_id,session["uid"])).fetchone(); c.close()
    if not row: abort(404)
    if row["method"]=="СБП / RUB":
        details=f'''<div class="payment-requisite"><small>Банк</small><b>Т-Банк</b></div><div class="payment-requisite"><small>Номер для перевода по СБП</small><b style="font-size:25px">+7 922 832-16-69</b></div><div class="payment-requisite"><small>Подпись / комментарий к переводу</small><b>За долг</b></div>'''
        warning='Переводи строго указанную сумму. Перед подтверждением проверь номер и банк в приложении своего банка.'
    elif row["method"]=="TON":
        details=f'''<div class="payment-requisite"><small>Сеть</small><b>TON</b></div><div class="payment-requisite"><small>Кошелёк</small><b style="overflow-wrap:anywhere">UQCeeWRoT6Ji0rwJ5TsIfmK-IiwLO5cVeLPAOKXXDYpwkQHp</b></div>'''
        warning='Отправь сумму в сети TON. После перевода нажми «Я оплатил». Заявку проверит администратор вручную.'
    else:
        details='<div class="payment-requisite"><small>Способ оплаты</small><b>USDT — реквизиты уточняются у поддержки</b></div>'
        warning='Не отправляй средства, пока не получил актуальные реквизиты от поддержки.'
    return page("Оплата пополнения",f'''<div class="box" style="max-width:680px;margin:25px auto"><div class="eyebrow">MAVERO WALLET</div><h1>Оплата пополнения</h1><p class="muted">Заявка №{row['id']} · {row['method']}</p><div class="wallet-balance">{row['amount']:g} ₽</div><p>Сумма к переводу</p>{details}<div class="notice">{warning}</div><form method="post" action="/wallet/paid/{row['id']}"><button class="btn" style="width:100%;margin-top:16px">Я оплатил</button></form><p><a class="accent" href="/profile#wallet">← Вернуться в профиль</a></p></div>''')

@app.route("/wallet/paid/<int:request_id>",methods=["POST"])
@login_required
def wallet_paid(request_id):
    c=conn(); row=c.execute("SELECT * FROM wallet_requests WHERE id=? AND user_id=? AND request_type='Пополнение'",(request_id,session["uid"])).fetchone()
    if not row: c.close(); abort(404)
    if row["status"]!="На рассмотрении": c.close(); flash("Заявка уже обработана."); return redirect(url_for("profile"))
    marker="Пользователь нажал «Я оплатил»"
    old=(row["details"] or "").strip()
    details=(old+" · "+marker).strip(" ·")[:180]
    c.execute("UPDATE wallet_requests SET details=? WHERE id=?",(details,request_id)); c.commit(); c.close()
    flash("Отметка об оплате отправлена. Дождись ручной проверки администратором.")
    return redirect(url_for("profile")+"#wallet")

@app.route("/wallet/withdraw",methods=["POST"])
@login_required
def wallet_withdraw():
    try: amount=float(request.form.get("amount","0"))
    except: amount=0
    method=request.form.get("method",""); details=request.form.get("details","").strip()[:180]
    if amount<1000 or amount>10000000 or method not in ("RUB","USDT","TON") or not details:
        flash("Минимальный вывод — 1000 ₽. Укажи способ и реквизиты."); return redirect(url_for("profile"))
    c=conn(); u=c.execute("SELECT balance FROM users WHERE id=?",(session["uid"],)).fetchone()
    if not u or float(u["balance"] or 0)<amount:
        c.close(); flash("Недостаточно средств на внутреннем балансе."); return redirect(url_for("profile"))
    c.execute("INSERT INTO wallet_requests(user_id,request_type,amount,method,details) VALUES(?,?,?,?,?)",(session["uid"],"Вывод",amount,method,details)); c.commit(); c.close()
    flash("Заявка на вывод создана и ожидает ручной проверки. Средства пока не списаны."); return redirect(url_for("profile"))

@app.route("/owner/promos",methods=["GET","POST"])
@owner_required
def owner_promos():
    c=conn()
    if request.method=="POST":
        code=request.form.get("code","").strip().upper()
        try: bonus=float(request.form.get("bonus","0")); max_uses=int(request.form.get("max_uses","0"))
        except: bonus=0; max_uses=-1
        if not re.fullmatch(r"[A-Z0-9_-]{3,32}",code) or bonus<=0 or bonus>1000000 or max_uses<0:
            flash("Проверь код, бонус и лимит активаций.")
        else:
            try: c.execute("INSERT INTO promo_codes(code,bonus,max_uses) VALUES(?,?,?)",(code,bonus,max_uses)); c.commit(); flash("Промокод создан.")
            except sqlite3.IntegrityError: flash("Такой промокод уже существует.")
    rows=c.execute("SELECT * FROM promo_codes ORDER BY id DESC").fetchall(); c.close()
    items=''.join(f'<div class="wallet-row"><b>{r["code"]}</b><span>Бонус: {r["bonus"]:g} ₽</span><small>Использовано: {r["uses"]} / {(r["max_uses"] if r["max_uses"] else "∞")} · {("Активен" if r["active"] else "Отключён")}</small><form method="post" action="/owner/promo/{r["id"]}/toggle"><button class="btn btn2">{"Отключить" if r["active"] else "Включить"}</button></form></div>' for r in rows) or '<p class="muted">Промокодов пока нет.</p>'
    return page("Промокоды",f'<div class="box"><div class="eyebrow">OWNER CONTROL</div><h1>Промокоды</h1><form method="post" class="promo-create"><label>Код (английские буквы/цифры)</label><input name="code" maxlength="32" placeholder="MAVERO2026" required><label>Бонус на баланс, ₽</label><input name="bonus" type="number" min="1" step="1" required><label>Лимит активаций (0 — без лимита)</label><input name="max_uses" type="number" min="0" value="0"><button class="btn">Создать промокод</button></form><h2>Созданные промокоды</h2>{items}<p><a class="accent" href="/profile">← В профиль</a></p></div>')

@app.route("/owner/promo/<int:pid>/toggle",methods=["POST"])
@owner_required
def owner_promo_toggle(pid):
    c=conn(); c.execute("UPDATE promo_codes SET active=CASE active WHEN 1 THEN 0 ELSE 1 END WHERE id=?",(pid,)); c.commit(); c.close(); return redirect(url_for("owner_promos"))

@app.route("/owner/wallet")
@owner_required
def owner_wallet():
    c=conn(); rows=c.execute("SELECT w.*,u.email,u.nickname FROM wallet_requests w JOIN users u ON u.id=w.user_id ORDER BY w.id DESC LIMIT 250").fetchall(); c.close()
    items=[]
    for r in rows:
        actions=''
        if r["status"]=="На рассмотрении":
            actions=f'<form method="post" action="/owner/wallet/{r['id']}/approve" class="inline-form"><input name="credited_amount" type="number" min="0.01" step="0.01" value="{r['amount']}" required style="max-width:130px"><button class="btn">Подтвердить</button></form><form method="post" action="/owner/wallet/{r['id']}/reject" class="inline-form"><button class="btn btn2">Отклонить</button></form>'
        items.append(f'''<div class="wallet-row owner-wallet-row"><b>#{r['id']} · {r['request_type']} · {r['amount']:g} ₽</b><span>{r['method']} · {r['status']}</span><small>{r['email']} · user #{r['user_id']} · {r['created']} · {r['details'] or 'Без комментария'}</small>{actions}</div>''')
    return page("Заявки кошелька",'<div class="box"><div class="eyebrow">OWNER FINANCE</div><h1>Заявки кошелька</h1><p class="muted">Пополнение начисляется только после ручного подтверждения. Вывод списывает внутренний баланс только после подтверждения.</p>'+(''.join(items) or '<p class="muted">Заявок пока нет.</p>')+'<p><a class="accent" href="/profile">← В профиль</a></p></div>')

@app.route("/owner/wallet/<int:request_id>/<action>",methods=["POST"])
@owner_required
def owner_wallet_action(request_id,action):
    if action not in ("approve","reject"): abort(404)
    c=conn(); c.execute("BEGIN IMMEDIATE")
    row=c.execute("SELECT * FROM wallet_requests WHERE id=?",(request_id,)).fetchone()
    if not row:
        c.rollback(); c.close(); abort(404)
    if row["status"]!="На рассмотрении":
        c.rollback(); c.close(); flash("Эта заявка уже обработана."); return redirect(url_for("owner_wallet"))
    if action=="reject":
        c.execute("UPDATE wallet_requests SET status='Отклонено' WHERE id=?",(request_id,))
        c.commit(); c.close(); flash("Заявка отклонена."); return redirect(url_for("owner_wallet"))
    if row["request_type"]=="Пополнение":
        try: credited=float(request.form.get("credited_amount", row["amount"]))
        except (TypeError, ValueError): credited=0
        if credited<=0 or credited>10000000:
            c.rollback(); c.close(); flash("Укажи корректную сумму зачисления."); return redirect(url_for("owner_wallet"))
        c.execute("UPDATE users SET balance=COALESCE(balance,0)+? WHERE id=?",(credited,row["user_id"]))
        c.execute("UPDATE wallet_requests SET credited_amount=? WHERE id=?",(credited,request_id))
    elif row["request_type"]=="Вывод":
        user=c.execute("SELECT balance FROM users WHERE id=?",(row["user_id"],)).fetchone()
        if not user or float(user["balance"] or 0)<float(row["amount"]):
            c.rollback(); c.close(); flash("Нельзя подтвердить вывод: на балансе пользователя недостаточно средств."); return redirect(url_for("owner_wallet"))
        c.execute("UPDATE users SET balance=balance-? WHERE id=?",(row["amount"],row["user_id"]))
    else:
        c.rollback(); c.close(); abort(400)
    c.execute("UPDATE wallet_requests SET status='Подтверждено' WHERE id=?",(request_id,)); c.commit(); c.close()
    flash("Заявка подтверждена. Внутренний баланс обновлён.")
    return redirect(url_for("owner_wallet"))

@app.route("/support",methods=["GET","POST"])
def support():
    if request.method=="POST":
        if not session.get("uid"):
            flash("Чтобы отправить тикет, сначала войдите в аккаунт.")
            return redirect(url_for("login"))
        subject=request.form.get("subject","Вопрос"); msg=request.form.get("message","").strip()
        if msg:
            c=conn(); c.execute("INSERT INTO tickets(user_id,subject,message) VALUES(?,?,?)",(session["uid"],subject,msg)); c.commit(); c.close(); flash("Обращение создано."); return redirect(url_for("support"))
    c=conn(); ts=c.execute("SELECT * FROM tickets WHERE user_id=? ORDER BY id DESC",(session["uid"],)).fetchall() if session.get("uid") else []; c.close()
    history="".join(f'<p>#{t["id"]} · {t["subject"]} · {t["status"]}</p>' for t in ts) or '<p class="muted">Обращений пока нет.</p>'
    return page("Поддержка",'<div class="box"><h1>Поддержка MAVERO</h1><p class="muted">Выбери удобный способ связи с командой.</p><a class="btn" href="'+SUPPORT_TELEGRAM+'" target="_blank" rel="noopener">Связаться в Telegram @MaveroSupport</a><h2 style="margin-top:28px">Или отправить тикет</h2><form method="post"><input name="subject" placeholder="Тема обращения"><textarea name="message" placeholder="Опиши проблему" required></textarea><button class="btn btn2">Отправить тикет</button></form><h2>Мои обращения</h2>'+history+'</div>')

@app.route("/order/create/<int:lid>", methods=["POST"])
@login_required
def create_order(lid):
    c=conn(); listing=c.execute("SELECT * FROM listings WHERE id=? AND status='Одобрено'",(lid,)).fetchone()
    if not listing or listing["user_id"]==session["uid"]:
        c.close(); abort(404)
    existing=c.execute("SELECT id,status FROM orders WHERE listing_id=? AND buyer_id=? AND status='На рассмотрении'",(lid,session["uid"])).fetchone()
    # Заказ и личный диалог создаются вместе: покупатель сразу может написать продавцу.
    c.execute("INSERT OR IGNORE INTO chats(listing_id,buyer_id,seller_id) VALUES(?,?,?)",(lid,session["uid"],listing["user_id"]))
    chat=c.execute("SELECT id FROM chats WHERE listing_id=? AND buyer_id=?",(lid,session["uid"])).fetchone()
    if existing:
        c.commit(); c.close(); flash("Заявка уже существует. Можно продолжить общение с продавцом."); return redirect(url_for("chat_room",chat_id=chat["id"]))
    c.execute("INSERT INTO orders(listing_id,buyer_id,seller_id) VALUES(?,?,?)",(lid,session["uid"],listing["user_id"]))
    c.commit(); c.close()
    flash("Заявка на заказ отправлена. Открылся чат с продавцом — обсудите детали."); return redirect(url_for("chat_room",chat_id=chat["id"]))

@app.route("/owner/orders")
@owner_required
def owner_orders():
    c=conn(); rows=c.execute("SELECT o.*,l.title,l.price,l.game,b.nickname buyer_nick,b.email buyer_email,s.nickname seller_nick,s.email seller_email FROM orders o JOIN listings l ON l.id=o.listing_id JOIN users b ON b.id=o.buyer_id JOIN users s ON s.id=o.seller_id ORDER BY o.id DESC LIMIT 300").fetchall(); c.close()
    items=[]
    for r in rows:
        actions=f'<form method="post" action="/owner/order/{r["id"]}" class="inline-form"><button class="btn" name="status" value="Принят">Подтвердить</button><button class="btn btn2" name="status" value="Отклонён">Отклонить</button></form>' if r["status"]=="На рассмотрении" else ''
        items.append(f'<div class="wallet-row"><b>Заказ #{r["id"]} · {r["title"]}</b><span>{r["status"]} · {r["price"]} ₽</span><small>{r["game"]} · Покупатель: {r["buyer_nick"] or r["buyer_email"]} · Продавец: {r["seller_nick"] or r["seller_email"]} · {r["created"]}</small>{actions}</div>')
    return page("Заказы",'<div class="box"><h1>Заявки на заказы</h1><p class="muted">Подтверждение здесь меняет статус заявки. Оплата и автоматическая передача товара не подключены.</p>'+(''.join(items) or '<p class="muted">Заявок пока нет.</p>')+'<a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/order/<int:order_id>",methods=["POST"])
@owner_required
def owner_order_action(order_id):
    status=request.form.get("status")
    if status not in ("Принят","Отклонён"): abort(400)
    c=conn(); c.execute("UPDATE orders SET status=? WHERE id=? AND status='На рассмотрении'",(status,order_id)); c.commit(); c.close(); flash("Статус заявки обновлён."); return redirect(url_for("owner_orders"))

@app.route("/report/listing/<int:lid>", methods=["POST"])
@login_required
def report_listing(lid):
    reason=request.form.get("reason","").strip()[:120]
    c=conn(); listing=c.execute("SELECT id,user_id FROM listings WHERE id=?",(lid,)).fetchone()
    if not listing or listing["user_id"]==session["uid"]:
        c.close(); abort(404)
    if reason:
        c.execute("INSERT INTO reports(reporter_id,listing_id,reason) VALUES(?,?,?)",(session["uid"],lid,reason)); c.commit(); flash("Жалоба отправлена владельцу на рассмотрение.")
    c.close(); return redirect(url_for("listing",lid=lid))

@app.route("/owner/dashboard")
@owner_required
def owner_dashboard():
    c=conn()
    counts={
      "users":c.execute("SELECT COUNT(*) FROM users").fetchone()[0],
      "ads":c.execute("SELECT COUNT(*) FROM listings WHERE status='На проверке'").fetchone()[0],
      "tickets":c.execute("SELECT COUNT(*) FROM tickets WHERE status IN ('Открыт','В работе')").fetchone()[0],
      "reports":c.execute("SELECT COUNT(*) FROM reports WHERE status='Новая'").fetchone()[0],
      "wallet":c.execute("SELECT COUNT(*) FROM wallet_requests WHERE status='На рассмотрении'").fetchone()[0],
      "chats":c.execute("SELECT COUNT(*) FROM chats").fetchone()[0],
      "orders":c.execute("SELECT COUNT(*) FROM orders WHERE status='На рассмотрении'").fetchone()[0]
    }
    c.close()
    tiles=[("👥 Пользователи",f"Всего: {counts['users']}","/owner/users"),("🛍 Модерация объявлений",f"На проверке: {counts['ads']}","/owner/listings"),("🎫 Тикеты поддержки",f"Открытых: {counts['tickets']}","/owner/tickets"),("🚩 Жалобы",f"Новых: {counts['reports']}","/owner/reports"),("💬 Переписки пользователей",f"Всего диалогов: {counts['chats']}","/owner/chats"),("🌐 Общие и игровые чаты", "Просмотр сообщений сообществ", "/owner/community-chats"),("📦 Заказы",f"На рассмотрении: {counts['orders']}","/owner/orders"),("💰 Кошелёк",f"Заявок: {counts['wallet']}","/owner/wallet"),("🎟 Промокоды","Создать и отключать","/owner/promos")]
    cards=''.join(f'<a class="card box" href="{url}"><h2>{title}</h2><p class="muted">{desc}</p><span class="accent">Открыть →</span></a>' for title,desc,url in tiles)
    cards += '<a class="card box" href="/owner/balance"><h2>➕ Ручное пополнение</h2><p class="muted">Начислить средства пользователю по его ID</p><span class="accent">Открыть →</span></a>'
    return page("Панель владельца",f'<div class="eyebrow">MAVERO OWNER CONTROL</div><h1>Панель владельца</h1><p class="muted">Все инструменты управления собраны здесь. Доступ только у Google-аккаунта владельца.</p><div class="grid">{cards}</div>')

@app.route("/owner/balance",methods=["GET","POST"])
@owner_required
def owner_balance():
    if request.method=="POST":
        try: public_id=int(request.form.get("public_id","0")); amount=float(request.form.get("amount","0"))
        except (TypeError,ValueError): public_id=0; amount=0
        if public_id<=0 or amount<=0 or amount>10000000:
            flash("Укажи корректный ID и сумму.")
        else:
            c=conn(); c.execute("BEGIN IMMEDIATE")
            user=c.execute("SELECT id,email,nickname,public_id FROM users WHERE public_id=?",(public_id,)).fetchone()
            if user:
                c.execute("UPDATE users SET balance=COALESCE(balance,0)+? WHERE id=?",(amount,user["id"]))
                c.execute("INSERT INTO wallet_requests(user_id,request_type,amount,method,details,status,credited_amount) VALUES(?,?,?,?,?,?,?)",(user["id"],"Пополнение","%s" % amount,"Ручное начисление", "Начислено владельцем", "Подтверждено",amount))
                c.commit(); c.close(); flash(f"Начислено {amount:g} ₽ пользователю #{user['public_id'] or user['id']} ({user['email']}).")
            else:
                c.rollback(); c.close(); flash("Пользователь с таким публичным ID не найден.")
        return redirect(url_for("owner_balance"))
    return page("Ручное пополнение",'<div class="box" style="max-width:620px"><h1>Ручное пополнение баланса</h1><p class="muted">Начисление сразу попадёт на внутренний баланс выбранного пользователя.</p><form method="post"><label>Публичный ID пользователя</label><input name="public_id" type="number" min="1" max="999999" required><label>Сумма, ₽</label><input name="amount" type="number" min="0.01" step="0.01" required><button class="btn">Начислить баланс</button></form><a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/users")
@owner_required
def owner_users():
    c=conn(); rows=c.execute("SELECT id,email,nickname,created,verified,public_id FROM users ORDER BY id DESC LIMIT 300").fetchall(); c.close()
    html=''.join(f'<div class="wallet-row"><b>ID {r["public_id"] or "—"} · {r["nickname"] or "Без ника"}</b><span>{"Почта подтверждена" if r["verified"] else "Не подтверждена"}</span><small>{r["email"]} · {r["created"]}</small><a class="accent" href="/owner/user/{r["id"]}">Открыть профиль и переписки →</a></div>' for r in rows) or '<p class="muted">Пользователей пока нет.</p>'
    return page("Пользователи",f'<div class="box"><h1>Пользователи</h1>{html}<a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/user/<int:user_id>")
@owner_required
def owner_user_detail(user_id):
    c=conn(); u=c.execute("SELECT * FROM users WHERE id=?",(user_id,)).fetchone()
    if not u: c.close(); abort(404)
    chats=c.execute("SELECT ch.id,ch.created,l.title FROM chats ch JOIN listings l ON l.id=ch.listing_id WHERE ch.buyer_id=? OR ch.seller_id=? ORDER BY ch.id DESC",(user_id,user_id)).fetchall()
    gc=c.execute("SELECT game,COUNT(*) n,MAX(created) last FROM game_chat_messages WHERE sender_id=? GROUP BY game ORDER BY last DESC",(user_id,)).fetchall(); c.close()
    chat_html=''.join(f'<p><a class="accent" href="/owner/chat/{r["id"]}">Диалог #{r["id"]}: {r["title"]} · открыть сообщения →</a></p>' for r in chats) or '<p class="muted">Личных диалогов нет.</p>'
    game_html=''.join(f'<p>{r["game"]}: {r["n"]} сообщений · последнее {r["last"]}</p>' for r in gc) or '<p class="muted">Сообщений в игровых/общем чате нет.</p>'
    from markupsafe import escape
    return page("Пользователь",f'<div class="box"><h1>{escape(u["nickname"] or u["email"])}</h1><p>{escape(u["email"])}</p><h2>Личные переписки</h2>{chat_html}<h2>Активность в общих чатах</h2>{game_html}<a class="accent" href="/owner/users">← Пользователи</a></div>')

@app.route("/owner/listings")
@owner_required
def owner_listings():
    c=conn(); rows=c.execute("SELECT l.*,u.email,u.nickname FROM listings l JOIN users u ON u.id=l.user_id ORDER BY CASE WHEN l.status='На проверке' THEN 0 ELSE 1 END,l.id DESC LIMIT 300").fetchall(); c.close()
    items=[]
    for r in rows:
        actions=f'<form method="post" action="/owner/listing/{r["id"]}" class="inline-form"><button class="btn" name="status" value="Одобрено">Одобрить</button><button class="btn btn2" name="status" value="Отклонено">Отклонить</button></form>' if r["status"]=="На проверке" else ''
        items.append(f'<div class="wallet-row"><b>#{r["id"]} · {r["title"]}</b><span>{r["status"]} · {r["price"]} ₽</span><small>{r["game"]} / {r["kind"]} · {r["nickname"] or r["email"]} · {r["created"]}</small><p>{r["description"]}</p>{actions}</div>')
    return page("Модерация объявлений",'<div class="box"><h1>Объявления пользователей</h1>'+(''.join(items) or '<p class="muted">Объявлений пока нет.</p>')+'<a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/listing/<int:lid>",methods=["POST"])
@owner_required
def owner_listing_action(lid):
    status=request.form.get("status")
    if status not in ("Одобрено","Отклонено"): abort(400)
    c=conn(); c.execute("UPDATE listings SET status=? WHERE id=?",(status,lid)); c.commit(); c.close(); flash("Статус объявления обновлён."); return redirect(url_for("owner_listings"))

@app.route("/owner/tickets")
@owner_required
def owner_tickets():
    c=conn(); rows=c.execute("SELECT t.*,u.email,u.nickname FROM tickets t JOIN users u ON u.id=t.user_id ORDER BY CASE WHEN t.status='Открыт' THEN 0 ELSE 1 END,t.id DESC").fetchall(); c.close()
    items=[]
    for r in rows:
        items.append(f'<div class="wallet-row"><b>Тикет #{r["id"]} · {r["subject"]}</b><span>{r["status"]}</span><small>{r["nickname"] or r["email"]} · {r["created"]}</small><p>{r["message"]}</p><a class="accent" href="/owner/ticket/{r["id"]}">Открыть переписку и ответить →</a></div>')
    return page("Тикеты",'<div class="box"><h1>Тикеты поддержки</h1>'+(''.join(items) or '<p class="muted">Тикетов пока нет.</p>')+'<a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/ticket/<int:ticket_id>",methods=["GET","POST"])
@owner_required
def owner_ticket_detail(ticket_id):
    from markupsafe import escape
    c=conn(); t=c.execute("SELECT t.*,u.email,u.nickname FROM tickets t JOIN users u ON u.id=t.user_id WHERE t.id=?",(ticket_id,)).fetchone()
    if not t: c.close(); abort(404)
    if request.method=="POST":
        body=request.form.get("body","").strip(); status=request.form.get("status",t["status"])
        if status not in ("Открыт","В работе","Закрыт"): status=t["status"]
        c.execute("UPDATE tickets SET status=? WHERE id=?",(status,ticket_id))
        if body: c.execute("INSERT INTO messages(ticket_id,sender,body) VALUES(?,?,?)",(ticket_id,"owner",body[:4000]))
        c.commit(); c.close(); return redirect(url_for("owner_ticket_detail",ticket_id=ticket_id))
    msgs=c.execute("SELECT * FROM messages WHERE ticket_id=? ORDER BY id",(ticket_id,)).fetchall(); c.close()
    transcript=f'<div class="notice"><b>{escape(t["nickname"] or t["email"])} · {escape(t["subject"])}</b><p>{escape(t["message"])}</p><small>{t["created"]}</small></div>' + ''.join(f'<div class="notice"><b>{"Владелец" if m["sender"]=="owner" else "Пользователь"}</b><p>{escape(m["body"])}</p><small>{m["created"]}</small></div>' for m in msgs)
    return page("Тикет",f'<div class="box"><h1>Тикет #{ticket_id}</h1>{transcript}<form method="post"><label>Ответ пользователю</label><textarea name="body" maxlength="4000" placeholder="Напиши ответ..."></textarea><label>Статус</label><select name="status"><option {"selected" if t["status"]=="Открыт" else ""}>Открыт</option><option {"selected" if t["status"]=="В работе" else ""}>В работе</option><option {"selected" if t["status"]=="Закрыт" else ""}>Закрыт</option></select><button class="btn">Сохранить ответ и статус</button></form><a class="accent" href="/owner/tickets">← Все тикеты</a></div>')

@app.route("/owner/reports")
@owner_required
def owner_reports():
    c=conn(); rows=c.execute("SELECT r.*,u.email,u.nickname,l.title FROM reports r JOIN users u ON u.id=r.reporter_id JOIN listings l ON l.id=r.listing_id ORDER BY r.id DESC").fetchall(); c.close()
    items=[]
    for r in rows:
        actions=f'<form method="post" action="/owner/report/{r["id"]}" class="inline-form"><button class="btn" name="status" value="Рассмотрена">Рассмотрена</button><button class="btn btn2" name="status" value="Отклонена">Отклонить жалобу</button></form>' if r["status"]=="Новая" else ''
        items.append(f'<div class="wallet-row"><b>Жалоба #{r["id"]} · {r["title"]}</b><span>{r["status"]}</span><small>От {r["nickname"] or r["email"]} · {r["created"]}</small><p>{r["reason"]}</p>{actions}</div>')
    return page("Жалобы",'<div class="box"><h1>Жалобы пользователей</h1>'+(''.join(items) or '<p class="muted">Жалоб пока нет.</p>')+'<a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/report/<int:report_id>",methods=["POST"])
@owner_required
def owner_report_action(report_id):
    status=request.form.get("status")
    if status not in ("Рассмотрена","Отклонена"): abort(400)
    c=conn(); c.execute("UPDATE reports SET status=? WHERE id=?",(status,report_id)); c.commit(); c.close(); return redirect(url_for("owner_reports"))

@app.route("/owner/chats")
@owner_required
def owner_chats():
    c=conn(); rows=c.execute("SELECT ch.*,l.title,b.nickname buyer_nick,b.email buyer_email,s.nickname seller_nick,s.email seller_email,(SELECT COUNT(*) FROM chat_messages cm WHERE cm.chat_id=ch.id) msg_count FROM chats ch JOIN listings l ON l.id=ch.listing_id JOIN users b ON b.id=ch.buyer_id JOIN users s ON s.id=ch.seller_id ORDER BY ch.id DESC LIMIT 300").fetchall(); c.close()
    items=''.join(f'<div class="wallet-row"><b>Диалог #{r["id"]} · {r["title"]}</b><span>{r["msg_count"]} сообщений</span><small>Покупатель: {r["buyer_nick"] or r["buyer_email"]} · Продавец: {r["seller_nick"] or r["seller_email"]}</small><a class="accent" href="/owner/chat/{r["id"]}">Просмотреть сообщения →</a></div>' for r in rows) or '<p class="muted">Личных диалогов пока нет.</p>'
    return page("Переписки",'<div class="box"><h1>Переписки пользователей</h1><p class="muted">Просмотр доступен только владельцу для разбора жалоб и обращений.</p>'+items+'<a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/community-chats")
@owner_required
def owner_community_chats():
    from markupsafe import escape
    c=conn(); rows=c.execute("SELECT m.*,u.nickname,u.email,u.avatar FROM game_chat_messages m JOIN users u ON u.id=m.sender_id ORDER BY m.id DESC LIMIT 500").fetchall(); c.close()
    items=''.join(f'<div class="notice"><b>{escape(r["nickname"] or r["email"])}</b> <span class="muted">· {escape(r["game"])} · {r["created"]}</span><p>{escape(r["body"])}</p></div>' for r in rows) or '<p class="muted">Сообщений пока нет.</p>'
    return page("Сообщения сообществ",f'<div class="box"><h1>Общий и игровые чаты</h1><p class="muted">Последние 500 сообщений. Просмотр доступен только владельцу для модерации.</p>{items}<a class="accent" href="/owner/dashboard">← Панель владельца</a></div>')

@app.route("/owner/chat/<int:chat_id>")
@owner_required
def owner_chat_detail(chat_id):
    from markupsafe import escape
    c=conn(); ch=c.execute("SELECT ch.*,l.title,b.nickname buyer_nick,b.email buyer_email,s.nickname seller_nick,s.email seller_email FROM chats ch JOIN listings l ON l.id=ch.listing_id JOIN users b ON b.id=ch.buyer_id JOIN users s ON s.id=ch.seller_id WHERE ch.id=?",(chat_id,)).fetchone()
    if not ch: c.close(); abort(404)
    rows=c.execute("SELECT m.*,u.nickname,u.email FROM chat_messages m JOIN users u ON u.id=m.sender_id WHERE m.chat_id=? ORDER BY m.id",(chat_id,)).fetchall(); c.close()
    transcript=''.join(f'<div class="notice"><b>{escape(r["nickname"] or r["email"])}</b><p>{escape(r["body"])}</p><small>{r["created"]}</small></div>' for r in rows) or '<p class="muted">Сообщений нет.</p>'
    return page("Просмотр переписки",f'<div class="box"><h1>{escape(ch["title"])}</h1><p class="muted">Покупатель: {escape(ch["buyer_nick"] or ch["buyer_email"])} · Продавец: {escape(ch["seller_nick"] or ch["seller_email"])}</p>{transcript}<a class="accent" href="/owner/chats">← Все переписки</a></div>')

@app.route("/privacy")
def privacy():
    return page("Политика конфиденциальности",'<div class="box"><h1>Политика конфиденциальности</h1><p>Бета-версия хранит адрес электронной почты, хеш пароля, объявления и обращения в локальной базе данных сервера. Не вводите реальные платёжные данные. Перед публичным запуском замените этот шаблон юридически проверенной политикой, укажите оператора данных, сроки хранения, основания обработки и контакты для запросов.</p></div>')

@app.route("/admin",methods=["GET","POST"])
def admin_login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower(); key=request.form.get("key","")
        if ADMIN_EMAIL and ADMIN_KEY and secrets.compare_digest(email,ADMIN_EMAIL) and secrets.compare_digest(key,ADMIN_KEY):
            session["admin"]=True; return redirect(url_for("admin_panel"))
        flash("Неверная администраторская почта или ключ.")
    return page("Админ-вход",'<div class="box"><h1>Вход администратора</h1><p class="muted">Используйте выделенную почту администратора и секретный ключ вместо пароля.</p><form method="post"><label>Почта администратора</label><input name="email" type="email" required><label>Ключ администратора</label><input name="key" type="password" required><button class="btn">Войти в админ-панель</button></form></div>')

@app.route("/admin/balance",methods=["GET","POST"])
@admin_required
def admin_balance():
    if request.method=="POST":
        try:
            public_id=int(request.form.get("public_id","0")); amount=float(request.form.get("amount","0"))
        except (TypeError,ValueError):
            public_id=0; amount=0
        if public_id<=0 or amount<=0 or amount>10000000:
            flash("Укажи корректный ID и сумму.")
        else:
            c=conn(); c.execute("BEGIN IMMEDIATE")
            user=c.execute("SELECT id,email,nickname,public_id FROM users WHERE public_id=?",(public_id,)).fetchone()
            if user:
                c.execute("UPDATE users SET balance=COALESCE(balance,0)+? WHERE id=?",(amount,user["id"]))
                c.execute("INSERT INTO wallet_requests(user_id,request_type,amount,method,details,status,credited_amount) VALUES(?,?,?,?,?,?,?)",(user["id"],"Пополнение",amount,"Ручное начисление из админки","Начислено администратором","Подтверждено",amount))
                c.commit(); c.close(); flash(f"Начислено {amount:g} ₽ пользователю #{user['public_id'] or user['id']} ({user['email']}).")
            else:
                c.rollback(); c.close(); flash("Пользователь с таким ID не найден.")
        return redirect(url_for("admin_balance"))
    return page("Пополнение баланса",'<div class="box" style="max-width:620px"><h1>Ручное пополнение баланса</h1><p class="muted">Чтобы пополнить себя, укажи свой ID: 1. Для другого пользователя — его публичный ID.</p><form method="post"><label>Публичный ID</label><input name="public_id" type="number" min="1" max="999999" value="1" required><label>Сумма, ₽</label><input name="amount" type="number" min="0.01" step="0.01" required><button class="btn">Начислить баланс</button></form><a class="accent" href="/admin/panel">← В админ-панель</a></div>')

@app.route("/admin/panel")
@admin_required
def admin_panel():
    c=conn(); users=c.execute("SELECT id,email,verified,created,public_id FROM users ORDER BY id DESC").fetchall(); ads=c.execute("SELECT * FROM listings ORDER BY id DESC").fetchall(); tickets=c.execute("SELECT tickets.*,users.email FROM tickets JOIN users ON users.id=tickets.user_id ORDER BY tickets.id DESC").fetchall(); c.close()
    ur="".join(f'<tr><td>{u["public_id"] or "—"}</td><td>{u["email"]}</td><td>{ "Да" if u["verified"] else "Нет"}</td></tr>' for u in users) or '<tr><td colspan="3">Пользователей пока нет</td></tr>'
    ar="".join(f'<tr><td>{p["id"]}</td><td>{p["title"]}</td><td>{p["game"]}/{p["kind"]}</td><td>{p["status"]}</td><td><form method="post" action="/admin/listing/{p["id"]}"><button class="btn" name="status" value="Одобрено">Одобрить</button> <button class="btn btn2" name="status" value="Отклонено">Отклонить</button></form></td></tr>' for p in ads) or '<tr><td colspan="5">Объявлений пока нет</td></tr>'
    tr="".join(f'<tr><td>#{t["id"]}</td><td>{t["email"]}</td><td>{t["subject"]}: {t["message"]}</td><td>{t["status"]}</td></tr>' for t in tickets) or '<tr><td colspan="4">Обращений пока нет</td></tr>'
    return page("Админ-панель",f'<div class="box"><h1>Админ-панель MAVERO</h1><p><a class="btn" href="/admin/balance">➕ Пополнить баланс</a> <a class="btn btn2" href="/admin/logout">Выйти из админки</a></p><h2>Пользователи</h2><table><tr><th>Публичный ID</th><th>Почта</th><th>Подтверждена</th></tr>{ur}</table><h2>Объявления — модерация</h2><table><tr><th>ID</th><th>Название</th><th>Категория</th><th>Статус</th><th>Действие</th></tr>{ar}</table><h2>Обращения поддержки</h2><table><tr><th>ID</th><th>Пользователь</th><th>Текст</th><th>Статус</th></tr>{tr}</table></div>')

@app.route("/admin/listing/<int:lid>",methods=["POST"])
@admin_required
def moderate(lid):
    status=request.form.get("status")
    if status not in ["Одобрено","Отклонено"]: abort(400)
    c=conn(); c.execute("UPDATE listings SET status=? WHERE id=?",(status,lid)); c.commit(); c.close()
    return redirect(url_for("admin_panel"))

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin",None); return redirect("/")

# Инициализация также при запуске через WSGI/Flask CLI.
init_db()

if __name__=="__main__":
    app.run(host="0.0.0.0",port=5000,debug=False)
