# main.py
from fastapi import FastAPI, HTTPException, Query, Form, UploadFile, File, Header

from fastapi.responses import HTMLResponse,RedirectResponse,StreamingResponse
from pydantic import BaseModel
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row
import redis
import os
from dotenv import load_dotenv
from typing import Optional,Dict
from fastapi.middleware.cors import CORSMiddleware
import csv
import io
import hmac
from html import escape as html_escape
from urllib.parse import quote

load_dotenv()

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
RAFFLE_SERVICE_API_KEY = os.getenv("RAFFLE_SERVICE_API_KEY", "")

REGISTRATION_OPEN = True          # 全局开关，可通过 /admin/open|close 修改


def _is_admin_password(password: str) -> bool:
    return bool(ADMIN_PASSWORD) and hmac.compare_digest(password, ADMIN_PASSWORD)


def _render_admin_html(content: str) -> str:
    return (
        content.replace("{{ ADMIN_PASSWORD }}", html_escape(ADMIN_PASSWORD, quote=True))
        .replace("{{ ADMIN_URL_PASSWORD }}", quote(ADMIN_PASSWORD, safe=""))
    )

app = FastAPI(title="CheckIn")

# ===== CORS 允许前端 localhost =====
origins = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://139.224.133.69",
    "http://139.224.133.69:80"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- 数据库 ----------
DSN = os.getenv("DATABASE_URL")
pg_pool = ConnectionPool(conninfo=DSN, min_size=1, max_size=20,
                         kwargs={"row_factory": dict_row})

# ---------- Redis ----------
try:
    r = redis.from_url(os.getenv("REDIS_URL"), decode_responses=True)
    r.ping()
except Exception:
    r = None

# ---------- 模型 ----------
class CheckInRequest(BaseModel):
    reg_code: str

class CheckInResponse(BaseModel):
    status: str
    seat_number: Optional[str] = None
    table_number: Optional[str] = None
    lottery_code: Optional[str] = None

# ==========================  唯一签到接口  ==========================
@app.post("/api/checkin", response_model=CheckInResponse)
def check_in(
    req: CheckInRequest,
    preview: int = Query(0, alias="preview")  # 0=正式签到 1=仅预览
):
    code = req.reg_code.strip()
    if not code.isdigit() or len(code) != 6:
        raise HTTPException(status_code=400, detail="注册码必须是 6 位数字")

    # 1. 缓存
    if r:
        cached = r.hgetall(f"reg:{code}")
        if cached and cached.get("signed") == "1":
            return CheckInResponse(
                status="already_signed",
                seat_number=cached.get("seat"),
                table_number=cached.get("table"),
                lottery_code=code
            )

    # 2. 数据库
    with pg_pool.connection() as conn:
        row = conn.execute(
            "SELECT seat_number, table_number, is_signed "
            "FROM attendees WHERE reg_code = %s",
            (code,)
        ).fetchone()

    # --------- 决策核心 ---------
    if not row:  # 规则 2：注册码错误
        return CheckInResponse(status="not_found")

    if row["is_signed"]:  # 规则 1：已签到永远给座位
        if r:  # 补缓存
            r.hset(f"reg:{code}", mapping={
                "seat": row["seat_number"],
                "table": row["table_number"],
                "signed": "1",
                "lottery_code": code
            })
            r.expire(f"reg:{code}", 3600)
        return CheckInResponse(
            status="already_signed",
            seat_number=row["seat_number"],
            table_number=row["table_number"],
            lottery_code=code
        )

    # 未签到且正确
    if not REGISTRATION_OPEN:  # 规则 4：开关关闭
        raise HTTPException(status_code=403, detail="Registration closed")

    if preview == 1:  # 规则 3：预览（开关已开）
        return CheckInResponse(
            status="found",
            seat_number=row["seat_number"],
            table_number=row["table_number"],
            lottery_code=code
        )

    # 真正签到（开关已开）
    with pg_pool.connection() as conn:
        conn.execute(
            "UPDATE attendees SET is_signed = TRUE WHERE reg_code = %s",
            (code,)
        )
        conn.commit()
        if r:
            r.hset(f"reg:{code}", mapping={
                "seat": row["seat_number"],
                "table": row["table_number"],
                "signed": "1",
                "lottery_code": code
            })
            r.expire(f"reg:{code}", 3600)

    return CheckInResponse(
        status="found",
        seat_number=row["seat_number"],
        table_number=row["table_number"],
        lottery_code=code
    )

@app.get("/api/raffle/eligibility/{reg_code}")
def raffle_eligibility(
    reg_code: str,
    x_api_key: Optional[str] = Header(None),
):
    if not RAFFLE_SERVICE_API_KEY:
        raise HTTPException(status_code=503, detail="Raffle eligibility API is not configured")
    if not x_api_key or not hmac.compare_digest(x_api_key, RAFFLE_SERVICE_API_KEY):
        raise HTTPException(status_code=401, detail="Invalid API key")

    code = _check_reg_code(reg_code)
    with pg_pool.connection() as conn:
        row = conn.execute(
            "SELECT is_signed FROM attendees WHERE reg_code = %s",
            (code,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Registration code not found")
    return {"eligible": bool(row["is_signed"])}

# ==========================  管理员面板  ==========================
LANGUAGE_TOGGLE_SCRIPT = """
<script>
(() => {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'language-toggle';
  button.setAttribute('aria-label', 'Switch language');
  const host = document.querySelector('.page-header') ||
    document.querySelector('.pixel-title') || document.body;
  host.appendChild(button);

  const style = document.createElement('style');
  style.textContent = '.language-toggle{min-height:36px;padding:0 12px;border:1px solid rgba(243,210,142,.45);border-radius:999px;background:rgba(255,255,255,.06);color:#f3d28e;cursor:pointer;font-size:12px;font-weight:700}.page-header .language-toggle{margin-left:auto;white-space:nowrap}.pixel-title .language-toggle{float:right}';
  document.head.appendChild(style);

  function applyLanguage(language) {
    document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en';
    document.body.dataset.language = language;
    window.eventLanguage = language;
    document.querySelectorAll('[data-zh][data-en]').forEach((element) => {
      const attribute = element.dataset.i18nAttribute;
      if (attribute) element.setAttribute(attribute, element.dataset[language]);
      else element.textContent = element.dataset[language];
    });
    document.querySelectorAll('[data-bool]').forEach((element) => {
      element.textContent = language === 'zh'
        ? (element.dataset.bool === 'true' ? '是' : '否')
        : (element.dataset.bool === 'true' ? 'Yes' : 'No');
    });
    button.textContent = language === 'zh' ? 'EN' : '中文';
    button.setAttribute('aria-label', language === 'zh' ? 'Switch to English' : '切换到中文');
    document.title = document.body.dataset.title
      ? document.body.dataset.title.split('|')[language === 'zh' ? 0 : 1].trim()
      : document.title;
    window.dispatchEvent(new CustomEvent('event-language-change'));
  }

  window.confirmAction = (action) => {
    const confirmations = {
      zh: { delete: '确认删除这条记录吗？', truncate: '确认删除全部记录吗？', open: '要开放签到吗？', close: '要关闭签到吗？' },
      en: { delete: 'Delete this attendee?', truncate: 'Delete ALL attendee records?', open: 'Open check-in?', close: 'Close check-in?' }
    };
    return window.confirm(confirmations[window.eventLanguage][action]);
  };

  const savedLanguage = localStorage.getItem('annual-gala-language');
  let language = savedLanguage === 'en' ? 'en' : 'zh';
  button.addEventListener('click', () => {
    language = language === 'zh' ? 'en' : 'zh';
    localStorage.setItem('annual-gala-language', language);
    applyLanguage(language);
  });
  applyLanguage(language);
})();
</script>
"""

ADMIN_HTML = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>2027 羊年年会管理 | 2027 Year of the Goat Admin</title>
<style>
/* ====== 像素风基础 ====== */
*{
  box-sizing:border-box;
  image-rendering:pixelated;
  image-rendering:-moz-crisp-edges;
  image-rendering:crisp-edges;
  font-family:'Press Start 2P',SimSun,monospace;
  font-size:10px;
  color:#fde5a4;
}
body{
  margin:0;
  padding:20px;
  background:#6c9b2f;
  background-image:
    repeating-conic-gradient(#5a8228 0% 25%, #6c9b2f 0% 50%);
  background-size:32px 32px;
  box-shadow:inset 0 0 0 1px #4a6c20;
  min-height:100vh;
}
a{color:inherit;text-decoration:none;}

/* ====== 像素标题 & 状态灯 ====== */
.pixel-title{
  display:flex;
  align-items:center;
  gap:8px;
  font-size:50px;
  text-shadow:2px 2px 0 #5d2c0f;
  margin:0 0 20px;
}
/* 长方形像素状态条 */
.pixel-bar{
  display:inline-block;
  width:40px;          /* 长度 */
  height:20px;          /* 厚度 */
  margin-left:8px;
  border:2px solid #000;
  image-rendering:pixelated;
}
.pixel-bar.on {background:#3aff00;}
.pixel-bar.off{background:#ff3030;}


/* ====== 像素按钮 ====== */
.pixel-btn{
  display:inline-block;
  padding:6px 10px;
  margin:4px 4px 4px 0;
  background:#8b4513;
  border:4px solid #5d2c0f;
  box-shadow:0 0 0 2px #3e1e0a,2px 2px 0 #3e1e0a;
  cursor:pointer;
  transition:none;
}
.pixel-btn:hover{background:#6b8e23;}
.pixel-btn:active{transform:translate(2px,2px);box-shadow:none;}
.pixel-btn.danger{background:#b22222;}
.pixel-btn.danger:hover{background:#8b1a1a;}

/* ====== 像素卡片 ====== */
.pixel-card{
  background:#8b4513;
  border:6px solid #5d2c0f;
  box-shadow:0 0 0 2px #3e1e0a,4px 4px 8px rgba(0,0,0,.4);
  padding:12px;
  margin-bottom:16px;
}
.pixel-card h2{margin:0 0 8px;font-size:20px;text-shadow:1px 1px 0 #5d2c0f;}

/* ====== 表单元素 ====== */
.pixel-input{
  width:100%;
  padding:4px 6px;
  margin:4px 0;
  border:2px solid #5d2c0f;
  background:#fde5a4;
  color:#3e1e0a;
  font-size:10px;
}
.seat-map-header{
  display:flex;
  justify-content:space-between;
  align-items:center;
  flex-wrap:wrap;
  gap:8px;
}
.seat-summary{line-height:2;color:#fde5a4;}
.seat-legend{display:flex;gap:14px;flex-wrap:wrap;margin:10px 0;}
.legend-item{display:flex;align-items:center;gap:6px;}
.legend-dot{width:12px;height:12px;border:2px solid #3e1e0a;display:inline-block;}
.legend-dot.available{background:#9acd32;}
.legend-dot.occupied{background:#ff6b5f;}
.table-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;}
.table-card{background:#6b3512;border:3px solid #5d2c0f;padding:10px;}
.table-name{font-size:13px;margin:0 0 10px;}
.seat-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(58px,1fr));gap:7px;}
.seat-cell{
  min-height:48px;
  display:flex;
  flex-direction:column;
  align-items:center;
  justify-content:center;
  gap:5px;
  padding:5px 3px;
  border:2px solid #3e1e0a;
  text-align:center;
  font-size:8px;
}
.seat-cell.available{background:#9acd32;color:#20320e;}
.seat-cell.available *{color:#20320e;}
.seat-cell.occupied{background:#ff6b5f;color:#3e1e0a;}
.seat-cell.occupied *{color:#3e1e0a;}
.seat-state{font-size:7px;}
.seat-error{color:#ffd1cb;margin:8px 0 0;}
</style>
<style>
*{box-sizing:border-box;font-family:Inter,"Segoe UI","Microsoft YaHei",sans-serif;font-size:inherit;image-rendering:auto;color:#f8f1ed;}
body{
  display:grid;
  grid-template-columns:repeat(2,minmax(0,1fr));
  align-content:start;
  gap:16px;
  max-width:1440px;
  margin:0 auto;
  padding:36px clamp(18px,4vw,56px);
  min-height:100vh;
  font-size:14px;
  line-height:1.55;
  background:radial-gradient(ellipse at 85% 0%,rgba(119,49,56,.3),transparent 38%),#170e12;
}
a{color:#f3d28e;text-decoration:none;}
a:hover{color:#ffe7b5;}
.pixel-title{
  display:block;
  grid-column:1/-1;
  margin:0 0 6px;
  color:#fff9f4;
  font-size:clamp(26px,4vw,36px);
  font-weight:750;
  letter-spacing:-.04em;
  text-shadow:none;
}
.pixel-title:after{
  display:block;
  margin-top:8px;
  color:#baaaad;
  content:"2027 YEAR OF THE GOAT · ANNUAL CELEBRATION";
  font-size:11px;
  font-weight:500;
  letter-spacing:.12em;
}
.pixel-bar{width:9px;height:9px;margin-left:8px;border:0;border-radius:50%;vertical-align:middle;}
.pixel-bar.on{background:#6fda9c;box-shadow:0 0 0 4px rgba(111,218,156,.12);}
.pixel-bar.off{background:#fa7770;box-shadow:0 0 0 4px rgba(250,119,112,.12);}
.pixel-btn{
  display:inline-flex;
  align-items:center;
  justify-content:center;
  min-height:38px;
  padding:0 14px;
  margin:5px 8px 3px 0;
  border:1px solid rgba(246,211,154,.35);
  border-radius:10px;
  background:linear-gradient(135deg,#f3d28e,#d7a85d);
  box-shadow:none;
  color:#2d1c19;
  cursor:pointer;
  font-size:12px;
  font-weight:700;
  transition:transform .16s ease,filter .16s ease;
}
.pixel-btn:hover{background:linear-gradient(135deg,#ffe5ad,#e7bd77);filter:brightness(1.03);transform:translateY(-1px);}
.pixel-btn:active{transform:translateY(0);box-shadow:none;}
.pixel-btn.danger{border-color:rgba(255,132,126,.3);background:#8d3e43;color:#fff4f1;}
.pixel-btn.danger:hover{background:#a94e53;}
.pixel-card{
  min-width:0;
  margin:0;
  padding:22px;
  border:1px solid rgba(255,247,239,.1);
  border-radius:17px;
  background:linear-gradient(145deg,rgba(52,34,40,.94),rgba(38,25,30,.94));
  box-shadow:0 16px 40px rgba(0,0,0,.14),inset 0 1px rgba(255,255,255,.035);
}
.pixel-card h2{
  margin:0 0 15px;
  color:#fff7f0;
  font-size:16px;
  font-weight:700;
  letter-spacing:-.01em;
  text-shadow:none;
}
.pixel-card.seatmap-card{grid-column:1/-1;}
.pixel-input{
  width:100%;
  min-height:42px;
  padding:10px 12px;
  margin:5px 0;
  border:1px solid rgba(255,255,255,.13);
  border-radius:9px;
  outline:none;
  background:rgba(13,8,10,.3);
  color:#fff7f0;
  font-size:13px;
}
.pixel-input:focus{border-color:rgba(243,210,142,.7);box-shadow:0 0 0 3px rgba(243,210,142,.1);}
input[type="file"]{padding:8px;}
form{margin:0;}
.seat-map-header h2{margin-bottom:4px;}
.seat-summary{line-height:1.8;color:#d4c6c7;font-size:12px;}
.seat-legend{display:flex;gap:14px;flex-wrap:wrap;margin:10px 0;}
.legend-item{display:flex;align-items:center;gap:6px;color:#d4c6c7;font-size:11px;}
.legend-dot{width:12px;height:12px;border:0;border-radius:50%;display:inline-block;}
.legend-dot.available{background:#81d49a;}
.legend-dot.occupied{background:#fa9287;}
.table-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;}
.table-card{background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.09);border-radius:12px;padding:13px;}
.table-name{font-size:13px;margin:0 0 10px;color:#fff7f0;}
.seat-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(58px,1fr));gap:7px;}
.seat-cell{
  min-height:52px;
  display:flex;
  flex-direction:column;
  align-items:center;
  justify-content:center;
  gap:5px;
  padding:6px 3px;
  border:1px solid rgba(255,255,255,.12);
  border-radius:8px;
  text-align:center;
  font-size:8px;
}
.seat-cell.available{background:rgba(105,185,131,.17);color:#b6edc4;}
.seat-cell.available *{color:#b6edc4;}
.seat-cell.occupied{background:rgba(238,119,111,.18);color:#ffc1b8;}
.seat-cell.occupied *{color:#ffc1b8;}
.seat-state{font-size:7px;}
.seat-error{color:#ffaaa3;margin:8px 0 0;font-size:12px;}
@media(max-width:720px){
  body{grid-template-columns:minmax(0,1fr);padding:24px 16px;}
  .pixel-title,.pixel-card.seatmap-card{grid-column:1;}
  .pixel-card{padding:18px;}
}
</style>
</head>
<body>

<!-- 像素标题 + 状态灯 -->
<div class="pixel-title">
  <span data-zh="年会管理工作台" data-en="Gala Admin Console">年会管理工作台</span>
</div>

<!-- 1. 全局开关 -->
<div class="pixel-card">
  <h2><span data-zh="签到控制" data-en="Check-in control">签到控制</span>
    <!-- 长方形状态条 -->
    <span class="pixel-bar {{ LIGHT_CLASS }}"></span>
  </h2>

  <form action="/admin/open" method="post" onsubmit="return confirmAction('open')">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn" data-zh="开放签到" data-en="Open check-in">开放签到</button>
  </form>
  <form action="/admin/close" method="post" onsubmit="return confirmAction('close')">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn danger" data-zh="关闭签到" data-en="Close check-in">关闭签到</button>
  </form>
</div>

<!-- 座位实时状态 -->
<div class="pixel-card seatmap-card">
  <div class="seat-map-header">
    <h2 data-zh="实时座位状态" data-en="Live seating map">实时座位状态</h2>
    <button class="pixel-btn" id="refresh-seats" type="button" data-zh="立即刷新" data-en="Refresh now">立即刷新</button>
  </div>
  <div class="seat-summary" id="seat-summary" aria-live="polite" data-zh="正在加载座位状态..." data-en="Loading seat status...">正在加载座位状态...</div>
  <div class="seat-legend" aria-label="座位状态图例">
    <span class="legend-item"><i class="legend-dot available"></i><span data-zh="待签到 / 未占用" data-en="Not checked in / Available">待签到 / 未占用</span></span>
    <span class="legend-item"><i class="legend-dot occupied"></i><span data-zh="已签到 / 已占用" data-en="Checked in / Occupied">已签到 / 已占用</span></span>
  </div>
  <div class="table-grid" id="table-grid"></div>
  <p class="seat-error" id="seat-error" role="status"></p>
</div>

<!-- 2. 批量查询 -->
<div class="pixel-card">
  <h2 data-zh="批量查询" data-en="Attendee queries">批量查询</h2>
  <form action="/admin/query_all" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn" data-zh="查询所有人员" data-en="All attendees">全表查询</button>
  </form>
  <form action="/admin/query_remaining" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn" data-zh="查询未签到人员" data-en="Not checked in">查询剩余</button>
  </form>
  <h2 data-zh="高级查询" data-en="Advanced queries">高级查询</h2>
  <form action="/admin/v2/query_all" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn" data-zh="高级查询 · 全部人员" data-en="Advanced · All attendees">全表高级查询</button>
  </form>
  <form action="/admin/v2/winners" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn" data-zh="高级查询 · 中奖名单" data-en="Advanced · Winners">中奖名单高级查询</button>
  </form>
</div>

<!-- 3. 单查 -->
<div class="pixel-card">
  <h2 data-zh="单人查询" data-en="Find an attendee"> 单独查询 </h2>
  <form action="/admin/query" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <input class="pixel-input" type="number" name="lottery_code" placeholder="Lottery Code" data-zh="抽奖码" data-en="Lottery code" data-i18n-attribute="placeholder" required>
    <button class="pixel-btn" data-zh="查询" data-en="Search">Query</button>
  </form>
</div>

<!-- 中奖名单 -->
<div class="pixel-card">
  <h2 data-zh="中奖名单" data-en="Winners">查看中奖名单</h2>
  <form action="/admin/winners" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn" type="submit" data-zh="查看中奖名单" data-en="View winners">查看中奖名单</button>
  </form>
</div>

<!-- 4. 添加用户 -->
<div class="pixel-card">
  <h2 data-zh="手动添加人员" data-en="Add attendee">手动添加用户</h2>
  <form action="/admin/add" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <input class="pixel-input" type="text" name="reg_code" placeholder="6-digit Reg Code" data-zh="6 位注册码" data-en="6-digit registration code" data-i18n-attribute="placeholder" required>
    <input class="pixel-input" type="text" name="seat_number" placeholder="Seat Number" data-zh="座位号" data-en="Seat number" data-i18n-attribute="placeholder" required>
    <input class="pixel-input" type="text" name="table_number" placeholder="Table Number" data-zh="桌号" data-en="Table number" data-i18n-attribute="placeholder" required>
    <button class="pixel-btn" data-zh="添加人员" data-en="Add attendee">Add</button>
  </form>
</div>

<!-- 5. 修改用户 -->
<div class="pixel-card">
  <h2 data-zh="修改人员信息" data-en="Update attendee">手动修改用户</h2>
  <form action="/admin/update" method="post">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <input class="pixel-input" type="number" name="lottery_code" placeholder="Lottery Code" data-zh="抽奖码" data-en="Lottery code" data-i18n-attribute="placeholder" required>
    <input class="pixel-input" type="text" name="seat_number" placeholder="New Seat" data-zh="新座位号" data-en="New seat number" data-i18n-attribute="placeholder">
    <input class="pixel-input" type="text" name="table_number" placeholder="New Table" data-zh="新桌号" data-en="New table number" data-i18n-attribute="placeholder">
    <input class="pixel-input" type="number" name="is_signed" placeholder="Signed? 0/1" data-zh="已签到？0/1" data-en="Checked in? 0/1" data-i18n-attribute="placeholder" min="0" max="1">
    <button class="pixel-btn" data-zh="保存修改" data-en="Save changes">Update</button>
  </form>
</div>

<!-- 6. 删除用户 -->
<div class="pixel-card">
  <h2 data-zh="删除人员" data-en="Delete attendee">删除用户</h2>
  <form action="/admin/delete" method="post" onsubmit="return confirmAction('delete')">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <input class="pixel-input" type="number" name="lottery_code" placeholder="Lottery Code" data-zh="抽奖码" data-en="Lottery code" data-i18n-attribute="placeholder" required>
    <button class="pixel-btn danger" data-zh="删除" data-en="Delete">Delete</button>
  </form>
</div>

<!-- 7. 危险操作 -->
<div class="pixel-card">
  <h2 data-zh="危险操作" data-en="Danger zone">Danger Zone</h2>
  <form action="/admin/truncate" method="post" onsubmit="return confirmAction('truncate')">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <button class="pixel-btn danger" data-zh="删除全部数据" data-en="Delete all data">Delete All</button>
  </form>
</div>

<!-- 8. CSV 上传 -->
<div class="pixel-card">
  <h2 data-zh="批量上传人员" data-en="Bulk upload attendees">批量上传用户</h2>
  <form action="/admin/upload_csv" method="post" enctype="multipart/form-data">
    <input type="hidden" name="password" value="{{ ADMIN_PASSWORD }}">
    <input class="pixel-input" type="file" name="file" accept=".csv" required>
    <button class="pixel-btn" data-zh="上传 CSV" data-en="Upload CSV">Upload</button>
  </form>
  <p style="margin:4px 0 0;font-size:8px;">CSV: reg_code,seat_number,table_number</p>
</div>

<script>
(() => {
  const password = new URLSearchParams(window.location.search).get('password') || '';
  const grid = document.getElementById('table-grid');
  const summary = document.getElementById('seat-summary');
  const error = document.getElementById('seat-error');
  const refreshButton = document.getElementById('refresh-seats');

  function renderSeatMap(seats) {
    const isEnglish = window.eventLanguage === 'en';
    const tables = new Map();
    seats.forEach((seat) => {
      const tableNumber = String(seat.table_number || (isEnglish ? 'Unassigned' : '未分桌'));
      if (!tables.has(tableNumber)) tables.set(tableNumber, []);
      tables.get(tableNumber).push(seat);
    });

    grid.replaceChildren();
    const sortedTables = Array.from(tables.entries()).sort(([a], [b]) =>
      a.localeCompare(b, undefined, { numeric: true })
    );
    sortedTables.forEach(([tableNumber, tableSeats]) => {
      const card = document.createElement('section');
      card.className = 'table-card';
      const heading = document.createElement('h3');
      heading.className = 'table-name';
      heading.textContent = (isEnglish ? 'Table ' : '桌号 ') + tableNumber;
      const seatGrid = document.createElement('div');
      seatGrid.className = 'seat-grid';
      tableSeats.forEach((seat) => {
        const occupied = Boolean(seat.is_signed);
        const cell = document.createElement('div');
        cell.className = 'seat-cell ' + (occupied ? 'occupied' : 'available');
        const number = document.createElement('strong');
        number.textContent = (isEnglish ? 'Seat ' : '座位 ') + seat.seat_number;
        const state = document.createElement('span');
        state.className = 'seat-state';
        state.textContent = occupied
          ? (isEnglish ? 'Occupied' : '已占用')
          : (isEnglish ? 'Available' : '待签到');
        cell.append(number, state);
        seatGrid.appendChild(cell);
      });
      card.append(heading, seatGrid);
      grid.appendChild(card);
    });

    const occupied = seats.filter((seat) => seat.is_signed).length;
    summary.textContent = isEnglish
      ? seats.length + ' seats assigned · ' + occupied + ' occupied · ' +
        (seats.length - occupied) + ' available · Refreshes every 5 seconds'
      : '已分配 ' + seats.length + ' 个座位 · 已占用 ' + occupied +
        ' · 待签到 ' + (seats.length - occupied) + ' · 每 5 秒自动更新';
  }

  async function refreshSeats() {
    refreshButton.disabled = true;
    error.textContent = '';
    try {
      const response = await fetch('/admin/seating?password=' + encodeURIComponent(password));
      if (!response.ok) throw new Error(window.eventLanguage === 'en'
        ? 'Unable to load seats (HTTP ' + response.status + ')'
        : '获取座位状态失败（HTTP ' + response.status + '）');
      const data = await response.json();
      renderSeatMap(data.seats);
    } catch (err) {
      error.textContent = err.message || (window.eventLanguage === 'en'
        ? 'Unable to load seats. Please try again.'
        : '获取座位状态失败，请稍后重试。');
    } finally {
      refreshButton.disabled = false;
    }
  }

  refreshButton.addEventListener('click', refreshSeats);
  window.addEventListener('event-language-change', refreshSeats);
  refreshSeats();
  window.setInterval(refreshSeats, 5000);
})();
</script>

</body>
</html>
"""

@app.get("/admin", response_class=HTMLResponse)
def admin_page(password: str = ""):
    if not _is_admin_password(password):
        return HTMLResponse("<h1>Access Denied</h1>", status_code=403)
    # 决定颜色
    light_class = "open" if REGISTRATION_OPEN else "closed"
    html = ADMIN_HTML.replace("{{ LIGHT_CLASS }}", "on" if REGISTRATION_OPEN else "off")
    html = _render_admin_html(html)
    html = html.replace("</body>", LANGUAGE_TOGGLE_SCRIPT + "</body>")
    # html = ADMIN_HTML.replace("{{ LIGHT_CLASS }}", light_class)
    return HTMLResponse(html)


@app.get("/admin/seating")
def admin_seating(password: str = Query(...)):
    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")
    with pg_pool.connection() as conn:
        rows = conn.execute(
            "SELECT table_number, seat_number, is_signed FROM attendees "
            "WHERE seat_number IS NOT NULL AND LOWER(TRIM(seat_number)) <> 'ffff' "
            "ORDER BY table_number, seat_number"
        ).fetchall()
    return {
        "seats": [
            {
                "table_number": row["table_number"],
                "seat_number": row["seat_number"],
                "is_signed": bool(row["is_signed"]),
            }
            for row in rows
        ]
    }


# ==========================  管理员接口  ==========================
@app.post("/admin/query_all", response_class=HTMLResponse)
def admin_query_all(password: str = Form(...)):
    if not _is_admin_password(password):
        return HTMLResponse("<h1>Access Denied</h1>", status_code=403)
    with pg_pool.connection() as conn:
        rows = conn.execute(
            "SELECT lottery_code, reg_code, seat_number, table_number, is_signed, result, special_claim_status "
            "FROM attendees ORDER BY lottery_code"
        ).fetchall()
    return _render_table(rows, "全部人员")


@app.post("/admin/query_remaining", response_class=HTMLResponse)
def admin_query_remaining(password: str = Form(...)):
    if not _is_admin_password(password):
        return HTMLResponse("<h1>Access Denied</h1>", status_code=403)
    with pg_pool.connection() as conn:
        rows = conn.execute(
            "SELECT lottery_code, reg_code, seat_number, table_number, is_signed, result, special_claim_status  "
            "FROM attendees WHERE is_signed = FALSE ORDER BY lottery_code"
        ).fetchall()
    return _render_table(rows, "剩余未签到人员")


@app.post("/admin/query", response_class=HTMLResponse)
def admin_query(password: str = Form(...), lottery_code: int = Form(...)):
    if not _is_admin_password(password):
        return HTMLResponse("<h1>Access Denied</h1>", status_code=403)
    with pg_pool.connection() as conn:
        row = conn.execute(
            "SELECT lottery_code, reg_code, seat_number, table_number, is_signed, result, special_claim_status "
            "FROM attendees WHERE lottery_code = %s",
            (lottery_code,)
        ).fetchone()
    if not row:
        return _render_table([], "未找到该抽奖码")
    return _render_table([row], "单查结果")


def _render_table(rows, title: str) -> str:
    title_en = {
        "全部人员": "All attendees",
        "剩余未签到人员": "Not checked in",
        "未找到该抽奖码": "Lottery code not found",
        "单查结果": "Attendee details",
    }.get(title, title)
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>{title}</title>
        <style>
            *{{box-sizing:border-box;}}
            body{{margin:0;padding:32px clamp(16px,4vw,48px);background:#170e12;color:#f8f1ed;font-family:Inter,"Segoe UI","Microsoft YaHei",sans-serif;}}
            .page-shell{{max-width:1440px;margin:0 auto;}}
            .page-header{{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:24px;}}
            .eyebrow{{margin:0 0 8px;color:#d9b66f;font-size:10px;letter-spacing:.16em;text-transform:uppercase;}}
            h1{{margin:0;color:#fff9f4;font-size:clamp(24px,4vw,34px);}}
            .back-link{{display:inline-flex;align-items:center;min-height:40px;padding:0 14px;border:1px solid rgba(243,210,142,.35);border-radius:10px;color:#f3d28e;text-decoration:none;}}
            .table-shell{{overflow-x:auto;border:1px solid rgba(255,247,239,.1);border-radius:14px;background:#281a20;}}
            table{{width:100%;min-width:760px;border-collapse:collapse;text-align:left;}}
            th,td{{padding:13px 15px;border-bottom:1px solid rgba(255,255,255,.08);white-space:nowrap;}}
            th{{background:#38252c;color:#f3d28e;font-size:12px;font-weight:650;}}
            td{{color:#e5dadd;font-size:13px;}}
            tr:last-child td{{border-bottom:0;}}
            tbody tr:hover{{background:rgba(255,255,255,.035);}}
            .empty-state{{padding:28px;border:1px solid rgba(255,255,255,.1);border-radius:14px;background:#281a20;color:#d5c6c8;}}
            @media(max-width:600px){{.page-header{{align-items:flex-start;flex-direction:column;}}}}
        </style>
    </head>
    <body data-title="{title}|{title_en}">
      <main class="page-shell">
        <header class="page-header">
          <div><p class="eyebrow">2027 YEAR OF THE GOAT · ADMIN</p><h1 data-zh="{title}" data-en="{title_en}">{title}</h1></div>
          <a class="back-link" data-zh="返回管理工作台" data-en="Back to admin console" href="/admin?password={{ ADMIN_URL_PASSWORD }}">返回管理工作台</a>
        </header>
        <div class="table-shell"><table>
            <thead>
            <tr>
                <th data-zh="抽奖码" data-en="Lottery code">抽奖码</th>
                <th data-zh="注册码" data-en="Registration code">注册码</th>
                <th data-zh="桌号" data-en="Table">桌号</th>
                <th data-zh="座位号" data-en="Seat">座位号</th>
                <th data-zh="已签到" data-en="Checked in">已签到</th>
                <th data-zh="中奖结果" data-en="Prize result">中奖结果</th>
                <th data-zh="特殊奖项领取状态" data-en="Special prize claimed">特殊奖项领取状态</th>
            </tr>
            </thead>
            <tbody>
    """
    if not rows:
        html += '<tr><td class="empty-state" colspan="7" data-zh="没有找到匹配的记录" data-en="No matching records found">没有找到匹配的记录</td></tr>'
    for r in rows:
        html += f"""
            <tr>
                <td>{r['lottery_code']}</td>
                <td>{r['reg_code']}</td>
                <td>{r['table_number']}</td>
                <td>{r['seat_number'] or ''}</td>
                <td data-bool="{'true' if r['is_signed'] else 'false'}">{'是' if r['is_signed'] else '否'}</td>
                <td>{r['result'] or ''}</td>
                <td data-bool="{'true' if r.get('special_claim_status') else 'false'}">{'是' if r.get('special_claim_status') else '否'}</td>
            </tr>
        """
    html += "</tbody></table></div></main></body></html>"
    return HTMLResponse(_render_admin_html(html).replace("</body>", LANGUAGE_TOGGLE_SCRIPT + "</body>"))

@app.post("/admin/winners", response_class=HTMLResponse)
def admin_winners(password: str = Form(...)):
    if not _is_admin_password(password):
        return HTMLResponse("<h1>Access Denied</h1>", status_code=403)

    with pg_pool.connection() as conn:
        rows = conn.execute(
            "SELECT lottery_code, reg_code, seat_number, table_number, is_signed, result, special_claim_status "
            "FROM attendees WHERE result IS NOT NULL ORDER BY lottery_code"
        ).fetchall()

    if not rows:
        html = ("""
        <!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>中奖名单</title><style>
        *{box-sizing:border-box}body{margin:0;padding:32px clamp(16px,4vw,48px);background:#170e12;color:#f8f1ed;font-family:Inter,"Segoe UI","Microsoft YaHei",sans-serif}
        main{max-width:1000px;margin:0 auto}.eyebrow{color:#d9b66f;font-size:10px;letter-spacing:.16em}
        h1{color:#fff9f4;font-size:32px}.empty{padding:24px;border:1px solid rgba(255,255,255,.1);border-radius:14px;background:#281a20;color:#d5c6c8}
        a{display:inline-flex;min-height:40px;align-items:center;margin-top:18px;padding:0 14px;border:1px solid rgba(243,210,142,.35);border-radius:10px;color:#f3d28e;text-decoration:none}
        </style></head><body data-title="中奖名单|Winners"><main><p class="eyebrow">2027 YEAR OF THE GOAT · ADMIN</p>
        <h1 data-zh="中奖名单" data-en="Winners">中奖名单</h1><p class="empty" data-zh="暂时没有中奖记录。" data-en="There are no winners yet.">暂时没有中奖记录。</p>
        <a data-zh="返回管理工作台" data-en="Back to admin console" href="/admin?password={{ ADMIN_URL_PASSWORD }}">返回管理工作台</a></main>""" +
        LANGUAGE_TOGGLE_SCRIPT + "</body></html>")
        return HTMLResponse(_render_admin_html(html))

    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>中奖名单</title>
        <style>
            *{box-sizing:border-box}
            body{margin:0;padding:32px clamp(16px,4vw,48px);background:#170e12;color:#f8f1ed;font-family:Inter,"Segoe UI","Microsoft YaHei",sans-serif}
            main{max-width:1440px;margin:0 auto}
            .page-header{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:24px}
            .eyebrow{margin:0 0 8px;color:#d9b66f;font-size:10px;letter-spacing:.16em}
            h1{margin:0;color:#fff9f4;font-size:clamp(24px,4vw,34px)}
            .back-link{display:inline-flex;align-items:center;min-height:40px;padding:0 14px;border:1px solid rgba(243,210,142,.35);border-radius:10px;color:#f3d28e;text-decoration:none}
            .table-shell{overflow-x:auto;border:1px solid rgba(255,247,239,.1);border-radius:14px;background:#281a20}
            table{width:100%;min-width:700px;border-collapse:collapse;text-align:left}
            th,td{padding:13px 15px;border-bottom:1px solid rgba(255,255,255,.08);white-space:nowrap}
            th{background:#38252c;color:#f3d28e;font-size:12px;font-weight:650}
            td{color:#e5dadd;font-size:13px}
            tr:last-child td{border-bottom:0}
            tbody tr:hover{background:rgba(255,255,255,.035)}
            @media(max-width:600px){.page-header{align-items:flex-start;flex-direction:column}}
        </style>
    </head>
    <body data-title="中奖名单|Winners">
      <main>
        <header class="page-header">
          <div><p class="eyebrow">2027 YEAR OF THE GOAT · ADMIN</p><h1 data-zh="中奖名单" data-en="Winners">中奖名单</h1></div>
          <a class="back-link" data-zh="返回管理工作台" data-en="Back to admin console" href="/admin?password={{ ADMIN_URL_PASSWORD }}">返回管理工作台</a>
        </header>
        <div class="table-shell"><table>
            <thead>
            <tr>
                <th data-zh="抽奖码" data-en="Lottery code">抽奖码</th>
                <th data-zh="注册码" data-en="Registration code">注册码</th>
                <th data-zh="桌号" data-en="Table">桌号</th>
                <th data-zh="已签到" data-en="Checked in">已签到</th>
                <th data-zh="中奖结果" data-en="Prize result">中奖结果</th>
                <th data-zh="特殊奖项领取状态" data-en="Special prize claimed">特殊奖项领取状态</th>
            </tr>
            </thead>
            <tbody>
    """
    for r in rows:
        html += f"""
            <tr>
                <td>{r['lottery_code']}</td>
                <td>{r['reg_code']}</td>
                <td>{r['table_number'] or ''}</td>
                <td data-bool="{'true' if r['is_signed'] else 'false'}">{'是' if r['is_signed'] else '否'}</td>
                <td>{r['result'] or ''}</td>
                <td data-bool="{'true' if r.get('special_claim_status') else 'false'}">{'是' if r.get('special_claim_status') else '否'}</td>
            </tr>
        """
    html += "</tbody></table></div></main></body></html>"
    return HTMLResponse(_render_admin_html(html).replace("</body>", LANGUAGE_TOGGLE_SCRIPT + "</body>"))


@app.post("/admin/add")
def admin_add(password: str = Form(...),
              reg_code: str = Form(...),
              seat_number: str = Form(...),
              table_number: str = Form(...)):
    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")
    rcode = _check_reg_code(reg_code)
    with pg_pool.connection() as conn:
        cur = conn.execute(
            "INSERT INTO attendees (reg_code, seat_number, table_number, is_signed) "
            "VALUES (%s, %s, %s, FALSE) RETURNING lottery_code",
            (rcode, seat_number, table_number)
        )
        new_id = cur.fetchone()["lottery_code"]
        conn.commit()
    return {"message": "Added", "lottery_code": new_id}


@app.post("/admin/update")
def admin_update(
    password: str = Form(...),
    lottery_code: int = Form(...),
    seat_number: str = Form(""),
    table_number: str = Form(""),
    is_signed: int = Form(None),  # 先按整数接
    result: str = Form(""),
    special_claim_status: bool = Form(None)
):

    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")

    updates, params = [], []
    if seat_number:
        updates.append("seat_number = %s")
        params.append(seat_number)
    if table_number:
        updates.append("table_number = %s")
        params.append(table_number)
    if is_signed is not None:
        updates.append("is_signed = %s")
        # 关键：转布尔
        params.append(bool(is_signed))
    if result.strip():
        updates.append("result = %s")
        params.append(result.strip())
    if special_claim_status is not None:
        updates.append("special_claim_status = %s")
        params.append(bool(special_claim_status))

    if not updates:
        return {"message": "No updates"}

    params.append(lottery_code)
    with pg_pool.connection() as conn:
        conn.execute(
            f"UPDATE attendees SET {', '.join(updates)} WHERE lottery_code = %s",
            params
        )
        conn.commit()
    return {"message": "Updated"}


@app.post("/admin/delete")
def admin_delete(password: str = Form(...), lottery_code: int = Form(...)):
    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")

    with pg_pool.connection() as conn:
        # 先拿到 reg_code，方便清缓存
        row = conn.execute(
            "SELECT reg_code FROM attendees WHERE lottery_code = %s",
            (lottery_code,)
        ).fetchone()
        if not row:
            return {"message": "Lottery code not found"}

        reg_code = row["reg_code"]

        # 真正删除
        conn.execute("DELETE FROM attendees WHERE lottery_code = %s", (lottery_code,))
        conn.commit()

    # 清缓存
    if r:
        r.delete(f"reg:{reg_code}")

    return {"message": "Deleted"}

@app.post("/admin/upload_csv")
def admin_upload_csv(password: str = Form(...), file: UploadFile = File(...)):
    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files allowed")
    content = file.file.read().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    inserted = updated = 0
    with pg_pool.connection() as conn:
        for row in reader:
            rco = row.get("reg_code", "").strip()
            if not rco:
                continue
            rcode = _check_reg_code(rco)
            data = {}
            for k, v in row.items():
                if k in ("reg_code", "verify_hash_code", "general_award", "claim_status"):
                    continue
                if k in ("is_signed", "special_claim_status"):
                    data[k] = v.strip().lower() in ("true", "1", "yes")
                else:
                    data[k] = v.strip() if v else None
            existing = conn.execute(
                "SELECT 1 FROM attendees WHERE reg_code = %s", (rcode,)
            ).fetchone()
            if existing:
                if data:
                    set_parts = [f"{k} = %s" for k in data.keys()]
                    values = list(data.values()) + [rcode]
                    conn.execute(
                        f"UPDATE attendees SET {', '.join(set_parts)} WHERE reg_code = %s",
                        values
                    )
                updated += 1
            else:
                cols = ["reg_code"] + list(data.keys())
                placeholders = ", ".join(["%s"] * len(cols))
                values = [rcode] + list(data.values())
                conn.execute(
                    f"INSERT INTO attendees ({', '.join(cols)}) VALUES ({placeholders})",
                    values
                )
                inserted += 1
        conn.commit()
    return {"message": f"Processed: {inserted} inserted, {updated} updated"}


# ---------- 开关注册 & 清空 ----------
@app.post("/admin/open")
def open_registration(password: str = Form(...)):
    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")
    global REGISTRATION_OPEN
    REGISTRATION_OPEN = True
    return RedirectResponse(url=f"/admin?password={quote(ADMIN_PASSWORD, safe='')}", status_code=302)


@app.post("/admin/close")
def close_registration(password: str = Form(...)):
    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")
    global REGISTRATION_OPEN
    REGISTRATION_OPEN = False
    return RedirectResponse(url=f"/admin?password={quote(ADMIN_PASSWORD, safe='')}", status_code=302)


@app.post("/admin/truncate")
def truncate_all(password: str = Form(...)):
    if not _is_admin_password(password):
        raise HTTPException(status_code=403, detail="Access Denied")
    with pg_pool.connection() as conn:
        conn.execute("TRUNCATE TABLE attendees RESTART IDENTITY CASCADE")
        conn.commit()
    if r:
        for key in r.scan_iter("reg:*"):
            r.delete(key)
    return {"message": "All attendees deleted"}

@app.get("/api/status")
def reg_status():
    return {"registration_open": REGISTRATION_OPEN}

# ---------- 工具 ----------
def _check_reg_code(r: str) -> str:
    r = r.strip()
    if not r.isdigit() or len(r) != 6:
        raise HTTPException(status_code=400, detail="reg_code must be 6 digits")
    return r

# ---------- 抽奖结果 ----------
def _classify_award_result(result: object) -> tuple[str, Optional[str]]:
    if result is None or (isinstance(result, str) and not result.strip()):
        return "pending", None
    if isinstance(result, bool):
        return ("won" if result else "not_won"), None

    result_text = str(result).strip()
    if result_text.lower() in {"false", "0", "no"}:
        return "not_won", None
    if result_text.lower() in {"true", "1", "yes"}:
        return "won", None
    return "won", result_text


@app.post("/api/award/result")
def award_result(req: CheckInRequest):
    code = _check_reg_code(req.reg_code)
    with pg_pool.connection() as conn:
        row = conn.execute(
            "SELECT result, is_signed, special_claim_status "
            "FROM attendees WHERE reg_code = %s",
            (code,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Registration code not found")
    if not row["is_signed"]:
        raise HTTPException(status_code=403, detail="Please check in before viewing lottery results")

    status, prize = _classify_award_result(row["result"])
    return {
        "status": status,
        "prize": prize,
        "winning_records": 1 if status == "won" else 0,
        "claimed": bool(row["special_claim_status"]),
    }


# ---------- 特殊领奖 ----------
@app.post("/api/award/special-claim")
def award_special_claim(req: CheckInRequest):
    """Mark a signed-in winner's prize as claimed."""
    code = _check_reg_code(req.reg_code)
    with pg_pool.connection() as conn:
        row = conn.execute(
            "SELECT is_signed, special_claim_status, result "
            "FROM attendees "
            "WHERE reg_code = %s "
            "FOR UPDATE",
            (code,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Registration code not found")
        if not row["is_signed"]:
            raise HTTPException(status_code=403, detail="Please check in before claiming a prize")
        status, _ = _classify_award_result(row["result"])
        if status != "won":
            raise HTTPException(status_code=409, detail="This registration code has no winning prize")
        if row["special_claim_status"]:
            raise HTTPException(status_code=409, detail="Prize already claimed")

        conn.execute(
            "UPDATE attendees SET special_claim_status = TRUE "
            "WHERE reg_code = %s",
            (code,)
        )
        conn.commit()
        return {"claimed": True}


# 新增独立接口文件尾部即可

# 1. 全表高级查询
@app.post("/admin/v2/query_all")
def admin_v2_query_all(
        password: str = Form(...),
        export: int = Query(0, alias="export"),
        lottery_code: Optional[str] = Form(""),
        reg_code: Optional[str] = Form(""),
        table_number: Optional[str] = Form(""),
        seat_number: Optional[str] = Form(""),
        is_signed: Optional[str] = Form(""),
        result: Optional[str] = Form(""),
        special_claim_status: Optional[str] = Form("")
):
    # 把局部变量打包成原 filters 字典
    filters = {
        "lottery_code": lottery_code,
        "reg_code": reg_code,
        "table_number": table_number,
        "seat_number": seat_number,
        "is_signed": is_signed,
        "result": result,
        "special_claim_status": special_claim_status
    }
    if not _is_admin_password(password):
        return HTMLResponse("<h1>Access Denied</h1>", status_code=403)

    where, params = _v2_build_filter(filters)
    sql = (f"SELECT lottery_code, reg_code, seat_number, table_number, is_signed, result, special_claim_status "
           f"FROM attendees {where} ORDER BY lottery_code")
    with pg_pool.connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    if export:
        return _v2_csv_response(rows, filename="filtered_attendees.csv")
    return _v2_render_datatable_front_filter(rows, "高级查询 (全列过滤)")


# 2. 中奖名单高级查询
@app.post("/admin/v2/winners")
def admin_v2_winners(
        password: str = Form(...),
        export: int = Query(0, alias="export"),
        lottery_code: Optional[str] = Form(""),
        reg_code: Optional[str] = Form(""),
        table_number: Optional[str] = Form(""),
        seat_number: Optional[str] = Form(""),
        is_signed: Optional[str] = Form(""),
        result: Optional[str] = Form(""),
        special_claim_status: Optional[str] = Form("")
):
    filters = {
        "lottery_code": lottery_code,
        "reg_code": reg_code,
        "table_number": table_number,
        "seat_number": seat_number,
        "is_signed": is_signed,
        "result": result,
        "special_claim_status": special_claim_status
    }
    filters["result"] = "__notnull"  # 强制只查中奖
    if not _is_admin_password(password):
        return HTMLResponse("<h1>Access Denied</h1>", status_code=403)

    where, params = _v2_build_filter(filters)
    sql = (f"SELECT lottery_code, reg_code, seat_number, table_number, is_signed, result, special_claim_status "
           f"FROM attendees {where} ORDER BY lottery_code")
    with pg_pool.connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    if export:
        return _v2_csv_response(rows, filename="filtered_winners.csv")
    return _v2_render_datatable_front_filter(rows, "中奖名单（过滤版）")


# 3. 过滤器构造（同之前，复制一份命名 _v2 避免冲突）
def _v2_build_filter(filters: Dict[str, str]):
    conds, params = [], []
    for col, val in filters.items():
        val = val.strip()
        if not val:
            continue
        if val == "__null":
            conds.append(f"{col} IS NULL")
        elif val == "__notnull":
            conds.append(f"{col} IS NOT NULL")
        else:
            if col in {"lottery_code", "is_signed", "special_claim_status"}:
                conds.append(f"{col} = %s")
                params.append(val)
            else:
                conds.append(f"{col} ILIKE %s")
                params.append(f"%{val}%")
    where = "WHERE " + " AND ".join(conds) if conds else ""
    return where, params


# 4. CSV 流式导出
def _v2_csv_response(rows, filename: str):
    buf = io.StringIO()
    # 1. 写 UTF-8 BOM
    buf.write('\ufeff')
    # 2. 写表头
    w = csv.writer(buf)
    w.writerow(["抽奖码", "注册码", "桌号", "座位号", "已签到", "中奖结果", "特殊奖领取"])
    # 3. 写数据
    for r in rows:
        w.writerow([
            r["lottery_code"], r["reg_code"],
            r["table_number"] or "", r["seat_number"] or "",
            "是" if r["is_signed"] else "否",
            r["result"] or "",
            "是" if r.get("special_claim_status") else "否"
        ])
    buf.seek(0)
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

def _v2_render_datatable_front_filter(rows, title: str):
    title_en = {
        "高级查询 (全列过滤)": "Advanced attendee search",
        "中奖名单（过滤版）": "Filtered winners",
    }.get(title, title)
    cols = [
        ("lottery_code", "抽奖码", "Lottery code"),
        ("reg_code", "注册码", "Registration code"),
        ("table_number", "桌号", "Table"),
        ("seat_number", "座位号", "Seat"),
        ("is_signed", "已签到", "Checked in"),
        ("result", "中奖结果", "Prize result"),
        ("special_claim_status", "特殊奖领取", "Special prize claimed")
    ]

    # 构造 <tbody> 一次性输出
    tbody = []
    for r in rows:
        row = []
        for col, _, _ in cols:
            v = r.get(col, "") or ""
            if col in {"is_signed", "special_claim_status"}:
                row.append(
                    f'<td data-bool="{"true" if v else "false"}">'
                    f'{"是" if v else "否"}</td>'
                )
            else:
                row.append(f"<td>{v}</td>")
        tbody.append("<tr>" + "".join(row) + "</tr>")

    thead = "".join(
        f'<th data-zh="{desc_zh}" data-en="{desc_en}">{desc_zh}</th>'
        for _, desc_zh, desc_en in cols
    )

    # 用 raw string 包裹 JS，避免 f-string 冲突
    js_code = r"""
    $(function(){
        let table = $('#dataTable').DataTable({
            dom: 'Bfrtip',
            buttons: [
                {
                    extend: 'csvHtml5',
                    text: 'Export to CSV',
                    className: 'pixel-btn',
                    exportOptions: { columns: ':visible' }
                }
            ],
            initComplete: function () {
                this.api().columns().every( function () {
                    let column = this;
                    let select = $('<select><option value=""></option></select>')
                        .appendTo( $(column.footer()).empty() )
                        .on( 'change', function () {
                            let val = $.fn.dataTable.util.escapeRegex($(this).val());
                            column.search( val ? '^'+val+'$' : '', true, false ).draw();
                        });
                    column.data().unique().sort().each( function ( d ) {
                        select.append( '<option value="'+d+'">'+d+'</option>' );
                    });
                    select.select2({
                        width: '100%',
                        placeholder: localStorage.getItem('annual-gala-language') === 'en' ? 'Filter' : '筛选',
                        allowClear: true
                    });
                });
            }
        });
    });
    """

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>{title}</title>
        <link rel="stylesheet" href="https://cdn.datatables.net/1.13.6/css/jquery.dataTables.min.css"/>
        <link rel="stylesheet" href="https://cdn.datatables.net/buttons/2.4.2/css/buttons.dataTables.min.css"/>
        <link href="https://cdn.jsdelivr.net/npm/select2@4.1.0-rc.0/dist/css/select2.min.css" rel="stylesheet"/>
        <style>
            *{{box-sizing:border-box;}}
            body{{margin:0;padding:32px clamp(16px,4vw,48px);background:#170e12;color:#f8f1ed;font-family:Inter,"Segoe UI","Microsoft YaHei",sans-serif;font-size:13px;}}
            .page-shell{{max-width:1440px;margin:0 auto;}}
            .page-header{{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:24px;}}
            .eyebrow{{margin:0 0 8px;color:#d9b66f;font-size:10px;letter-spacing:.16em;}}
            h1{{margin:0;color:#fff9f4;font-size:clamp(24px,4vw,34px);}}
            .back-link{{display:inline-flex;align-items:center;min-height:40px;padding:0 14px;border:1px solid rgba(243,210,142,.35);border-radius:10px;color:#f3d28e;text-decoration:none;}}
            .table-shell{{overflow-x:auto;border:1px solid rgba(255,247,239,.1);border-radius:14px;background:#281a20;}}
            table.dataTable{{width:100% !important;min-width:920px;margin:0 !important;border-collapse:collapse !important;color:#e5dadd !important;}}
            table.dataTable thead th{{border-bottom:1px solid rgba(255,255,255,.1) !important;background:#38252c;color:#f3d28e;}}
            table.dataTable tbody td{{border-top:1px solid rgba(255,255,255,.07) !important;color:#e5dadd;}}
            table.dataTable tbody tr,table.dataTable tbody tr.odd,table.dataTable tbody tr.even{{background:#281a20 !important;}}
            table.dataTable tbody tr:hover{{background:#38252c !important;}}
            .dataTables_wrapper,.dataTables_info,.dataTables_filter,.dataTables_length,.dataTables_paginate{{color:#d5c6c8 !important;}}
            .dataTables_wrapper{{padding:18px;}}
            .dataTables_filter input,.dataTables_length select, tfoot select{{min-height:34px;padding:5px 8px;border:1px solid rgba(255,255,255,.16);border-radius:7px;background:#1d1217;color:#fff7f0;}}
            .pixel-btn{{display:inline-flex;align-items:center;min-height:36px;padding:0 13px;border:1px solid rgba(246,211,154,.35);border-radius:9px;background:linear-gradient(135deg,#f3d28e,#d7a85d);color:#2d1c19;cursor:pointer;font-size:12px;font-weight:700;}}
            .dt-buttons{{margin-bottom:12px;}}
            tfoot th{{padding:7px !important;}}
            tfoot select{{width:100%;font-size:11px;}}
            @media(max-width:600px){{.page-header{{align-items:flex-start;flex-direction:column;}}.dataTables_wrapper{{padding:10px;}}}}
        </style>
    </head>
    <body data-title="{title}|{title_en}">
      <main class="page-shell">
        <header class="page-header">
          <div><p class="eyebrow">2027 YEAR OF THE GOAT · ADMIN</p><h1 data-zh="{title}" data-en="{title_en}">{title}</h1></div>
          <a class="back-link" data-zh="返回管理工作台" data-en="Back to admin console" href="/admin?password={{ ADMIN_URL_PASSWORD }}">返回管理工作台</a>
        </header>

        <div class="table-shell">
        <div class="dt-buttons"></div>
        <table id="dataTable" class="display" style="width:100%">
            <thead><tr>{thead}</tr></thead>
            <tbody>{"".join(tbody)}</tbody>
            <tfoot><tr>{"".join(f'<th></th>' for _ in cols)}</tr></tfoot>
        </table>
        </div></main>

        <script src="https://code.jquery.com/jquery-3.7.1.min.js"></script>
        <script src="https://cdn.datatables.net/1.13.6/js/jquery.dataTables.min.js"></script>
        <script src="https://cdn.datatables.net/buttons/2.4.2/js/dataTables.buttons.min.js"></script>
        <script src="https://cdn.datatables.net/buttons/2.4.2/js/buttons.html5.min.js"></script>
        <script src="https://cdn.jsdelivr.net/npm/select2@4.1.0-rc.0/dist/js/select2.min.js"></script>
        <script>{js_code}</script>
    </body>
    </html>
    """
    return HTMLResponse(_render_admin_html(html).replace("</body>", LANGUAGE_TOGGLE_SCRIPT + "</body>"))