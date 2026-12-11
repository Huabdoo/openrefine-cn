"""Redeem-code download system (Flask blueprint + SQLite).

Self-contained module for the existing Flask site. The merchant generates
one-time redeem codes in the admin area; a customer enters a code on the
public /redeem page and, after validation, receives a short-lived download
link. The actual file is streamed by this backend (local file or private
GitHub release asset), so the GitHub repository address is never exposed.

Configuration (environment variables, same pattern as the site's config.py):
  ADMIN_KEY          required for every /admin/redeem/* API call
                     (sent as the X-Admin-Key header, never in a URL)
  REDEEM_DB_PATH     SQLite file for redeem tables
                     (falls back to DB_PATH, then ./data/redeem.db)
  DOWNLOAD_FILE_PATH local file to deliver (preferred)
  DOWNLOAD_FILENAME  filename shown to the customer (default: basename)
  GITHUB_OWNER / GITHUB_REPO / GITHUB_ASSET_ID / GITHUB_TOKEN
                     alternative delivery: stream a private GitHub release
                     asset server-side; the client only sees /download/<token>

Security notes:
  - Codes are marked used with a single atomic UPDATE ... WHERE used_at IS
    NULL, so one code can never be redeemed twice, even concurrently.
  - Download tokens are random (secrets.token_urlsafe(32)); only their
    SHA-256 hash is stored. Tokens live 30 minutes and allow 3 downloads.
  - Redeem attempts are rate-limited per IP (10 failures / 10 minutes).
  - Codes themselves are stored in plaintext because the merchant must be
    able to export them for sale/delivery; keep the DB file and .env out of
    any web-served directory.
"""
import csv
import hashlib
import hmac
import io
import os
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.request
from functools import wraps

from flask import (Blueprint, Response, abort, jsonify, render_template_string,
                   request, send_file, stream_with_context)

redeem_bp = Blueprint("redeem", __name__)

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no I/L/O/0/1 ambiguity
CODE_RE = re.compile(r"^ORCN-[A-Z2-9]{6}-[A-Z2-9]{6}$")
TOKEN_TTL_SECONDS = 30 * 60
TOKEN_MAX_DOWNLOADS = 3
RATE_LIMIT_FAILURES = 10
RATE_LIMIT_WINDOW = 10 * 60
FAILURE_RESULTS = ("not_found", "disabled", "expired", "used", "invalid")
DEFAULT_PRODUCT = "OpenRefine 中文整理包"


# ---------------------------------------------------------------------------
# Config / DB helpers
# ---------------------------------------------------------------------------
def _cfg(name, default=""):
    return os.environ.get(name, default)


def _db_path():
    path = _cfg("REDEEM_DB_PATH") or _cfg("DB_PATH")
    if not path:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "data", "redeem.db")
    return path


def _connect():
    path = _db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_redeem_db():
    conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS redeem_codes (
                code TEXT PRIMARY KEY,
                product TEXT NOT NULL,
                order_no TEXT,
                enabled INTEGER NOT NULL DEFAULT 1,
                expires_at REAL,
                used_at REAL,
                used_ip TEXT,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS redeem_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT,
                ip TEXT,
                result TEXT,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS download_tokens (
                token_hash TEXT PRIMARY KEY,
                code TEXT NOT NULL,
                expires_at REAL NOT NULL,
                downloads_left INTEGER NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_redeem_log_ip_time
                ON redeem_logs (ip, created_at);
            """
        )
        conn.commit()
    finally:
        conn.close()


def register(app):
    """Initialise tables and register the blueprint on a Flask app."""
    init_redeem_db()
    app.register_blueprint(redeem_bp)
    return app


def _client_ip():
    return request.remote_addr or ""


def _log(conn, code, result):
    conn.execute(
        "INSERT INTO redeem_logs (code, ip, result, created_at)"
        " VALUES (?, ?, ?, ?)",
        (code, _client_ip(), result, time.time()),
    )


def _iso(ts):
    if ts is None:
        return ""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def _code_status(row, now=None):
    now = time.time() if now is None else now
    if row["used_at"] is not None:
        return "已使用"
    if not row["enabled"]:
        return "已禁用"
    if row["expires_at"] is not None and now >= row["expires_at"]:
        return "已过期"
    return "可使用"


def _generate_code(conn):
    for _ in range(100):
        part = lambda: "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        code = f"ORCN-{part()}-{part()}"
        exists = conn.execute(
            "SELECT 1 FROM redeem_codes WHERE code = ?", (code,)).fetchone()
        if exists is None:
            return code
    raise RuntimeError("could not generate a unique redeem code")


def _normalize_code(raw):
    code = re.sub(r"\s+", "", str(raw or "")).upper()
    if re.fullmatch(r"ORCN[A-Z2-9]{12}", code):
        code = f"ORCN-{code[4:10]}-{code[10:16]}"
    return code


# ---------------------------------------------------------------------------
# Admin auth (same X-Admin-Key pattern as the existing site)
# ---------------------------------------------------------------------------
def require_admin(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        admin_key = _cfg("ADMIN_KEY")
        if not admin_key:
            abort(503, description="admin disabled: ADMIN_KEY not configured")
        provided = request.headers.get("X-Admin-Key", "")
        if not hmac.compare_digest(provided, admin_key):
            abort(401)
        return fn(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# Admin APIs
# ---------------------------------------------------------------------------
@redeem_bp.post("/admin/redeem/codes/batch")
@require_admin
def admin_batch_create():
    body = request.get_json(silent=True) or {}
    try:
        count = int(body.get("count", 1))
    except (TypeError, ValueError):
        abort(400, description="count must be a number")
    if count < 1 or count > 500:
        abort(400, description="count must be within [1, 500]")
    product = str(body.get("product") or DEFAULT_PRODUCT)
    order_no = body.get("order_no") or None
    expires_at = None
    expires_days = body.get("expires_days")
    if expires_days:
        try:
            expires_days = float(expires_days)
        except (TypeError, ValueError):
            abort(400, description="expires_days must be a number")
        if expires_days <= 0:
            abort(400, description="expires_days must be positive")
        expires_at = time.time() + expires_days * 86400

    conn = _connect()
    try:
        codes = []
        now = time.time()
        for _ in range(count):
            code = _generate_code(conn)
            conn.execute(
                "INSERT INTO redeem_codes"
                " (code, product, order_no, enabled, expires_at, created_at)"
                " VALUES (?, ?, ?, 1, ?, ?)",
                (code, product, order_no, expires_at, now),
            )
            codes.append(code)
        conn.commit()
    finally:
        conn.close()
    return jsonify(ok=True, count=len(codes), codes=codes,
                   product=product, expires_at=_iso(expires_at) or None)


@redeem_bp.get("/admin/redeem/codes")
@require_admin
def admin_list_codes():
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM redeem_codes ORDER BY created_at DESC LIMIT 1000"
        ).fetchall()
    finally:
        conn.close()
    now = time.time()
    return jsonify(ok=True, codes=[
        {
            "code": r["code"],
            "product": r["product"],
            "order_no": r["order_no"] or "",
            "enabled": bool(r["enabled"]),
            "status": _code_status(r, now),
            "expires_at": _iso(r["expires_at"]),
            "used_at": _iso(r["used_at"]),
            "used_ip": r["used_ip"] or "",
            "created_at": _iso(r["created_at"]),
        }
        for r in rows
    ])


@redeem_bp.post("/admin/redeem/codes/<code>/toggle")
@require_admin
def admin_toggle_code(code):
    code = _normalize_code(code)
    body = request.get_json(silent=True) or {}
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT enabled FROM redeem_codes WHERE code = ?",
            (code,)).fetchone()
        if row is None:
            abort(404, description="领取码不存在")
        if "enabled" in body:
            new_enabled = 1 if body["enabled"] else 0
        else:
            new_enabled = 0 if row["enabled"] else 1
        conn.execute(
            "UPDATE redeem_codes SET enabled = ? WHERE code = ?",
            (new_enabled, code))
        conn.commit()
    finally:
        conn.close()
    return jsonify(ok=True, code=code, enabled=bool(new_enabled))


@redeem_bp.get("/admin/redeem/export.csv")
@require_admin
def admin_export_csv():
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM redeem_codes ORDER BY created_at DESC").fetchall()
    finally:
        conn.close()
    now = time.time()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["code", "product", "order_no", "status", "enabled",
                     "expires_at", "used_at", "used_ip", "created_at"])
    for r in rows:
        writer.writerow([
            r["code"], r["product"], r["order_no"] or "",
            _code_status(r, now), "1" if r["enabled"] else "0",
            _iso(r["expires_at"]), _iso(r["used_at"]),
            r["used_ip"] or "", _iso(r["created_at"]),
        ])
    resp = Response(buf.getvalue(), mimetype="text/csv; charset=utf-8")
    resp.headers["Content-Disposition"] = \
        "attachment; filename=redeem-codes.csv"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@redeem_bp.get("/admin/redeem/logs")
@require_admin
def admin_logs():
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM redeem_logs ORDER BY id DESC LIMIT 200"
        ).fetchall()
    finally:
        conn.close()
    return jsonify(ok=True, logs=[
        {"code": r["code"] or "", "ip": r["ip"] or "",
         "result": r["result"] or "", "created_at": _iso(r["created_at"])}
        for r in rows
    ])


# ---------------------------------------------------------------------------
# Public redeem flow
# ---------------------------------------------------------------------------
def _wants_json():
    return request.is_json or "application/json" in (
        request.headers.get("Accept") or "")


def _redeem_error(status, message):
    if _wants_json():
        return jsonify(ok=False, error=message), status
    return render_template_string(RESULT_PAGE, ok=False, message=message,
                                  download_url=""), status


@redeem_bp.post("/redeem")
def redeem():
    data = request.get_json(silent=True) or request.form
    code = _normalize_code(data.get("code", ""))
    order_no = (data.get("order_no") or "").strip() or None
    now = time.time()
    ip = _client_ip()

    conn = _connect()
    try:
        placeholders = ",".join("?" for _ in FAILURE_RESULTS)
        failures = conn.execute(
            f"SELECT COUNT(*) AS c FROM redeem_logs WHERE ip = ?"
            f" AND result IN ({placeholders}) AND created_at > ?",
            (ip, *FAILURE_RESULTS, now - RATE_LIMIT_WINDOW),
        ).fetchone()["c"]
        if failures >= RATE_LIMIT_FAILURES:
            _log(conn, code or None, "rate_limited")
            conn.commit()
            return _redeem_error(429, "尝试次数过多，请稍后再试")

        if not CODE_RE.match(code):
            _log(conn, code or None, "invalid")
            conn.commit()
            return _redeem_error(400, "领取码格式不正确")

        row = conn.execute(
            "SELECT * FROM redeem_codes WHERE code = ?", (code,)).fetchone()
        if row is None:
            _log(conn, code, "not_found")
            conn.commit()
            return _redeem_error(404, "领取码不存在，请核对后重试")
        if not row["enabled"]:
            _log(conn, code, "disabled")
            conn.commit()
            return _redeem_error(403, "领取码已禁用，请联系卖家")
        if row["used_at"] is not None:
            _log(conn, code, "used")
            conn.commit()
            return _redeem_error(409, "领取码已使用，每个领取码只能兑换一次")
        if row["expires_at"] is not None and now >= row["expires_at"]:
            _log(conn, code, "expired")
            conn.commit()
            return _redeem_error(410, "领取码已过期，请联系卖家")

        # Atomic one-time claim: only one concurrent request can win.
        cur = conn.execute(
            "UPDATE redeem_codes SET used_at = ?, used_ip = ?,"
            " order_no = COALESCE(?, order_no)"
            " WHERE code = ? AND used_at IS NULL AND enabled = 1"
            " AND (expires_at IS NULL OR expires_at > ?)",
            (now, ip, order_no, code, now),
        )
        if cur.rowcount != 1:
            _log(conn, code, "used")
            conn.commit()
            return _redeem_error(409, "领取码已使用，每个领取码只能兑换一次")

        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        conn.execute(
            "INSERT INTO download_tokens"
            " (token_hash, code, expires_at, downloads_left, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (token_hash, code, now + TOKEN_TTL_SECONDS,
             TOKEN_MAX_DOWNLOADS, now),
        )
        _log(conn, code, "success")
        conn.commit()
        product = row["product"]
    finally:
        conn.close()

    download_url = f"/download/{token}"
    if _wants_json():
        return jsonify(ok=True, product=product, download_url=download_url,
                       expires_in_seconds=TOKEN_TTL_SECONDS,
                       max_downloads=TOKEN_MAX_DOWNLOADS)
    return render_template_string(
        RESULT_PAGE, ok=True,
        message=f"兑换成功：{product}。下载链接 30 分钟内有效，最多可下载 3 次。",
        download_url=download_url)


# ---------------------------------------------------------------------------
# Download delivery (backend streams the file; origin never exposed)
# ---------------------------------------------------------------------------
def _download_name():
    name = _cfg("DOWNLOAD_FILENAME")
    if name:
        return name
    path = _cfg("DOWNLOAD_FILE_PATH")
    return os.path.basename(path) if path else "download.zip"


def _stream_github_asset():
    owner = _cfg("GITHUB_OWNER")
    repo = _cfg("GITHUB_REPO")
    asset_id = _cfg("GITHUB_ASSET_ID")
    token = _cfg("GITHUB_TOKEN")
    if not (owner and repo and asset_id and token):
        return None
    url = (f"https://api.github.com/repos/{owner}/{repo}"
           f"/releases/assets/{asset_id}")
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/octet-stream",
        "User-Agent": "redeem-system/1.0",
    })
    try:
        upstream = urllib.request.urlopen(req, timeout=60)
    except (urllib.error.URLError, OSError):
        abort(502, description="下载源暂时不可用，请稍后重试")

    def generate():
        try:
            while True:
                chunk = upstream.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            upstream.close()

    resp = Response(stream_with_context(generate()),
                    mimetype="application/octet-stream")
    resp.headers["Content-Disposition"] = \
        f'attachment; filename="{_download_name()}"'
    return resp


@redeem_bp.get("/download/<token>")
def download(token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM download_tokens WHERE token_hash = ?",
            (token_hash,)).fetchone()
        if row is None:
            abort(404, description="下载链接无效")
        if now >= row["expires_at"]:
            abort(410, description="下载链接已过期")
        cur = conn.execute(
            "UPDATE download_tokens SET downloads_left = downloads_left - 1"
            " WHERE token_hash = ? AND downloads_left > 0 AND expires_at > ?",
            (token_hash, now),
        )
        conn.commit()
        if cur.rowcount != 1:
            abort(410, description="下载次数已用完")
    finally:
        conn.close()

    path = _cfg("DOWNLOAD_FILE_PATH")
    if path and os.path.isfile(path):
        resp = send_file(path, as_attachment=True,
                         download_name=_download_name())
    else:
        resp = _stream_github_asset()
        if resp is None:
            abort(503, description="下载暂未配置，请联系卖家")
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------------------------
# HTML pages (inline templates, Chinese UI)
# ---------------------------------------------------------------------------
_PAGE_HEAD = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>
body{font-family:system-ui,-apple-system,"Microsoft YaHei",sans-serif;
margin:0;background:#f6f7f9;color:#222}
.wrap{max-width:560px;margin:40px auto;padding:24px;background:#fff;
border-radius:12px;box-shadow:0 2px 12px rgba(0,0,0,.08)}
h1{font-size:20px;margin:0 0 16px}
label{display:block;margin:14px 0 6px;font-size:14px;color:#444}
input{width:100%%;box-sizing:border-box;padding:10px;font-size:16px;
border:1px solid #ccc;border-radius:8px}
button{margin-top:18px;width:100%%;padding:12px;font-size:16px;border:0;
border-radius:8px;background:#2563eb;color:#fff;cursor:pointer}
a.dl{display:block;margin-top:18px;padding:12px;text-align:center;
background:#16a34a;color:#fff;border-radius:8px;text-decoration:none;
font-size:16px}
.msg{margin-top:14px;padding:10px;border-radius:8px;background:#fef2f2;
color:#b91c1c;font-size:14px}
.ok{background:#f0fdf4;color:#15803d}
table{width:100%%;border-collapse:collapse;font-size:13px;margin-top:12px}
td,th{border-bottom:1px solid #eee;padding:6px 4px;text-align:left;
word-break:break-all}
.small{font-size:12px;color:#777;margin-top:10px}
</style></head><body><div class="wrap">"""

RESULT_PAGE = _PAGE_HEAD % "领取结果" + """
<h1>领取结果</h1>
<div class="msg {{ 'ok' if ok else '' }}">{{ message }}</div>
{% if download_url %}<a class="dl" href="{{ download_url }}">下载文件</a>{% endif %}
<p class="small">每个领取码只能兑换一次。如有问题请联系卖家售后，并提供订单号。</p>
</div></body></html>"""

REDEEM_PAGE = _PAGE_HEAD % "领取码兑换" + """
<h1>领取码兑换</h1>
<form id="f">
<label>领取码</label>
<input id="code" placeholder="ORCN-XXXXXX-XXXXXX" autocomplete="off" required>
<label>订单号（可选，便于售后核对）</label>
<input id="order" autocomplete="off">
<button type="submit">兑换</button>
</form>
<div id="out"></div>
<script>
document.getElementById('f').addEventListener('submit', async function(e){
  e.preventDefault();
  var out = document.getElementById('out');
  out.innerHTML = '<div class="msg ok">正在验证…</div>';
  var r = await fetch('/redeem', {method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({code: document.getElementById('code').value,
      order_no: document.getElementById('order').value})});
  var d = await r.json().catch(function(){return {};});
  if (d.ok) {
    out.innerHTML = '<div class="msg ok">兑换成功：' + d.product +
      '。下载链接 30 分钟内有效，最多下载 3 次。</div>' +
      '<a class="dl" href="' + d.download_url + '">下载文件</a>';
  } else {
    out.innerHTML = '<div class="msg">' + (d.error || '兑换失败，请重试') + '</div>';
  }
});
</script>
</div></body></html>"""

ADMIN_PAGE = _PAGE_HEAD % "领取码管理" + """
<h1>领取码管理</h1>
<label>管理员密钥（ADMIN_KEY）</label>
<input id="key" type="password" autocomplete="off">
<label>批量生成数量（1–500）</label>
<input id="count" type="number" value="10" min="1" max="500">
<label>有效期天数（留空 = 不过期）</label>
<input id="days" type="number" min="1">
<label>商品名</label>
<input id="product" value="OpenRefine 中文整理包">
<label>订单号（可选）</label>
<input id="order">
<button id="gen">批量生成领取码</button>
<button id="list" style="background:#374151">刷新领取码列表</button>
<button id="exp" style="background:#374151">导出 CSV</button>
<div id="out"></div>
<script>
function key(){ return document.getElementById('key').value; }
function hdr(){ return {'Content-Type':'application/json','X-Admin-Key':key()}; }
document.getElementById('key').value = sessionStorage.getItem('rk') || '';
document.getElementById('key').addEventListener('change', function(){
  sessionStorage.setItem('rk', key()); });
document.getElementById('gen').addEventListener('click', async function(){
  var body = {count: parseInt(document.getElementById('count').value || '1'),
    product: document.getElementById('product').value,
    order_no: document.getElementById('order').value || null};
  var days = document.getElementById('days').value;
  if (days) body.expires_days = parseFloat(days);
  var r = await fetch('/admin/redeem/codes/batch',
    {method:'POST', headers:hdr(), body:JSON.stringify(body)});
  var d = await r.json().catch(function(){return {};});
  document.getElementById('out').innerHTML = d.ok
    ? '<div class="msg ok">已生成 ' + d.count + ' 个：<br>' +
      d.codes.join('<br>') + '</div>'
    : '<div class="msg">生成失败（状态 ' + r.status + '），请检查密钥。</div>';
});
document.getElementById('list').addEventListener('click', async function(){
  var r = await fetch('/admin/redeem/codes', {headers:hdr()});
  var d = await r.json().catch(function(){return {};});
  if (!d.ok) { document.getElementById('out').innerHTML =
    '<div class="msg">读取失败（状态 ' + r.status + '）。</div>'; return; }
  var h = '<table><tr><th>领取码</th><th>状态</th><th>订单号</th><th>兑换时间</th><th>操作</th></tr>';
  d.codes.forEach(function(c){
    h += '<tr><td>' + c.code + '</td><td>' + c.status + '</td><td>' +
      (c.order_no || '') + '</td><td>' + (c.used_at || '') + '</td>' +
      '<td><a href="#" data-code="' + c.code + '">' +
      (c.enabled ? '禁用' : '启用') + '</a></td></tr>';
  });
  document.getElementById('out').innerHTML = h + '</table>';
  document.querySelectorAll('[data-code]').forEach(function(a){
    a.addEventListener('click', async function(e){
      e.preventDefault();
      await fetch('/admin/redeem/codes/' + a.dataset.code + '/toggle',
        {method:'POST', headers:hdr(), body:'{}'});
      document.getElementById('list').click();
    });
  });
});
document.getElementById('exp').addEventListener('click', async function(){
  var r = await fetch('/admin/redeem/export.csv', {headers:hdr()});
  if (!r.ok) { document.getElementById('out').innerHTML =
    '<div class="msg">导出失败（状态 ' + r.status + '）。</div>'; return; }
  var blob = await r.blob();
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = 'redeem-codes.csv';
  a.click(); URL.revokeObjectURL(a.href);
});
</script>
</div></body></html>"""


@redeem_bp.get("/redeem")
def redeem_page():
    return render_template_string(REDEEM_PAGE)


@redeem_bp.get("/admin/redeem")
def admin_page():
    return render_template_string(ADMIN_PAGE)
