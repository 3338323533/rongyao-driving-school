#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""荣耀驾校介绍站。Python 标准库 HTTP 服务 + SQLite，无第三方依赖。"""

import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import traceback
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
CN = timezone(timedelta(hours=8))
DEMO_PASSWORD = "change-me-before-deploy"
SESSION_HOURS = 12

PROFILE_KEYS = (
    "school_name",
    "school_name_en",
    "address",
    "address_short",
    "phone",
    "wechat",
    "hours",
)

DEFAULTS = {
    "school_name": "荣耀驾校",
    "school_name_en": "HONOUR DRIVING SCHOOL",
    "address": "江西省九江市永修县恒丰企业集团·荣耀驾校",
    "address_short": "江西省九江市永修县恒丰企业集团",
    "phone": "待补充",
    "wechat": "待补充",
    "hours": "待补充",
    "daily_cap": "20",
}

STATUSES = ("待联系", "已确认", "已到访", "未到", "已取消")
BIZ_OPTIONS = ("报名咨询", "费用说明", "到校看场地", "学车进度")
SLOT_WINDOWS = (
    ("09:00", "11:00"),
    ("11:00", "13:00"),
    ("14:00", "16:00"),
    ("16:00", "18:00"),
)
CANON_SLOTS = tuple("%s–%s" % pair for pair in SLOT_WINDOWS)
HOURS_RE = re.compile(
    r"^\s*(\d{1,2}):(\d{2})\s*[–—\-~]\s*(\d{1,2}):(\d{2})\s*$"
)
CODE_RE = re.compile(r"^RY\d{8,12}$")

STATIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/admin": "admin.html",
    "/admin.html": "admin.html",
    "/query": "query.html",
    "/query.html": "query.html",
    "/styles.css": "styles.css",
    "/app.js": "app.js",
    "/admin.js": "admin.js",
    "/query.js": "query.js",
    "/assets/favicon.svg": "assets/favicon.svg",
}

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

_buckets = {}
_bucket_lock = threading.Lock()


def load_env(path):
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)


def db_path():
    return os.environ.get("SCHOOL_DB", os.path.join(ROOT, "data", "school.sqlite"))


def now_cn():
    return datetime.now(CN)


def iso(moment):
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def ymd(moment):
    return moment.strftime("%Y-%m-%d")


def admin_password():
    password = os.environ.get("ADMIN_PASSWORD", "").strip()
    if not password:
        return DEMO_PASSWORD, True
    return password, False


def cookie_secure():
    return os.environ.get("COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes")


def connect():
    os.makedirs(os.path.dirname(db_path()), exist_ok=True)
    conn = sqlite3.connect(db_path(), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.isolation_level = None
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=3000")
    return conn


def init_db():
    conn = connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS appointments (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              code TEXT NOT NULL UNIQUE,
              name TEXT NOT NULL,
              phone TEXT NOT NULL,
              biz TEXT NOT NULL,
              note TEXT NOT NULL DEFAULT '',
              slot_date TEXT NOT NULL,
              slot_label TEXT NOT NULL,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_appt_date ON appointments(slot_date, status)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
              token TEXT PRIMARY KEY,
              created_at TEXT NOT NULL,
              expires_at TEXT NOT NULL
            )
            """
        )
        for key, value in DEFAULTS.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO NOTHING",
                (key, value),
            )
    finally:
        conn.close()


def get_setting(conn, key):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return DEFAULTS[key]
    return row["value"]


def parse_cap(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not re.fullmatch(r"\d+", text):
            return None
        value = int(text)
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < 0 or number > 9999:
        return None
    return number


def get_cap(conn):
    parsed = parse_cap(get_setting(conn, "daily_cap"))
    if parsed is None:
        return int(DEFAULTS["daily_cap"])
    return parsed


def count_active(conn, date_text):
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM appointments WHERE slot_date = ? AND status != '已取消'",
        (date_text,),
    ).fetchone()
    return int(row["n"])


def day_payload(conn, moment, label, now):
    date_text = ymd(moment)
    cap = get_cap(conn)
    count = count_active(conn, date_text)
    remaining = None if cap == 0 else max(0, cap - count)
    full = bool(cap > 0 and count >= cap)
    is_today = date_text == ymd(now)
    minutes = now.hour * 60 + now.minute
    slots = []
    for start, end in SLOT_WINDOWS:
        end_h, end_m = end.split(":")
        end_minutes = int(end_h) * 60 + int(end_m)
        if is_today and minutes >= end_minutes:
            continue
        slots.append({"label": "%s–%s" % (start, end), "disabled": full})
    return {
        "date": date_text,
        "label": label,
        "count": count,
        "cap": cap,
        "remaining": remaining,
        "full": full,
        "slots": slots,
    }


def schedule_payload(conn, now=None):
    now = now or now_cn()
    tomorrow = now + timedelta(days=1)
    return {
        "timezone": "Asia/Shanghai",
        "days": [
            day_payload(conn, now, "今天", now),
            day_payload(conn, tomorrow, "明天", now),
        ],
    }


def hours_state(value, now):
    text = (value or "").strip() or "待补充"
    unknown = {
        "hours": text,
        "hours_known": False,
        "open": None,
        "hours_text": "营业时间待补充" if text == "待补充" else text,
    }
    if text == "待补充":
        return unknown
    match = HOURS_RE.match(text)
    if not match:
        return unknown
    start_h, start_m, end_h, end_m = (int(part) for part in match.groups())
    if not (
        0 <= start_h <= 23
        and 0 <= start_m <= 59
        and 0 <= end_h <= 23
        and 0 <= end_m <= 59
    ):
        return unknown
    start = start_h * 60 + start_m
    end = end_h * 60 + end_m
    current = now.hour * 60 + now.minute
    label = "%02d:%02d–%02d:%02d" % (start_h, start_m, end_h, end_m)
    if start >= end:
        return {
            "hours": text,
            "hours_known": False,
            "open": None,
            "hours_text": text,
        }
    if start <= current < end:
        state = "营业中 · %s" % label
        open_now = True
    elif current < start:
        state = "尚未到营业时间 · %s" % label
        open_now = False
    else:
        state = "今日营业已结束 · %s" % label
        open_now = False
    return {
        "hours": label,
        "hours_known": True,
        "open": open_now,
        "hours_text": state,
    }


def public_site(conn):
    now = now_cn()
    data = {key: get_setting(conn, key) for key in PROFILE_KEYS}
    data.update(hours_state(data["hours"], now))
    digits = re.sub(r"\D", "", data["phone"] or "")
    data["phone_ready"] = data["phone"] != "待补充" and len(digits) >= 7
    data["phone_digits"] = digits if data["phone_ready"] else ""
    wechat = (data["wechat"] or "").strip()
    data["wechat_ready"] = wechat not in ("", "待补充")
    if wechat.startswith("https://") or wechat.startswith("http://"):
        data["wechat_href"] = wechat
    else:
        data["wechat_href"] = ""
    data["dailyCap"] = get_cap(conn)
    return data


def clean_line(value, limit):
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    text = "".join(ch for ch in text if ord(ch) >= 32)
    if "<" in text or ">" in text:
        return None
    if len(text) > limit:
        return None
    return text


def validate_profile(body):
    name = clean_line(body.get("school_name"), 30)
    if not name:
        return None, "请填写驾校名称，30 字以内"
    english = clean_line(body.get("school_name_en"), 60)
    if english is None:
        return None, "英文名称请控制在 60 字以内，且不要包含尖括号"
    address = clean_line(body.get("address"), 100)
    if not address:
        return None, "请填写完整地址，100 字以内"
    short = clean_line(body.get("address_short"), 80)
    if short is None:
        return None, "简短地址请控制在 80 字以内"
    phone = clean_line(body.get("phone"), 20)
    if not phone:
        return None, "请填写电话；还不知道就填「待补充」"
    if phone != "待补充" and re.search(r"[A-Za-z\u4e00-\u9fff]", phone):
        return None, "电话请填写号码，或保留「待补充」"
    wechat = clean_line(body.get("wechat"), 80)
    if not wechat:
        return None, "请填写微信或企业微信；还没有就填「待补充」"
    hours = clean_line(body.get("hours"), 40)
    if not hours:
        return None, "请填写营业时间；还不知道就填「待补充」"
    return {
        "school_name": name,
        "school_name_en": english,
        "address": address,
        "address_short": short,
        "phone": phone,
        "wechat": wechat,
        "hours": hours,
    }, None


def normalize_slot(label):
    text = str(label or "").strip().replace("—", "–").replace("~", "–").replace("-", "–")
    text = re.sub(r"\s+", "", text)
    return text


def next_code(conn, moment):
    prefix = "RY" + moment.strftime("%Y%m%d")
    row = conn.execute(
        "SELECT code FROM appointments WHERE code LIKE ? ORDER BY code DESC LIMIT 1",
        (prefix + "%",),
    ).fetchone()
    number = 1
    if row:
        tail = row["code"][len(prefix) :]
        if tail.isdigit():
            number = int(tail) + 1
    return "%s%03d" % (prefix, number)


def appointment_public(row):
    return {
        "code": row["code"],
        "name": row["name"],
        "biz": row["biz"],
        "note": row["note"],
        "slot_date": row["slot_date"],
        "slot_label": row["slot_label"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


def appointment_admin(row):
    data = appointment_public(row)
    data["id"] = row["id"]
    data["phone"] = row["phone"]
    return data


def rate_limit(key, limit, window):
    now = time.time()
    with _bucket_lock:
        stamps = [item for item in _buckets.get(key, []) if now - item < window]
        if len(stamps) >= limit:
            _buckets[key] = stamps
            return False
        stamps.append(now)
        _buckets[key] = stamps
        return True


def client_ip(handler):
    if handler.client_address:
        return handler.client_address[0]
    return "local"


class Handler(BaseHTTPRequestHandler):
    server_version = "HonourSchool/1.0"

    def log_message(self, fmt, *args):
        try:
            message = fmt % args
        except Exception:
            message = str(args)
        message = message.split("?", 1)[0]
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), message))

    def send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        if extra_headers:
            for key, value in extra_headers:
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, status, body, content_type, cache):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            raise ValueError("bad length")
        if length < 0 or length > 65536:
            raise ValueError("too big")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("bad json")
        if not isinstance(data, dict):
            raise ValueError("bad json")
        return data

    def cookies(self):
        found = {}
        header = self.headers.get("Cookie") or ""
        for part in header.split(";"):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            found[key.strip()] = value.strip()
        return found

    def same_origin(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host") or ""
        parsed = urllib.parse.urlparse(origin)
        return parsed.netloc == host and parsed.scheme in ("http", "https")

    def require_origin(self):
        if self.same_origin():
            return True
        self.send_json(403, {"error": "请求来源不被接受"})
        return False

    def current_admin(self, conn):
        token = self.cookies().get("session") or ""
        if not token or len(token) > 200:
            return False
        row = conn.execute(
            "SELECT expires_at FROM sessions WHERE token = ?",
            (token,),
        ).fetchone()
        if row is None:
            return False
        if row["expires_at"] < iso(now_cn()):
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return False
        return True

    def require_admin(self, conn):
        if self.current_admin(conn):
            return True
        self.send_json(401, {"error": "请先登录"})
        return False

    def route_path(self):
        parsed = urllib.parse.urlparse(self.path)
        return urllib.parse.unquote(parsed.path), urllib.parse.parse_qs(parsed.query)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_PATCH(self):
        self.dispatch("PATCH")

    def dispatch(self, method):
        try:
            path, query = self.route_path()
            if path.startswith("/api/"):
                self.dispatch_api(method, path, query)
            elif method == "GET":
                self.serve_static(path)
            else:
                self.send_json(405, {"error": "不支持的请求"})
        except ValueError as exc:
            message = "请求格式不正确"
            if str(exc) == "too big":
                message = "提交内容过大"
            self.send_json(400, {"error": message})
        except Exception:
            traceback.print_exc()
            self.send_json(500, {"error": "服务器出错了，请稍后再试"})

    def dispatch_api(self, method, path, query):
        if method in ("POST", "PUT", "PATCH") and not self.require_origin():
            return
        if method == "GET" and path == "/api/public/site":
            self.handle_site()
            return
        if method == "GET" and path == "/api/public/schedule":
            self.handle_schedule()
            return
        if method == "GET" and path == "/api/public/status":
            self.handle_status(query)
            return
        if method == "POST" and path == "/api/public/appointments":
            self.handle_create_appointment()
            return
        if method == "POST" and path == "/api/public/query":
            self.handle_query()
            return
        if method == "POST" and path == "/api/admin/login":
            self.handle_login()
            return
        if method == "POST" and path == "/api/admin/logout":
            self.handle_logout()
            return
        if method == "GET" and path == "/api/admin/session":
            self.handle_session()
            return
        if method == "GET" and path == "/api/admin/settings":
            self.handle_get_settings()
            return
        if method == "PUT" and path == "/api/admin/settings":
            self.handle_put_settings()
            return
        if method == "GET" and path == "/api/admin/appointments":
            self.handle_list_appointments(query)
            return
        match = re.fullmatch(r"/api/admin/appointments/(\d+)", path)
        if method == "PATCH" and match:
            self.handle_patch_appointment(int(match.group(1)))
            return
        self.send_json(404, {"error": "没有这个接口"})

    def handle_site(self):
        conn = connect()
        try:
            self.send_json(200, public_site(conn))
        finally:
            conn.close()

    def handle_schedule(self):
        conn = connect()
        try:
            self.send_json(200, schedule_payload(conn))
        finally:
            conn.close()

    def handle_status(self, query):
        date_text = (query.get("date") or [""])[0]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_text):
            self.send_json(400, {"error": "日期格式应为 YYYY-MM-DD"})
            return
        conn = connect()
        try:
            now = now_cn()
            try:
                moment = datetime.strptime(date_text, "%Y-%m-%d").replace(tzinfo=CN)
            except ValueError:
                self.send_json(400, {"error": "日期不正确"})
                return
            label = "今天" if date_text == ymd(now) else date_text
            self.send_json(200, day_payload(conn, moment, label, now))
        finally:
            conn.close()

    def handle_create_appointment(self):
        ip = client_ip(self)
        if not rate_limit("appt:" + ip, 8, 3600):
            self.send_json(429, {"error": "提交太频繁，请稍后再试"})
            return
        body = self.read_json()
        name = clean_line(body.get("name"), 20)
        if not name or len(name) < 2:
            self.send_json(400, {"error": "请填写 2–20 字的姓名"})
            return
        phone = re.sub(r"\D", "", str(body.get("phone") or ""))
        if not re.fullmatch(r"1\d{10}", phone):
            self.send_json(400, {"error": "请填写 11 位大陆手机号"})
            return
        biz = str(body.get("biz") or "").strip()
        if biz not in BIZ_OPTIONS:
            self.send_json(400, {"error": "请选择咨询事项"})
            return
        note = clean_line(body.get("note"), 200)
        if note is None:
            self.send_json(400, {"error": "备注请控制在 200 字以内"})
            return
        slot_date = str(body.get("slotDate") or "").strip()
        slot_label = normalize_slot(body.get("slotLabel"))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", slot_date):
            self.send_json(400, {"error": "请选择到校日期"})
            return
        if slot_label not in CANON_SLOTS:
            self.send_json(400, {"error": "请选择到校时段"})
            return
        now = now_cn()
        allowed_dates = {ymd(now), ymd(now + timedelta(days=1))}
        if slot_date not in allowed_dates:
            self.send_json(400, {"error": "目前只能预约今天或明天"})
            return
        if slot_date == ymd(now):
            end_text = slot_label.split("–")[1]
            end_h, end_m = end_text.split(":")
            if now.hour * 60 + now.minute >= int(end_h) * 60 + int(end_m):
                self.send_json(400, {"error": "这个时段已经结束，请另选时间"})
                return
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cap = get_cap(conn)
            count = count_active(conn, slot_date)
            if cap > 0 and count >= cap:
                conn.execute("ROLLBACK")
                today = day_payload(conn, now, "今天", now)
                self.send_json(
                    409,
                    {"error": "这一天的咨询名额已满，请改约另一天", "today": today},
                )
                return
            duplicate = conn.execute(
                """
                SELECT id FROM appointments
                WHERE phone = ? AND slot_date = ? AND slot_label = ? AND status != '已取消'
                """,
                (phone, slot_date, slot_label),
            ).fetchone()
            if duplicate:
                conn.execute("ROLLBACK")
                self.send_json(409, {"error": "这个手机号已经预约了同一时段"})
                return
            code = next_code(conn, now)
            created = iso(now)
            conn.execute(
                """
                INSERT INTO appointments
                  (code, name, phone, biz, note, slot_date, slot_label, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, '待联系', ?)
                """,
                (code, name, phone, biz, note or "", slot_date, slot_label, created),
            )
            conn.execute("COMMIT")
            row = conn.execute(
                "SELECT * FROM appointments WHERE code = ?",
                (code,),
            ).fetchone()
            self.send_json(
                201,
                {
                    "ok": True,
                    "code": code,
                    "item": appointment_public(row),
                    "today": day_payload(conn, now, "今天", now),
                    "schedule": schedule_payload(conn, now),
                },
            )
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            conn.close()

    def handle_query(self):
        ip = client_ip(self)
        if not rate_limit("query:" + ip, 20, 600):
            self.send_json(429, {"error": "查询太频繁，请稍后再试"})
            return
        body = self.read_json()
        code = re.sub(r"\s+", "", str(body.get("code") or "")).upper()
        phone = re.sub(r"\D", "", str(body.get("phone") or ""))
        if not CODE_RE.fullmatch(code) or not re.fullmatch(r"1\d{10}", phone):
            self.send_json(400, {"error": "请填写预约编号和 11 位手机号"})
            return
        conn = connect()
        try:
            row = conn.execute(
                "SELECT * FROM appointments WHERE code = ? AND phone = ?",
                (code, phone),
            ).fetchone()
            if row is None:
                self.send_json(404, {"error": "没有查到匹配的预约，请核对编号和手机号"})
                return
            self.send_json(200, {"ok": True, "item": appointment_public(row)})
        finally:
            conn.close()

    def session_cookie(self, token, max_age):
        parts = [
            "session=%s" % token,
            "HttpOnly",
            "SameSite=Lax",
            "Path=/",
            "Max-Age=%d" % max_age,
        ]
        if cookie_secure():
            parts.append("Secure")
        return [("Set-Cookie", "; ".join(parts))]

    def handle_login(self):
        ip = client_ip(self)
        if not rate_limit("login:" + ip, 10, 600):
            self.send_json(429, {"error": "尝试次数过多，请稍后再试"})
            return
        body = self.read_json()
        provided = str(body.get("password") or "")
        if not provided or len(provided) > 200:
            self.send_json(401, {"error": "密码不正确"})
            return
        expected, _demo = admin_password()
        if not secrets.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
            self.send_json(401, {"error": "密码不正确"})
            return
        now = now_cn()
        token = secrets.token_urlsafe(32)
        conn = connect()
        try:
            conn.execute("DELETE FROM sessions WHERE expires_at < ?", (iso(now),))
            conn.execute(
                "INSERT INTO sessions(token, created_at, expires_at) VALUES(?, ?, ?)",
                (token, iso(now), iso(now + timedelta(hours=SESSION_HOURS))),
            )
        finally:
            conn.close()
        self.send_json(200, {"ok": True}, self.session_cookie(token, SESSION_HOURS * 3600))

    def handle_logout(self):
        token = self.cookies().get("session") or ""
        if token:
            conn = connect()
            try:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            finally:
                conn.close()
        self.send_json(200, {"ok": True}, self.session_cookie("gone", 0))

    def handle_session(self):
        conn = connect()
        try:
            if not self.current_admin(conn):
                self.send_json(401, {"ok": False})
                return
            self.send_json(200, {"ok": True})
        finally:
            conn.close()

    def handle_get_settings(self):
        conn = connect()
        try:
            if not self.require_admin(conn):
                return
            data = public_site(conn)
            self.send_json(200, data)
        finally:
            conn.close()

    def handle_put_settings(self):
        conn = connect()
        try:
            if not self.require_admin(conn):
                return
            body = self.read_json()
            if "school_name" not in body and "dailyCap" in body:
                cap = parse_cap(body.get("dailyCap"))
                if cap is None:
                    self.send_json(400, {"error": "每日上限须为 0–9999 的整数，0 表示不限制"})
                    return
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES('daily_cap', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(cap),),
                )
                now = now_cn()
                self.send_json(
                    200,
                    {
                        "ok": True,
                        "dailyCap": cap,
                        "today": day_payload(conn, now, "今天", now),
                    },
                )
                return
            profile, error = validate_profile(body)
            if error:
                self.send_json(400, {"error": error})
                return
            conn.execute("BEGIN IMMEDIATE")
            for key, value in profile.items():
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )
            if "dailyCap" in body:
                cap = parse_cap(body.get("dailyCap"))
                if cap is None:
                    conn.execute("ROLLBACK")
                    self.send_json(400, {"error": "每日上限须为 0–9999 的整数，0 表示不限制"})
                    return
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES('daily_cap', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(cap),),
                )
            conn.execute("COMMIT")
            self.send_json(200, {"ok": True, "settings": public_site(conn)})
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            conn.close()

    def handle_list_appointments(self, query):
        conn = connect()
        try:
            if not self.require_admin(conn):
                return
            date_text = (query.get("date") or [""])[0].strip()
            status = (query.get("status") or [""])[0].strip()
            keyword = (query.get("q") or [""])[0].strip()
            if date_text and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_text):
                self.send_json(400, {"error": "日期格式不正确"})
                return
            if status and status not in STATUSES:
                self.send_json(400, {"error": "状态不正确"})
                return
            sql = "SELECT * FROM appointments WHERE 1=1"
            args = []
            if date_text:
                sql += " AND slot_date = ?"
                args.append(date_text)
            if status:
                sql += " AND status = ?"
                args.append(status)
            if keyword:
                safe = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                like = "%" + safe + "%"
                sql += " AND (name LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\' OR code LIKE ? ESCAPE '\\')"
                args.extend([like, like, like])
            sql += " ORDER BY slot_date DESC, created_at DESC, id DESC LIMIT 300"
            rows = conn.execute(sql, args).fetchall()
            now = now_cn()
            today = day_payload(conn, now, "今天", now)
            self.send_json(
                200,
                {
                    "items": [appointment_admin(row) for row in rows],
                    "today": today,
                    "dailyCap": today["cap"],
                },
            )
        finally:
            conn.close()

    def handle_patch_appointment(self, appt_id):
        conn = connect()
        try:
            if not self.require_admin(conn):
                return
            body = self.read_json()
            status = str(body.get("status") or "").strip()
            if status not in STATUSES:
                self.send_json(400, {"error": "状态不正确"})
                return
            row = conn.execute(
                "SELECT id FROM appointments WHERE id = ?",
                (appt_id,),
            ).fetchone()
            if row is None:
                self.send_json(404, {"error": "没有这条预约"})
                return
            conn.execute(
                "UPDATE appointments SET status = ? WHERE id = ?",
                (status, appt_id),
            )
            now = now_cn()
            self.send_json(
                200,
                {"ok": True, "today": day_payload(conn, now, "今天", now)},
            )
        finally:
            conn.close()

    def resolve_static(self, path):
        if path in STATIC_FILES:
            full = os.path.join(ROOT, STATIC_FILES[path])
            if os.path.isfile(full):
                return full
            return None
        prefix = "/assets/photos/"
        if not path.startswith(prefix):
            return None
        name = path[len(prefix) :]
        if (
            not name
            or name in (".", "..")
            or ".." in name
            or "/" in name
            or "\\" in name
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", name)
        ):
            return None
        ext = os.path.splitext(name)[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            return None
        full = os.path.realpath(os.path.join(ROOT, "assets", "photos", name))
        photos_root = os.path.realpath(os.path.join(ROOT, "assets", "photos"))
        if not full.startswith(photos_root + os.sep):
            return None
        if os.path.isfile(full):
            return full
        return None

    def serve_static(self, path):
        full = self.resolve_static(path)
        if not full:
            body = (
                "<!DOCTYPE html><html lang=\"zh-CN\"><meta charset=\"utf-8\">"
                "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                "<title>页面不存在 · 荣耀驾校</title>"
                "<body style=\"font-family:sans-serif;padding:48px 20px;line-height:1.7\">"
                "<h1>页面不存在</h1><p><a href=\"/\">返回荣耀驾校首页</a></p>"
            ).encode("utf-8")
            self.send_bytes(404, body, "text/html; charset=utf-8", "no-store")
            return
        ext = os.path.splitext(full)[1].lower()
        content_type = MIME.get(ext, "application/octet-stream")
        with open(full, "rb") as handle:
            body = handle.read()
        cache = "no-cache" if ext in (".html", ".css", ".js") else "public, max-age=86400"
        self.send_bytes(200, body, content_type, cache)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    load_env(os.path.join(ROOT, ".env"))
    init_db()
    host = os.environ.get("HOST", "0.0.0.0").strip() or "0.0.0.0"
    try:
        port = int(os.environ.get("PORT", "8741"))
    except ValueError:
        sys.stderr.write("PORT 必须是数字\n")
        sys.exit(1)
    if not 1 <= port <= 65535:
        sys.stderr.write("PORT 超出范围\n")
        sys.exit(1)
    _password, using_demo = admin_password()
    try:
        httpd = Server((host, port), Handler)
    except OSError as exc:
        sys.stderr.write("端口 %s 无法监听：%s\n" % (port, exc))
        sys.exit(1)
    print("荣耀驾校介绍站  http://127.0.0.1:%s/" % port, flush=True)
    print("管理后台        http://127.0.0.1:%s/admin.html" % port, flush=True)
    print("预约查询        http://127.0.0.1:%s/query.html" % port, flush=True)
    if using_demo:
        print(
            "警告：正在使用本地演示管理员密码。公开部署前必须设置环境变量 ADMIN_PASSWORD。",
            flush=True,
        )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止", flush=True)
        httpd.server_close()


if __name__ == "__main__":
    main()
