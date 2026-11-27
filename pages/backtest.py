"""Бэктест · Дуэль моделей — верификация прогнозов минут и стартов FPL."""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.components.v1 import html as st_html

try:
    import plotly.graph_objects as go
    HAS_PLOTLY = True
except Exception:
    HAS_PLOTLY = False

st.set_page_config(page_title="Бэктест · FPL Intelligence", page_icon="📈", layout="wide")

try:
    from streamlit_autorefresh import st_autorefresh
    st_autorefresh(interval=15 * 60 * 1000, limit=None, key="bt_auto")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BT = DATA / "backtest"
SUMMARY = BT / "backtest_summary.json"

sys.path.insert(0, str(ROOT / "tools"))
try:
    import forecast_backtest as fb
except Exception:
    fb = None

REPO = "Lomzik-mog/fpl-intelligence"
TOKEN_FILE = ROOT / "github_token.txt"


def _git_blob_sha(p):
    import hashlib
    data = p.read_bytes()
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


@st.cache_data(ttl=600, show_spinner=False)
def sync_from_github():
    """Сама скачивает свежие отчёты из приватного репо (не чаще раза в 10 мин)."""
    import urllib.request
    import urllib.error
    if not TOKEN_FILE.exists():
        return "no_token"
    token = TOKEN_FILE.read_text(encoding="utf-8-sig").strip()
    if not token:
        return "no_token"
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "fpl-sync",
               "Accept": "application/vnd.github+json"}
    url = f"https://api.github.com/repos/{REPO}/contents/data/backtest?ref=main"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
            listing = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return "not_yet"
        if e.code == 401:
            return "bad_token"
        return f"error_{e.code}"
    except Exception:
        return "offline"
    if not isinstance(listing, list):
        return "error"
    BT.mkdir(parents=True, exist_ok=True)
    downloaded = 0
    raw_headers = dict(headers)
    raw_headers["Accept"] = "application/vnd.github.raw"
    for f in listing:
        if f.get("type") != "file":
            continue
        dest = BT / f["name"]
        if dest.exists() and _git_blob_sha(dest) == f.get("sha"):
            continue
        try:
            with urllib.request.urlopen(urllib.request.Request(f["url"], headers=raw_headers), timeout=60) as r:
                dest.write_bytes(r.read())
            downloaded += 1
        except Exception:
            return "download_error"
    return f"synced_{downloaded}"

OWN = "#34d399"; SQ = "#60a5fa"; AMBER = "#fbbf24"; RED = "#f87171"; ORCHID = "#e879f9"
POS_COLOR = {"GKP": AMBER, "DEF": SQ, "MID": OWN, "FWD": ORCHID}
POS_SYMBOL = {"GKP": "circle", "DEF": "diamond", "MID": "square", "FWD": "triangle-up"}

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Unbounded:wght@700;900&family=Manrope:wght@400;600;800&family=JetBrains+Mono:wght@500;700&display=swap');
*{scrollbar-width:thin;scrollbar-color:#6d28d9 #170d22;}
[data-testid="stAppViewContainer"]{background:radial-gradient(1100px 700px at 88% -12%,rgba(96,165,250,.12),transparent 60%),radial-gradient(900px 650px at -8% 108%,rgba(52,211,153,.08),transparent 55%),linear-gradient(180deg,#160a20 0%,#0f0716 100%);font-family:'Manrope','Segoe UI',system-ui,sans-serif;}
[data-testid="stHeader"]{background:transparent;}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#1d1029 0%,#130a1d 100%);border-right:1px solid rgba(167,139,250,.16);}
[data-testid="stSidebar"] label,[data-testid="stSidebar"] p{color:#cbb8dd !important;}
.block-container{padding-top:1.4rem;padding-bottom:3rem;max-width:1320px;}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track{background:#170d22}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#6d28d9,#3b0a45);border-radius:8px;border:2px solid #170d22}
::-webkit-scrollbar-thumb:hover{background:#8b5cf6}
.bt-anim{animation:btIn .5s cubic-bezier(.2,.7,.3,1) both}
@keyframes btIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.bt-hero{position:relative;overflow:hidden;display:flex;flex-wrap:wrap;gap:22px;align-items:center;justify-content:space-between;padding:26px 30px;border-radius:18px;border:1px solid rgba(167,139,250,.25);background:linear-gradient(115deg,rgba(63,0,72,.95) 0%,rgba(34,12,52,.96) 52%,rgba(12,20,44,.94) 100%);box-shadow:0 18px 50px -22px rgba(76,29,149,.55),inset 0 1px 0 rgba(255,255,255,.06);margin-bottom:18px;}
.bt-hero:before{content:"";position:absolute;inset:-40%;background:radial-gradient(420px 260px at 30% 40%,rgba(139,92,246,.18),transparent 60%),radial-gradient(380px 240px at 70% 60%,rgba(52,211,153,.10),transparent 60%);animation:btDrift 14s ease-in-out infinite alternate;pointer-events:none;}
@keyframes btDrift{from{transform:translate3d(-3%,-2%,0) rotate(-1deg)}to{transform:translate3d(3%,2%,0) rotate(1deg)}}
.bt-pitch{position:absolute;right:-36px;top:-28px;width:470px;opacity:.9;pointer-events:none;}
.bt-overline{font-size:11px;letter-spacing:.22em;color:#b9a8c9;font-weight:800;margin-bottom:8px;}
.bt-h1{font-family:'Unbounded','Arial Black',sans-serif;font-size:clamp(24px,3.2vw,38px);font-weight:900;color:#f6f1fb;line-height:1.05;margin:0 0 8px;}
.bt-h1 em{font-style:normal;background:linear-gradient(90deg,#34d399,#60a5fa);-webkit-background-clip:text;background-clip:text;color:transparent;}
.bt-sub{color:#cbb8dd;font-size:14px;margin:0 0 14px;max-width:560px;}
.bt-badges{display:flex;gap:10px;flex-wrap:wrap;}
.bt-badge{display:inline-flex;align-items:center;gap:8px;padding:7px 12px;border-radius:999px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);font-size:12px;font-weight:800;color:#efe7f7;letter-spacing:.04em;}
.bt-dot{width:9px;height:9px;border-radius:50%;display:inline-block;flex:none;}
.bt-right{position:relative;text-align:center;min-width:230px;}
.bt-vs{font-family:'Unbounded';font-size:40px;font-weight:900;color:#8b7a9e;letter-spacing:.06em;}
.bt-score{font-family:'Unbounded';font-size:46px;font-weight:900;line-height:1;display:flex;gap:12px;justify-content:center;align-items:baseline;}
.s-own{color:#34d399;text-shadow:0 0 22px rgba(52,211,153,.35);}
.s-sq{color:#60a5fa;text-shadow:0 0 22px rgba(96,165,250,.35);}
.s-sep{color:#6b5a80;font-size:34px;}
.bt-chip{display:inline-block;margin-top:10px;padding:5px 12px;border-radius:999px;font-size:11px;font-weight:800;letter-spacing:.14em;}
.bt-chip-wait{color:#fbbf24;border:1px solid rgba(251,191,36,.45);background:rgba(251,191,36,.10);}
.bt-chip-live{color:#34d399;border:1px solid rgba(52,211,153,.45);background:rgba(52,211,153,.10);}
.bt-chip-demo{color:#fbbf24;border:1px solid rgba(251,191,36,.55);background:rgba(251,191,36,.14);}
.bt-cap{margin-top:8px;font-size:11px;color:#9d8bb3;}
.bt-verdict{display:flex;gap:10px;flex-wrap:wrap;align-items:center;border:1px solid rgba(167,139,250,.22);border-left:4px solid #8b5cf6;border-radius:12px;background:rgba(139,92,246,.07);padding:12px 16px;margin:0 0 16px;font-size:13.5px;color:#e6dcf2;line-height:1.5;}
.bt-verdict b{font-weight:800;}
.bt-sec{margin:26px 0 12px;}
.bt-kicker{font-size:11px;letter-spacing:.2em;font-weight:800;color:#a78bfa;}
.bt-sec h2{font-family:'Unbounded';font-size:20px;font-weight:700;color:#f2ecf7;margin:4px 0 2px;}
.bt-sec p{color:#a595bb;font-size:13px;margin:0;}
.bt-duel-wrap{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;}
.bt-duel{border:1px solid rgba(167,139,250,.20);border-top:3px solid var(--mc,#8b5cf6);border-radius:14px;background:linear-gradient(165deg,rgba(58,20,80,.55),rgba(20,9,30,.92));padding:16px 18px;transition:transform .18s ease,border-color .18s ease,box-shadow .18s ease;}
.bt-duel:hover{transform:translateY(-3px);border-color:rgba(196,181,253,.45);box-shadow:0 14px 34px -18px rgba(0,0,0,.8);}
.bt-duel-head{display:flex;align-items:center;gap:9px;margin-bottom:12px;}
.bt-duel-head b{color:#f2ecf7;font-size:14px;letter-spacing:.03em;}
.bt-duel-head span{color:#9d8bb3;font-size:11px;margin-left:auto;}
.bt-metrics{display:flex;gap:14px;flex-wrap:wrap;}
.bt-metric{flex:1;min-width:96px;background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.07);border-radius:10px;padding:10px 12px;}
.bt-m-label{font-size:10px;letter-spacing:.16em;font-weight:800;color:#9d8bb3;margin-bottom:6px;}
.bt-m-value{font-family:'JetBrains Mono',Consolas,monospace;font-size:26px;font-weight:700;line-height:1;margin-bottom:8px;color:var(--mc,#f2ecf7);}
.bt-delta{font-size:10.5px;font-weight:800;padding:3px 8px;border-radius:999px;display:inline-block;}
.bt-delta.good{color:#34d399;background:rgba(52,211,153,.12);border:1px solid rgba(52,211,153,.35);}
.bt-delta.bad{color:#f87171;background:rgba(248,113,113,.10);border:1px solid rgba(248,113,113,.30);}
.bt-delta.even{color:#9d8bb3;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.12);}
.bt-grid4{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px;}
.bt-card{border:1px solid rgba(167,139,250,.20);border-radius:14px;background:linear-gradient(165deg,rgba(58,20,80,.5),rgba(20,9,30,.92));padding:16px 18px;transition:transform .18s ease,border-color .18s ease;}
.bt-card:hover{transform:translateY(-3px);border-color:rgba(196,181,253,.45);}
.bt-grid4 .bt-card:nth-child(2){animation-delay:.05s}.bt-grid4 .bt-card:nth-child(3){animation-delay:.1s}.bt-grid4 .bt-card:nth-child(4){animation-delay:.15s}
.bt-card-top{display:flex;align-items:center;gap:10px;margin-bottom:10px;}
.bt-ico{width:34px;height:34px;border-radius:9px;display:flex;align-items:center;justify-content:center;font-size:16px;font-weight:900;color:#0f0716;flex:none;}
.bt-card-name{font-family:'Unbounded';font-size:15px;font-weight:700;color:#f2ecf7;}
.bt-unit{margin-left:auto;font-size:10px;font-weight:800;letter-spacing:.1em;color:#9d8bb3;border:1px solid rgba(255,255,255,.14);padding:3px 8px;border-radius:999px;}
.bt-formula{font-family:'JetBrains Mono',Consolas,monospace;font-size:12px;color:#cbb8dd;background:rgba(0,0,0,.28);border:1px solid rgba(255,255,255,.07);border-radius:8px;padding:7px 9px;margin-bottom:9px;}
.bt-meaning{font-size:12.5px;color:#b9a8c9;line-height:1.45;margin-bottom:10px;}
.bt-foot{font-size:10.5px;font-weight:800;letter-spacing:.08em;}
.bt-stepper{display:flex;align-items:flex-start;border:1px solid rgba(167,139,250,.20);border-radius:14px;background:linear-gradient(165deg,rgba(48,16,66,.5),rgba(18,8,27,.92));padding:18px 20px;flex-wrap:wrap;}
.bt-step{flex:1;min-width:150px;display:flex;flex-direction:column;align-items:center;text-align:center;position:relative;padding:0 8px;}
.bt-step:not(:last-child):after{content:"";position:absolute;top:14px;left:calc(50% + 22px);right:calc(-50% + 22px);height:2px;background:linear-gradient(90deg,rgba(139,92,246,.5),rgba(139,92,246,.15));}
.bt-sdot{width:30px;height:30px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:900;margin-bottom:9px;position:relative;z-index:1;}
.bt-sdot.done{background:rgba(52,211,153,.16);border:2px solid #34d399;color:#34d399;}
.bt-sdot.active{background:rgba(251,191,36,.14);border:2px solid #fbbf24;color:#fbbf24;animation:btPulse 1.6s ease-in-out infinite;}
.bt-sdot.wait{background:rgba(255,255,255,.04);border:2px solid rgba(255,255,255,.18);color:#8b7a9e;}
@keyframes btPulse{0%,100%{box-shadow:0 0 0 0 rgba(251,191,36,.35)}50%{box-shadow:0 0 0 9px rgba(251,191,36,0)}}
.bt-step-t{font-size:13px;font-weight:800;color:#efe7f7;}
.bt-step-s{font-size:11px;color:#9d8bb3;margin-top:3px;}
.bt-diag{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px;}
.bt-diag-chip{font-size:12px;color:#cbb8dd;border:1px solid rgba(167,139,250,.22);background:rgba(139,92,246,.07);padding:7px 12px;border-radius:999px;}
.bt-diag-chip b{color:#f2ecf7;}
.bt-demo{display:flex;align-items:center;gap:12px;border:1px solid rgba(251,191,36,.5);background:linear-gradient(90deg,rgba(251,191,36,.14),rgba(251,191,36,.05));border-radius:12px;padding:11px 16px;margin:0 0 16px;color:#fde68a;font-size:13px;font-weight:600;}
.bt-demo b{color:#fbbf24;letter-spacing:.1em;}
.bt-side-title{font-family:'Unbounded';font-size:13px;font-weight:700;color:#f2ecf7;letter-spacing:.06em;margin:6px 0 10px;}
[data-testid="stDataFrame"]{border:1px solid rgba(167,139,250,.18);border-radius:12px;overflow:hidden;}
[data-testid="stExpander"]{border:1px solid rgba(167,139,250,.20);border-radius:12px;background:rgba(255,255,255,.02);}
[data-testid="stAlert"]{border-radius:12px;}
[data-testid="stBaseButton-primary"],.stDownloadButton>button{background:linear-gradient(135deg,#7c3aed 0%,#4c1d95 100%) !important;border:1px solid rgba(196,181,253,.5) !important;color:#fff !important;border-radius:10px !important;font-weight:800 !important;transition:all .15s ease !important;}
[data-testid="stBaseButton-primary"]:hover,.stDownloadButton>button:hover{filter:brightness(1.15);transform:translateY(-1px);}
[data-testid="stBaseButton-secondary"]{border-color:rgba(167,139,250,.35) !important;color:#d9cbe8 !important;border-radius:10px !important;}
@media (max-width:720px){.bt-step:not(:last-child):after{display:none}.bt-pitch{display:none}.bt-score{font-size:36px}.bt-hero{padding:20px}}
@media (prefers-reduced-motion:reduce){.bt-anim,.bt-sdot.active,.bt-hero:before{animation:none !important}}
"""
st.markdown("<style>" + CSS + "</style>", unsafe_allow_html=True)


def dig(d, *keys, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k)
        if cur is None:
            return default
    return cur


def fmt(v, nd=2):
    if v is None:
        return "—"
    try:
        f = float(v)
        if f != f:
            return "—"
        return f"{f:.{nd}f}"
    except Exception:
        return "—"


def gw_dirs(kind):
    d = DATA / kind
    if not d.exists():
        return []
    return sorted(int(p.name[2:]) for p in d.glob("gw*") if p.is_dir() and p.name[2:].isdigit())


@st.cache_data(ttl=120, show_spinner=False)
def latest_snapshot():
    best = None
    fdir = DATA / "forecasts"
    if not fdir.exists():
        return None
    for gwdir in fdir.glob("gw*"):
        if not gwdir.is_dir():
            continue
        for p in gwdir.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            meta = d.get("snapshot") if isinstance(d.get("snapshot"), dict) else d
            if meta.get("is_pre_match") is not True:
                continue
            gen = str(meta.get("generated_at_utc") or "")
            ts = re.sub(r"T(\d{2})-(\d{2})-(\d{2})", r"T\1:\2:\3", gen.replace("Z", "+00:00"))
            try:
                dt = datetime.fromisoformat(ts)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except Exception:
                dt = datetime.min.replace(tzinfo=timezone.utc)
            cand = (dt, meta.get("target_gw"), len(d.get("players") or []), gen)
            if best is None or cand[0] > best[0]:
                best = cand
    return best


@st.cache_data(ttl=120, show_spinner=False)
def finished_flag(tgw):
    try:
        boot = json.loads((DATA / "latest" / "bootstrap.json").read_text(encoding="utf-8-sig"))
        return any(e.get("id") == tgw and e.get("finished") for e in boot.get("events", []))
    except Exception:
        return False


def hero_html(right, chip, cap):
    return ('<section class="bt-hero bt-anim">'
            '<svg class="bt-pitch" viewBox="0 0 420 260" xmlns="http://www.w3.org/2000/svg"><g fill="none" stroke="rgba(255,255,255,0.07)" stroke-width="2"><rect x="10" y="10" width="400" height="240" rx="10"/><line x1="210" y1="10" x2="210" y2="250"/><circle cx="210" cy="130" r="48"/><rect x="10" y="70" width="58" height="120"/><rect x="352" y="70" width="58" height="120"/><circle cx="210" cy="130" r="3" fill="rgba(255,255,255,0.12)"/></g></svg>'
            '<div style="position:relative;max-width:640px;">'
            '<div class="bt-overline">FPL INTELLIGENCE · ВЕРИФАЦИЯ ПРОГНОЗОВ</div>'
            '<h1 class="bt-h1">Дуэль моделей: <em>прогноз против факта</em></h1>'
            '<p class="bt-sub">Кто точнее предсказал минуты и выходы в старте — наша модель или Sideline Quant. Судья — реальные матчи.</p>'
            '<div class="bt-badges"><span class="bt-badge"><i class="bt-dot" style="background:#34d399"></i>OWN · minutes-v0.1</span><span class="bt-badge"><i class="bt-dot" style="background:#60a5fa"></i>SIDELINE QUANT · CC BY 4.0</span></div>'
            '</div>'
            f'<div class="bt-right">{right}{chip}<div class="bt-cap">{cap}</div></div></section>')


def sec(kicker, title, sub=""):
    st.markdown(f'<div class="bt-sec bt-anim"><span class="bt-kicker">{kicker}</span><h2>{title}</h2><p>{sub}</p></div>', unsafe_allow_html=True)


def stepper_html(steps):
    parts = []
    for i, (t, s, state) in enumerate(steps):
        icon = "✓" if state == "done" else ("●" if state == "active" else str(i + 1))
        parts.append(f'<div class="bt-step"><div class="bt-sdot {state}">{icon}</div><div class="bt-step-t">{t}</div><div class="bt-step-s">{s}</div></div>')
    return f'<div class="bt-stepper bt-anim">{"".join(parts)}</div>'


def pipeline_steps():
    snap = latest_snapshot()
    tgw = snap[1] if snap else 12
    finished = finished_flag(tgw)
    facts = (DATA / "actuals" / f"gw{tgw:02d}" / f"actuals_gw{tgw:02d}.json").exists()
    return [
        ("Снимок прогноза", f"GW{tgw} · {snap[2]} игроков" if snap else "нет снимка", "done" if snap else "active"),
        (f"Матчи GW{tgw}", "завершены" if finished else "идут по расписанию", "done" if finished else "active"),
        (f"Факты GW{tgw}", "извлечены" if facts else "live-архив тура", "done" if facts else ("active" if finished else "wait")),
        ("Отчёт бэктеста", "MAE · RMSE · Brier", "wait"),
    ]


CD_HTML = """
<style>body{margin:0;background:transparent;color-scheme:dark;}</style>
<div style="border:1px solid rgba(167,139,250,.25);border-radius:14px;background:linear-gradient(120deg,rgba(63,0,72,.85),rgba(20,9,30,.92));padding:16px 22px;font-family:'Manrope','Segoe UI',sans-serif;display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;">
 <div>
  <div style="font-size:10px;letter-spacing:.2em;font-weight:800;color:#b9a8c9;margin-bottom:6px;">ДО БЛИЖАЙШЕГО ЗАПУСКА РОБОТА</div>
  <div style="font-size:11px;color:#9d8bb3;">__LABEL__ · ежедневно 08:00 МСК · факты + метрики считаются сами</div>
 </div>
 <div style="text-align:right;">
  <div id="cd" style="font-family:'JetBrains Mono',Consolas,monospace;font-size:32px;font-weight:700;color:#f2ecf7;letter-spacing:2px;">--:--:--:--</div>
  <div style="font-size:10px;color:#8b7a9e;letter-spacing:.18em;margin-top:2px;">ДН&nbsp;:&nbsp;Ч&nbsp;:&nbsp;МИН&nbsp;:&nbsp;СЕК</div>
 </div>
</div>
<script>
const target = __MS__;
function tick(){
 let d = Math.max(0, target - Date.now());
 const dd = Math.floor(d/86400000); d%=86400000;
 const hh = Math.floor(d/3600000); d%=3600000;
 const mm = Math.floor(d/60000); d%=60000;
 const ss = Math.floor(d/1000);
 const p = n => String(n).padStart(2,'0');
 document.getElementById('cd').textContent = p(dd)+':'+p(hh)+':'+p(mm)+':'+p(ss);
}
tick(); setInterval(tick,1000);
</script>
"""


def countdown():
    now = datetime.now(timezone.utc)
    tgt = now.replace(hour=5, minute=0, second=0, microsecond=0)
    if tgt <= now:
        tgt += timedelta(days=1)
    ms = int(tgt.timestamp() * 1000)
    label = (tgt + timedelta(hours=3)).strftime("%d.%m %H:%M МСК")
    st_html(CD_HTML.replace("__MS__", str(ms)).replace("__LABEL__", label), height=140, scrolling=False)


def explainers():
    cards = [
        ("Σ", OWN, "MAE", "МИНУТЫ", "mean |прогноз − факт|", "Средняя ошибка в минутах. MAE 12 → модель в среднем промахивается на 12 минут.", "меньше — лучше", OWN),
        ("√", SQ, "RMSE", "МИНУТЫ", "√ mean (прогноз − факт)²", "Как MAE, но сильнее штрафует редкие большие промахи — ловит провалы на ротациях.", "меньше — лучше", SQ),
        ("±", AMBER, "Bias", "ПЕРЕКОС", "mean (прогноз − факт)", "Систематическое смещение: плюс — завышаем минуты, минус — занижаем.", "0 — идеально", AMBER),
        ("◎", ORCHID, "Brier", "СТАРТЫ", "mean (p − старт)²", "Точность вероятностей выхода в старте: 0 — идеальная калибровка, 1 — хуже некуда.", "меньше — лучше", ORCHID),
    ]
    html = "".join(
        f'<div class="bt-card bt-anim"><div class="bt-card-top"><div class="bt-ico" style="background:{c}">{ico}</div><div class="bt-card-name">{name}</div><div class="bt-unit">{unit}</div></div><div class="bt-formula">{formula}</div><div class="bt-meaning">{mean}</div><div class="bt-foot" style="color:{fc}">{foot}</div></div>'
        for ico, c, name, unit, formula, mean, foot, fc in cards)
    st.markdown(f'<div class="bt-grid4">{html}</div>', unsafe_allow_html=True)


def footer():
    st.markdown("---")
    st.markdown('<div class="bt-diag"><span class="bt-diag-chip"><b style="color:#34d399">●</b> OWN — наша модель</span><span class="bt-diag-chip"><b style="color:#60a5fa">●</b> Sideline Quant</span><span class="bt-diag-chip"><b style="color:#fbbf24">+ошибка</b> = завышаем</span><span class="bt-diag-chip"><b style="color:#60a5fa">−ошибка</b> = занижаем</span><span class="bt-diag-chip">Снимки неизменяемы · вероятности 0–1 · пропуски не подменяются нулями</span></div>', unsafe_allow_html=True)


def delta_chip(v, o, nd, mode="lower"):
    if v is None or o is None:
        return '<span class="bt-delta even">нет пары</span>'
    a, b = (abs(v), abs(o)) if mode == "abs" else (v, o)
    diff = a - b
    if abs(diff) < 1e-9:
        return '<span class="bt-delta even">равно</span>'
    if diff < 0:
        return f'<span class="bt-delta good">лучше на {fmt(abs(diff), nd)}</span>'
    return f'<span class="bt-delta bad">хуже на {fmt(diff, nd)}</span>'


def duel_card(name, ver, color, blocks):
    return f'<div class="bt-duel bt-anim" style="--mc:{color}"><div class="bt-duel-head"><i class="bt-dot" style="background:{color}"></i><b>{name}</b><span>{ver}</span></div><div class="bt-metrics">{"".join(blocks)}</div></div>'


def metric_block(label, val, nd, chip):
    return f'<div class="bt-metric"><div class="bt-m-label">{label}</div><div class="bt-m-value">{fmt(val, nd)}</div>{chip}</div>'


def wins(a, b):
    return 1 if (a is not None and b is not None and a < b) else 0


def verdict_html(mo, ms, so, ss, po=None, ps=None):
    parts = []
    a, b = mo.get("mae"), ms.get("mae")
    if a is not None and b is not None:
        if a < b:
            parts.append(f'Минуты: <b style="color:{OWN}">OWN</b> точнее — MAE {fmt(a,1)} против {fmt(b,1)}')
        elif b < a:
            parts.append(f'Минуты: <b style="color:{SQ}">SQ</b> точнее — MAE {fmt(b,1)} против {fmt(a,1)}')
        else:
            parts.append(f'Минуты: паритет — MAE {fmt(a,1)} у обеих')
    c, d = so.get("brier"), ss.get("brier")
    if c is not None and d is not None:
        if c < d:
            parts.append(f'Старты: <b style="color:{OWN}">OWN</b> калиброван лучше — Brier {fmt(c,3)} против {fmt(d,3)}')
        elif d < c:
            parts.append(f'Старты: <b style="color:{SQ}">SQ</b> калиброван лучше — Brier {fmt(d,3)} против {fmt(c,3)}')
        else:
            parts.append(f'Старты: паритет — Brier {fmt(c,3)} у обеих')
    if po and ps:
        e, f = po.get("mae"), ps.get("mae")
        if e is not None and f is not None:
            if e < f:
                parts.append(f'Очки: <b style="color:{OWN}">OWN xP</b> точнее — MAE {fmt(e,2)} против {fmt(f,2)}')
            elif f < e:
                parts.append(f'Очки: <b style="color:{SQ}">SQ xP</b> точнее — MAE {fmt(f,2)} против {fmt(e,2)}')
            else:
                parts.append(f'Очки: паритет — MAE {fmt(e,2)} у обеих')
    bias = mo.get("bias")
    if bias is not None and abs(bias) >= 3:
        word = "завышает" if bias > 0 else "занижает"
        parts.append(f'OWN систематически {word} минуты на {fmt(abs(bias),1)} — кандидат на поправку в модели')
    if not parts:
        return ""
    return f'<div class="bt-verdict bt-anim"><span style="font-size:16px">⚖️</span><span>{" · ".join(parts)}</span></div>'


def line_fig(df, specs, ytitle):
    fig = go.Figure()
    for col, name, color in specs:
        ys = [None if pd.isna(v) else float(v) for v in df[col]]
        txt = [""] * (len(ys) - 1) + [name] if ys else []
        fig.add_trace(go.Scatter(x=df["GW"].tolist(), y=ys, mode="lines+markers+text", name=name,
                                 text=txt, textposition="top right", textfont=dict(color=color, size=11),
                                 line=dict(color=color, width=3),
                                 marker=dict(size=9, color=color, line=dict(width=2, color="#160a20")),
                                 hovertemplate=name + ": %{y:.3f}<extra></extra>"))
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Manrope, Segoe UI, sans-serif", color="#cbb8dd", size=12),
                      height=300, margin=dict(l=8, r=26, t=34, b=8),
                      legend=dict(orientation="h", y=1.16, x=0),
                      xaxis=dict(tickvals=df["GW"].tolist(), gridcolor="rgba(255,255,255,0.06)", title="GW"),
                      yaxis=dict(gridcolor="rgba(255,255,255,0.06)", title=ytitle, rangemode="tozero"),
                      hovermode="x unified")
    return fig


def bars_fig(agg):
    seg = dig(agg, "segments", "by_position", default={}) or {}
    order = [p for p in ["GKP", "DEF", "MID", "FWD"] if p in seg]
    if not order:
        return None
    own = [dig(seg, p, "minutes", "own_intersection", "mae") for p in order]
    sq = [dig(seg, p, "minutes", "sideline_quant_intersection", "mae") for p in order]
    fig = go.Figure()
    fig.add_trace(go.Bar(name="OWN", x=order, y=own, marker_color=OWN, texttemplate="%{y:.1f}", textposition="outside", textfont=dict(size=10, color="#cbb8dd"), cliponaxis=False))
    fig.add_trace(go.Bar(name="SQ", x=order, y=sq, marker_color=SQ, texttemplate="%{y:.1f}", textposition="outside", textfont=dict(size=10, color="#cbb8dd"), cliponaxis=False))
    fig.update_layout(barmode="group", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Manrope, Segoe UI, sans-serif", color="#cbb8dd", size=12),
                      height=330, margin=dict(l=8, r=8, t=34, b=8), bargap=.35,
                      legend=dict(orientation="h", y=1.16, x=0),
                      yaxis=dict(gridcolor="rgba(255,255,255,0.06)", title="MAE, мин", rangemode="tozero"),
                      xaxis=dict(gridcolor="rgba(0,0,0,0)"))
    return fig


def scatter_fig(d):
    fig = go.Figure()
    sub = d.dropna(subset=["own_expected_minutes", "actual_minutes_gw"])
    for pos in ["GKP", "DEF", "MID", "FWD"]:
        s = sub[sub["position"] == pos]
        if s.empty:
            continue
        fig.add_trace(go.Scatter(x=s["actual_minutes_gw"], y=s["own_expected_minutes"], mode="markers", name=pos,
                                 customdata=s["web_name"],
                                 marker=dict(size=10, color=POS_COLOR[pos], symbol=POS_SYMBOL[pos], opacity=.9,
                                             line=dict(width=1, color="rgba(255,255,255,.35)")),
                                 hovertemplate="<b>%{customdata}</b><br>факт %{x:.0f} · прогноз %{y:.0f}<extra>" + pos + "</extra>"))
    vals = pd.concat([sub["actual_minutes_gw"], sub["own_expected_minutes"]]) if not sub.empty else pd.Series([90.0])
    mx = max(float(vals.max()), 90.0) * 1.06
    fig.add_trace(go.Scatter(x=[0, mx], y=[0, mx], mode="lines", name="идеал",
                             line=dict(dash="dot", color="rgba(255,255,255,.35)", width=2), hoverinfo="skip"))
    if sub.empty:
        fig.add_annotation(text="Нет пар для выбранных фильтров", showarrow=False,
                           font=dict(color="#9d8bb3", size=13), xref="paper", yref="paper", x=.5, y=.5)
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Manrope, Segoe UI, sans-serif", color="#cbb8dd", size=12),
                      height=330, margin=dict(l=8, r=8, t=34, b=8),
                      legend=dict(orientation="h", y=1.16, x=0),
                      xaxis=dict(gridcolor="rgba(255,255,255,0.06)", title="Факт, мин", range=[-4, mx]),
                      yaxis=dict(gridcolor="rgba(255,255,255,0.06)", title="Прогноз OWN, мин", range=[-4, mx]))
    return fig


def style_table(df):
    styles = pd.DataFrame("", index=df.index, columns=df.columns)
    for col in ["Ошибка own", "Ошибка SQ"]:
        if col in df.columns:
            for idx, v in df[col].items():
                try:
                    fv = float(v)
                except Exception:
                    fv = None
                if fv is None or fv != fv:
                    css = "color:#8b7a9e"
                elif fv > 0.5:
                    css = "color:#fbbf24;font-weight:700"
                elif fv < -0.5:
                    css = "color:#60a5fa;font-weight:700"
                else:
                    css = "color:#9ae6c3;font-weight:600"
                styles.loc[idx, col] = css
    if "Поз" in df.columns:
        for idx, v in df["Поз"].items():
            styles.loc[idx, "Поз"] = f"color:{POS_COLOR.get(v, '#cbb8dd')};font-weight:800"
    if "Мин факт" in df.columns:
        styles["Мин факт"] = "color:#f2ecf7;font-weight:700"
    return styles


def style_dyn(df):
    styles = pd.DataFrame("", index=df.index, columns=df.columns)
    for idx in df.index:
        for a, b in [("MAE own", "MAE SQ"), ("Brier own", "Brier SQ"), ("xP MAE own", "xP MAE SQ")]:
            try:
                fa = float(df.loc[idx, a]); fbb = float(df.loc[idx, b])
            except Exception:
                continue
            if fa != fa or fbb != fbb:
                continue
            if fa < fbb:
                styles.loc[idx, a] = "color:#34d399;font-weight:800"
                styles.loc[idx, b] = "color:#9d8bb3"
            elif fbb < fa:
                styles.loc[idx, b] = "color:#60a5fa;font-weight:800"
                styles.loc[idx, a] = "color:#9d8bb3"
    return styles


def sidebar_filters(df):
    st.sidebar.markdown('<div class="bt-side-title">🎛 Фильтры бэктеста</div>', unsafe_allow_html=True)
    gws = sorted(df["GW"].unique().tolist())
    gw = st.sidebar.selectbox("Тур", gws, index=len(gws) - 1, key="bt_gw")
    poss = sorted(df["position"].dropna().unique().tolist())
    ps = st.sidebar.multiselect("Позиции", poss, default=poss, key="bt_pos")
    gt = st.sidebar.selectbox("Тип тура", ["Все", "Single", "Double", "Blank"], key="bt_type")
    q = st.sidebar.text_input("Поиск по имени", "", key="bt_q", placeholder="Salah…")
    both = st.sidebar.checkbox("Только с обоими прогнозами", False, key="bt_both")
    sort = st.sidebar.selectbox("Сортировка", ["|ошибка| OWN", "|ошибка| SQ", "факт минут ↓"], key="bt_sort")
    lim = st.sidebar.selectbox("Показывать", [25, 50, 100, "Все"], index=1,
                               format_func=lambda v: "Все" if v == "Все" else f"{v} строк", key="bt_lim")
    d = df[df["GW"] == gw].copy()
    if ps:
        d = d[d["position"].isin(ps)]
    if gt != "Все":
        d = d[d["gw_type"] == gt]
    if q.strip():
        d = d[d["web_name"].astype(str).str.contains(q.strip(), case=False, na=False, regex=False)]
    if both:
        d = d[d["own_expected_minutes"].notna() & d["sq_expected_minutes"].notna()]
    return d, sort, lim, gw


def render_data(summary, df, demo=False):
    agg = summary.get("aggregate", {})
    gws = summary.get("gameweeks", [])
    mo = dig(agg, "minutes", "own_intersection", default={}) or {}
    ms = dig(agg, "minutes", "sideline_quant_intersection", default={}) or {}
    so = dig(agg, "starts", "own_intersection", default={}) or {}
    ss = dig(agg, "starts", "sideline_quant_intersection", default={}) or {}
    po = dig(agg, "points", "own_intersection", default={}) or {}
    ps = dig(agg, "points", "sideline_quant_intersection", default={}) or {}
    n_pts = dig(agg, "counts", "points_intersection", default=0)
    n_min = dig(agg, "counts", "minutes_intersection", default=0)
    n_st = dig(agg, "counts", "start_intersection", default=0)
    ow = wins(mo.get("mae"), ms.get("mae")) + wins(so.get("brier"), ss.get("brier")) + wins(po.get("mae"), ps.get("mae"))
    sw = wins(ms.get("mae"), mo.get("mae")) + wins(ss.get("brier"), so.get("brier")) + wins(ps.get("mae"), po.get("mae"))
    right = f'<div class="bt-score"><span class="s-own">{ow}</span><span class="s-sep">:</span><span class="s-sq">{sw}</span></div>'
    if demo:
        chip = '<span class="bt-chip bt-chip-demo">ДЕМО · СИНТЕТИКА</span>'
        cap = "счёт по MAE и Brier · данные вымышленные"
    else:
        gtxt = f"GW {gws[0]}–{gws[-1]}" if len(gws) > 1 else (f"GW {gws[0]}" if gws else "—")
        chip = f'<span class="bt-chip bt-chip-live">{gtxt} · АРХИВ</span>'
        cap = f"счёт по MAE·Brier·xP · пересечение {n_min}/{n_st}/{n_pts} игроков"
    st.markdown(hero_html(right, chip, cap), unsafe_allow_html=True)
    if demo:
        st.markdown('<div class="bt-demo bt-anim"><b>🎭 ДЕМО-ПРЕВЬЮ</b><span>Цифры синтетические — показывают, как страница будет выглядеть с реальными отчётами. В архив ничего не записывается. Выключи галочку «Демо-превью» в сайдбаре, чтобы увидеть статус пайплайна.</span></div>', unsafe_allow_html=True)
    v = verdict_html(mo, ms, so, ss, po, ps)
    if v:
        st.markdown(v, unsafe_allow_html=True)

    sec("РАУНД 1 · ТОЧНОСТЬ МИНУТ", "⏱ Минуты", f"Честное сравнение на одинаковых игроках · пересечение: {n_min}")
    own_blocks = [metric_block("MAE", mo.get("mae"), 1, delta_chip(mo.get("mae"), ms.get("mae"), 1)),
                  metric_block("RMSE", mo.get("rmse"), 1, delta_chip(mo.get("rmse"), ms.get("rmse"), 1)),
                  metric_block("BIAS", mo.get("bias"), 1, delta_chip(mo.get("bias"), ms.get("bias"), 1, "abs"))]
    sq_blocks = [metric_block("MAE", ms.get("mae"), 1, delta_chip(ms.get("mae"), mo.get("mae"), 1)),
                 metric_block("RMSE", ms.get("rmse"), 1, delta_chip(ms.get("rmse"), mo.get("rmse"), 1)),
                 metric_block("BIAS", ms.get("bias"), 1, delta_chip(ms.get("bias"), mo.get("bias"), 1, "abs"))]
    st.markdown('<div class="bt-duel-wrap">' + duel_card("OWN MODEL", "minutes-v0.1", OWN, own_blocks) + duel_card("SIDELINE QUANT", "открытые проекции", SQ, sq_blocks) + '</div>', unsafe_allow_html=True)

    sec("РАУНД 2 · КАЛИБРОВКА СТАРТОВ", "🚦 Вероятность старта", f"Brier: 0 — идеально · пересечение: {n_st} · SQ: start_prob_mean")
    own_s = [metric_block("BRIER", so.get("brier"), 3, delta_chip(so.get("brier"), ss.get("brier"), 3)),
             metric_block("BIAS", so.get("bias"), 3, delta_chip(so.get("bias"), ss.get("bias"), 3, "abs"))]
    sq_s = [metric_block("BRIER", ss.get("brier"), 3, delta_chip(ss.get("brier"), so.get("brier"), 3)),
            metric_block("BIAS", ss.get("bias"), 3, delta_chip(ss.get("bias"), so.get("bias"), 3, "abs"))]
    st.markdown('<div class="bt-duel-wrap">' + duel_card("OWN MODEL", "start_prob_any_gw", OWN, own_s) + duel_card("SIDELINE QUANT", "start_prob_mean", SQ, sq_s) + '</div>', unsafe_allow_html=True)

    sec("РАУНД 3 · EXPECTED POINTS", "🎯 Очки (xP)", f"Наш xP v2 против xP от SQ · MAE в очках FPL · пересечение: {n_pts}")
    own_p = [metric_block("MAE", po.get("mae"), 2, delta_chip(po.get("mae"), ps.get("mae"), 2)),
             metric_block("RMSE", po.get("rmse"), 2, delta_chip(po.get("rmse"), ps.get("rmse"), 2)),
             metric_block("BIAS", po.get("bias"), 2, delta_chip(po.get("bias"), ps.get("bias"), 2, "abs"))]
    sq_p = [metric_block("MAE", ps.get("mae"), 2, delta_chip(ps.get("mae"), po.get("mae"), 2)),
            metric_block("RMSE", ps.get("rmse"), 2, delta_chip(ps.get("rmse"), po.get("rmse"), 2)),
            metric_block("BIAS", ps.get("bias"), 2, delta_chip(ps.get("bias"), po.get("bias"), 2, "abs"))]
    st.markdown('<div class="bt-duel-wrap">' + duel_card("OWN MODEL", "xP v2 · expected_points_gw", OWN, own_p) + duel_card("SIDELINE QUANT", "xp_gw", SQ, sq_p) + '</div>', unsafe_allow_html=True)

    per = summary.get("per_gw", {})
    dyn = []
    for gw_s, rep in sorted(per.items(), key=lambda kv: int(kv[0])):
        dyn.append({"GW": int(gw_s),
                    "MAE own": dig(rep, "minutes", "own_intersection", "mae"),
                    "MAE SQ": dig(rep, "minutes", "sideline_quant_intersection", "mae"),
                    "Brier own": dig(rep, "starts", "own_intersection", "brier"),
                    "Brier SQ": dig(rep, "starts", "sideline_quant_intersection", "brier"),
                    "xP MAE own": dig(rep, "points", "own_intersection", "mae"),
                    "xP MAE SQ": dig(rep, "points", "sideline_quant_intersection", "mae")})
    if dyn:
        sec("ДИНАМИКА", "📉 Форма моделей по турам", "Кто стабильнее от тура к туру · зелёным/синим подсвечен лучший результат в строке")
        df_dyn = pd.DataFrame(dyn)
        c1, c2 = st.columns(2)
        if HAS_PLOTLY:
            with c1:
                st.plotly_chart(line_fig(df_dyn, [("MAE own", "OWN", OWN), ("MAE SQ", "SQ", SQ)], "MAE, мин"), use_container_width=True, config={"displayModeBar": False})
            with c2:
                st.plotly_chart(line_fig(df_dyn, [("Brier own", "OWN", OWN), ("Brier SQ", "SQ", SQ)], "Brier"), use_container_width=True, config={"displayModeBar": False})
        else:
            with c1:
                st.line_chart(df_dyn.set_index("GW")[["MAE own", "MAE SQ"]])
            with c2:
                st.line_chart(df_dyn.set_index("GW")[["Brier own", "Brier SQ"]])
        st.dataframe(df_dyn.style.apply(style_dyn, axis=None).format({"MAE own": "{:.1f}", "MAE SQ": "{:.1f}", "Brier own": "{:.3f}", "Brier SQ": "{:.3f}", "xP MAE own": "{:.2f}", "xP MAE SQ": "{:.2f}"}, na_rep="—"), use_container_width=True, hide_index=True)

    if df.empty:
        st.info("Строк по игрокам пока нет.")
        footer()
        return

    need = ["GW", "web_name", "position", "gw_type", "own_expected_minutes", "sq_expected_minutes",
            "actual_minutes_gw", "actual_any_start_gw", "own_start_prob"]
    for c in need:
        if c not in df.columns:
            df[c] = pd.NA
    for c in ["own_expected_minutes", "sq_expected_minutes", "actual_minutes_gw", "actual_any_start_gw", "own_start_prob"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    d, sort, lim, gw = sidebar_filters(df)
    d["Ошибка own"] = (d["own_expected_minutes"] - d["actual_minutes_gw"]).round(1)
    d["Ошибка SQ"] = (d["sq_expected_minutes"] - d["actual_minutes_gw"]).round(1)
    if sort == "|ошибка| OWN":
        d = d.assign(_k=d["Ошибка own"].abs()).sort_values("_k", ascending=False, na_position="last").drop(columns=["_k"])
    elif sort == "|ошибка| SQ":
        d = d.assign(_k=d["Ошибка SQ"].abs()).sort_values("_k", ascending=False, na_position="last").drop(columns=["_k"])
    else:
        d = d.sort_values("actual_minutes_gw", ascending=False, na_position="last")

    sec("РАЗРЕЗЫ", "🧩 Прогноз против факта · срез по позициям", f"Скаттер реагирует на фильтры · GW{gw}")
    c1, c2 = st.columns(2)
    if HAS_PLOTLY:
        with c1:
            st.plotly_chart(scatter_fig(d), use_container_width=True, config={"displayModeBar": False})
        with c2:
            bf = bars_fig(agg)
            if bf is not None:
                st.plotly_chart(bf, use_container_width=True, config={"displayModeBar": False})
            else:
                st.info("Нет сегментов по позициям.")
    else:
        st.info("Plotly не установлен — графики пропущены, таблица ниже работает.")

    sec("ПРОТОКОЛ МАТЧА", "🔍 Ошибки по игрокам", "Ошибка = прогноз − факт · плюс — завышаем, минус — занижаем")
    total = len(d)
    if lim != "Все":
        d = d.head(int(lim))
    if d.empty:
        st.info("Под выбранные фильтры никто не попал — ослабь фильтры в сайдбаре.")
    else:
        d = d.reset_index(drop=True)
        d["Старт факт"] = d["actual_any_start_gw"].map({1: "да", 0: "нет"}).fillna("—")
        show = d[["web_name", "position", "gw_type", "own_expected_minutes", "sq_expected_minutes",
                  "actual_minutes_gw", "Ошибка own", "Ошибка SQ", "own_start_prob", "Старт факт"]].copy()
        show.columns = ["Имя", "Поз", "Тип", "Мин прогноз OWN", "Мин прогноз SQ", "Мин факт",
                        "Ошибка own", "Ошибка SQ", "P старта OWN", "Старт факт"]
        for col in ["Мин прогноз OWN", "Мин прогноз SQ", "Мин факт", "Ошибка own", "Ошибка SQ"]:
            show[col] = show[col].round(1)
        show["P старта OWN"] = show["P старта OWN"].round(2)
        show = show.fillna("—")
        st.dataframe(show.style.apply(style_table, axis=None), use_container_width=True, height=460)
        st.caption(f"Показано **{len(show)}** из **{total}** · GW{gw} · сортировка: {sort}")
        b1, b2 = st.columns(2)
        with b1:
            st.download_button("⬇ Скачать CSV (отфильтровано)",
                               data=d.to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"backtest_gw{gw}{'_demo' if demo else ''}.csv",
                               mime="text/csv", key="bt_dl")
        with b2:
            if not demo:
                st.download_button("⬇ Сводка JSON",
                                   data=json.dumps(summary, ensure_ascii=False).encode("utf-8"),
                                   file_name="backtest_summary.json",
                                   mime="application/json", key="bt_dl_json")

    with st.expander("📐 Метрики на всех валидных парах (без пересечения)"):
        m = dig(agg, "minutes", default={}) or {}
        s = dig(agg, "starts", default={}) or {}
        pt = dig(agg, "points", default={}) or {}
        rows = []
        for label, block, key, met, nd in [
            ("MAE минут", m, "own", "mae", 1), ("MAE минут", m, "sideline_quant", "mae", 1),
            ("RMSE минут", m, "own", "rmse", 1), ("RMSE минут", m, "sideline_quant", "rmse", 1),
            ("Bias минут", m, "own", "bias", 1), ("Bias минут", m, "sideline_quant", "bias", 1),
            ("Brier стартов", s, "own", "brier", 3), ("Brier стартов", s, "sideline_quant", "brier", 3),
            ("MAE очков", pt, "own", "mae", 2), ("MAE очков", pt, "sideline_quant", "mae", 2),
            ("RMSE очков", pt, "own", "rmse", 2), ("RMSE очков", pt, "sideline_quant", "rmse", 2),
            ("Bias очков", pt, "own", "bias", 2), ("Bias очков", pt, "sideline_quant", "bias", 2),
        ]:
            b = block.get(key, {}) or {}
            rows.append({"Метрика": label, "Модель": "OWN" if key == "own" else "SQ",
                         "n": b.get("n", 0), "Значение": fmt(b.get(met), nd)})
        st.dataframe(pd.DataFrame(rows).set_index("Метрика"), use_container_width=True)

    if demo:
        with st.expander("📅 Когда появятся реальные цифры"):
            st.markdown(stepper_html(pipeline_steps()), unsafe_allow_html=True)
            st.caption("Ближайший утренний запуск робота после завершения GW12 сам извлечёт факты и посчитает метрики. Останется скачать data/backtest/ с GitHub — страница переключится на реальные данные автоматически.")
    footer()


def render_empty():
    right = '<div class="bt-vs">VS</div>'
    chip = '<span class="bt-chip bt-chip-wait">МАТЧ НЕ НАЧАЛСЯ</span>'
    st.markdown(hero_html(right, chip, "ждём факты завершённого тура"), unsafe_allow_html=True)
    sec("ПАЙПЛАЙН", "🛰 Что уже готово, а чего ждём", "Снимок → матчи → факты → метрики. Всё, кроме ожидания, автоматизировано.")
    st.markdown(stepper_html(pipeline_steps()), unsafe_allow_html=True)
    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
    countdown()
    sec("ЛИКБЕЗ", "📖 Как читать будущие метрики", "Четыре числа, которые вынесут вердикт каждой модели")
    explainers()
    snaps = gw_dirs("forecasts"); facts = gw_dirs("actuals")
    snap = latest_snapshot()
    st.markdown(f'<div class="bt-diag"><span class="bt-diag-chip">Снимки: <b>GW {snaps or "—"}</b>{f" · {snap[2]} игроков" if snap else ""}</span><span class="bt-diag-chip">Факты: <b>GW {facts or "—"}</b></span><span class="bt-diag-chip">Отчёты: <b>нет</b></span></div>', unsafe_allow_html=True)
    st.sidebar.markdown('<div class="bt-side-title">📡 Статус данных</div>', unsafe_allow_html=True)
    st.sidebar.caption(f"Снимки: GW {snaps or '—'}\n\nФакты: GW {facts or '—'}\n\nОтчёты: нет")
    footer()


@st.cache_data(ttl=3600, show_spinner=False)
def demo_dataset():
    base = [
        ("Salah", "MID", 88, 86, 90, .97, .91, 1, 1), ("Saka", "MID", 84, 82, 78, .93, .87, 1, 1),
        ("Palmer", "MID", 86, 87, 90, .95, .90, 1, 1), ("Mbeumo", "MID", 85, 86, 90, .92, .86, 1, 1),
        ("Foden", "MID", 72, 68, 64, .78, .70, 1, 1), ("Gordon", "MID", 78, 80, 83, .85, .79, 1, 1),
        ("Kudus", "MID", 80, 84, 90, .88, .82, 1, 1), ("Semenyo", "MID", 83, 85, 87, .90, .84, 1, 1),
        ("Son", "MID", 70, 38, 25, .74, .60, 1, 1), ("Rogers", "MID", 79, 83, 90, .86, .80, 1, 1),
        ("Haaland", "FWD", 87, 89, 90, .96, .92, 1, 1), ("Isak", "FWD", 82, 76, 71, .90, .84, 1, 1),
        ("Watkins", "FWD", 80, 84, 90, .89, .83, 1, 1), ("Gyökeres", "FWD", 76, 64, 60, .82, .74, 1, 1),
        ("Wood", "FWD", 74, 80, 84, .80, .74, 1, 1), ("Saliba", "DEF", 90, 90, 90, .98, .94, 1, 1),
        ("Gabriel", "DEF", 89, 90, 90, .97, .93, 1, 1), ("Van Dijk", "DEF", 90, 90, 90, .98, .95, 1, 1),
        ("Porro", "DEF", 85, 87, 90, .93, .88, 1, 1), ("Muñoz", "DEF", 82, 79, 76, .88, .82, 1, 1),
        ("Gvardiol", "DEF", 84, 30, 12, .90, .84, 1, 1), ("Doku", "MID", 150, 142, 158, .99, .95, 1, 2),
        ("Raya", "GKP", 90, 90, 90, .99, .96, 1, 1), ("Sánchez", "GKP", 88, 90, 90, .97, .93, 1, 1),
        ("Henderson", "GKP", 90, 90, 90, .98, .95, 1, 1), ("Burn", "DEF", 0, 0, 0, .02, .12, 0, 0),
    ]
    rows = []
    for gw in (10, 11):
        for i, (name, pos, own, sq, act, po, ps, started, tfc) in enumerate(base):
            if gw == 10:
                o, s, a, p_own, p_sq, y = own, sq, act, po, ps, started
            else:
                lim = 180 if tfc >= 2 else (0 if tfc == 0 else 90)
                a = max(0, min(lim, act + ((i * 5) % 13) - 6))
                o = max(0, min(lim, own + ((i * 3) % 7) - 3))
                s = max(0, min(lim, sq + ((i * 4) % 9) - 4))
                y = 0 if i in (5, 22) else started
                if y == 0 and tfc > 0:
                    a = min(a, 15)
                p_own = 0.30 if (y == 0 and started == 1) else po
                p_sq = 0.45 if (y == 0 and started == 1) else ps
                if tfc == 0:
                    a = o = s = 0
            gwt = "Double" if tfc >= 2 else ("Blank" if tfc == 0 else "Single")
            rows.append({"fpl_id": 900 + i, "web_name": name, "position": pos, "gw_type": gwt,
                         "target_fixture_count": tfc, "availability_status": "available",
                         "actual_minutes_gw": a, "actual_starts_gw": (2 if tfc >= 2 else 1) if y else 0,
                         "actual_any_start_gw": y, "own_expected_minutes": o, "own_start_prob": p_own,
                         "sq_expected_minutes": s, "sq_start_prob": p_sq,
                         "sq_start_source": "start_prob_mean", "GW": gw,
                         "actual_points_gw": int(round(a * 0.06 + 3 * math.sin(i * 1.7))),
                         "own_expected_points": round(a * 0.06 + 0.3, 2),
                         "sq_expected_points": round(a * 0.06 + 0.9, 2)})
    per = {}
    for gw in (10, 11):
        r = [x for x in rows if x["GW"] == gw]
        block = fb.compute_block(r)
        block["counts"]["snapshot_players"] = len(r)
        block["counts"]["matched_actuals"] = len(r)
        per[str(gw)] = {"gameweek": gw, **block, "segments": fb.segment_metrics(r)}
    aggregate = fb.compute_block(rows)
    aggregate["segments"] = fb.segment_metrics(rows)
    aggregate["gameweeks"] = [10, 11]
    summary = {"gameweeks": [10, 11], "per_gw": per, "aggregate": aggregate, "generated_at_utc": "демо-превью"}
    return summary, pd.DataFrame(rows)


@st.cache_data(ttl=60, show_spinner=False)
def _real_payload(sum_mtime, csv_sig):
    try:
        summary = json.loads(SUMMARY.read_text(encoding="utf-8-sig"))
    except Exception:
        return None, pd.DataFrame()
    frames = []
    for name, _mt in csv_sig:
        p = BT / name
        try:
            d = pd.read_csv(p)
            d["GW"] = int(p.stem.split("_")[0][2:])
            frames.append(d)
        except Exception:
            pass
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return summary, df


# ---------- Маршрутизация состояний ----------
sync_status = sync_from_github()
if sync_status.startswith("synced_"):
    n = int(sync_status.split("_")[1])
    st.sidebar.caption(f"☁️ GitHub: {'скачано ' + str(n) + ' новых файлов' if n else 'отчёты актуальны'}")
elif sync_status == "not_yet":
    st.sidebar.caption("☁️ GitHub: отчётов ещё нет — ждём завершения GW12")
elif sync_status == "bad_token":
    st.sidebar.warning("🔑 Токен GitHub недействителен — обнови github_token.txt")
elif sync_status == "no_token":
    st.sidebar.caption("🔑 Автосинхронизация выключена (нет github_token.txt)")
else:
    st.sidebar.caption("🌐 GitHub недоступен — показываю локальные данные")

real_summary, real_df = None, pd.DataFrame()
if SUMMARY.exists():
    csvs = sorted(BT.glob("gw*_rows.csv"))
    sig = tuple((p.name, p.stat().st_mtime) for p in csvs)
    real_summary, real_df = _real_payload(SUMMARY.stat().st_mtime, sig)
    if not (real_summary and real_summary.get("gameweeks")):
        real_summary = None

if real_summary is not None:
    st.sidebar.caption("📦 Данные: архив GitHub")
    render_data(real_summary, real_df, demo=False)
else:
    demo_on = False
    if fb is not None:
        demo_on = st.sidebar.checkbox("🎭 Демо-превью интерфейса", value=True, key="bt_demo",
                                      help="Синтетические данные для знакомства со страницей. В архив не пишутся.")
    if demo_on:
        try:
            s, d = demo_dataset()
            render_data(s, d, demo=True)
        except Exception:
            render_empty()
    else:
        render_empty()
