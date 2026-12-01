"""Центр управления FPL Intelligence: капитан, экзамен модели, конвейер, риски."""
from __future__ import annotations
import html, json, math, re
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MSK = timezone(timedelta(hours=3))

AMBER = "#f0a63c"; BLUE = "#4f8df9"; GREEN = "#3fae6a"; RED = "#e5484d"
VIOLET = "#b45ad1"; TEAL = "#58a6c9"; PITCH = "#2e8b5f"; CREAM = "#efe7d7"; MUTED = "#93a89b"
POS_C = {"GKP": TEAL, "DEF": GREEN, "MID": VIOLET, "FWD": RED}

st.set_page_config(page_title="Центр управления · FPL Intelligence", page_icon="🎯", layout="wide")

CSS = """
<style>
.stApp {
  color: #efe7d7;
  background:
    url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/><feColorMatrix type='saturate' values='0'/></filter><rect width='160' height='160' filter='url(%23n)' opacity='0.045'/></svg>"),
    radial-gradient(1100px 620px at 88% -12%, rgba(91,31,102,.38), transparent 60%),
    radial-gradient(900px 540px at -8% 18%, rgba(31,111,74,.30), transparent 55%),
    radial-gradient(760px 520px at 52% 112%, rgba(79,141,249,.14), transparent 60%),
    #0f1712;
  background-size: 160px 160px, auto, auto, auto, auto;
}
[data-testid="stSidebar"] { background: linear-gradient(180deg,#16241c,#101b14); border-right: 1px solid #24382c; }
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: #101b14; }
::-webkit-scrollbar-thumb { background: #2e8b5f; border-radius: 6px; border: 2px solid #101b14; }
::-webkit-scrollbar-thumb:hover { background: #f0a63c; }
div.stButton > button, div.stDownloadButton > button {
  background: #1d2f24; border: 1px solid #2e8b5f; color: #efe7d7;
  border-radius: 10px; transition: all .16s ease;
}
div.stButton > button:hover, div.stDownloadButton > button:hover {
  border-color: #f0a63c; color: #f0a63c; transform: translateY(-1px);
}
h2.sec { font-size: 20px; font-weight: 800; letter-spacing: -.01em; margin: 26px 0 10px;
  padding-bottom: 6px; border-bottom: 2px solid #24382c; }
h2.sec i { font-style: normal; color: #f0a63c; }
.card { background: linear-gradient(160deg, rgba(29,47,36,.92), rgba(22,36,28,.94));
  border: 1px solid #2c4636; border-radius: 16px; padding: 16px 18px;
  animation: fadeUp .5s ease both; transition: border-color .16s ease, transform .16s ease; }
.card:hover { border-color: #3fae6a; transform: translateY(-2px); }
@keyframes fadeUp { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }
@media (prefers-reduced-motion: reduce) { .card { animation: none; } .pulse { animation: none; } }
.hero { background: linear-gradient(120deg, rgba(58,17,64,.88), rgba(22,36,28,.92) 46%, rgba(18,38,58,.80));
  border: 1px solid #3a5a44; border-radius: 18px; padding: 20px 24px; position: relative; overflow: hidden;
  display: flex; justify-content: space-between; gap: 18px; flex-wrap: wrap; animation: fadeUp .45s ease both; }
.hero::after { content: ""; position: absolute; left: 0; right: 0; bottom: 0; height: 3px;
  background: linear-gradient(90deg, #5b1f66, #2e8b5f, #f0a63c, #4f8df9); }
.hero-tag { font-size: 11px; letter-spacing: .22em; color: #93a89b; text-transform: uppercase; }
.hero-title { font-size: 30px; font-weight: 800; letter-spacing: -.02em; }
.hero-count { font-size: 34px; font-weight: 800; color: #f0a63c; font-variant-numeric: tabular-nums; }
.hero-sub { color: #93a89b; font-size: 12px; }
.pulse { display: inline-block; width: 9px; height: 9px; border-radius: 50%; background: #3fae6a;
  box-shadow: 0 0 0 0 rgba(63,174,106,.6); animation: pulse 2s infinite; margin-right: 6px; }
@keyframes pulse { 70% { box-shadow: 0 0 0 9px rgba(63,174,106,0); } 100% { box-shadow: 0 0 0 0 rgba(63,174,106,0); } }
.cap { display: flex; justify-content: space-between; gap: 22px; align-items: center; border-color: #6b5320; }
.cap-tag { font-size: 11px; letter-spacing: .18em; color: #f0a63c; text-transform: uppercase; }
.cap-name { font-size: 28px; font-weight: 800; margin: 4px 0 2px; }
.cap-opp { color: #93a89b; font-size: 13px; }
.cap-xp { font-size: 54px; font-weight: 800; color: #f0a63c; line-height: 1; font-variant-numeric: tabular-nums; }
.cap-sub { color: #93a89b; font-size: 11px; letter-spacing: .14em; text-transform: uppercase; text-align: right; }
.cap-sq { color: #4f8df9; font-weight: 700; text-align: right; margin-top: 6px; }
.chip { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px;
  border: 1px solid #2c4636; margin: 6px 6px 0 0; background: rgba(16,27,20,.6); }
.chip.ok { color: #3fae6a; border-color: #2f6b4a; }
.chip.warn { color: #f0a63c; border-color: #6b5320; }
.chip.bad { color: #e5484d; border-color: #7a2e31; }
.chip.info { color: #58a6c9; border-color: #2b586b; }
.chip.sq { color: #4f8df9; border-color: #2b4a7a; }
.club { color: #93a89b; font-size: 12px; margin-left: 8px; }
.pos { font-size: 10px; font-weight: 800; border: 1px solid; border-radius: 6px; padding: 1px 6px; margin-left: 8px; }
.tbl-wrap { overflow-x: auto; }
table.tbl { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: 13px; }
.tbl th { color: #93a89b; font-size: 10px; text-transform: uppercase; letter-spacing: .09em;
  text-align: left; padding: 8px 10px; border-bottom: 1px solid #2c4636; white-space: nowrap; }
.tbl td { padding: 9px 10px; border-bottom: 1px solid rgba(44,70,54,.45); white-space: nowrap; }
.tbl tr:hover td { background: rgba(46,139,95,.09); }
.bar { background: #16241c; border-radius: 4px; height: 6px; width: 110px; overflow: hidden; display: inline-block; vertical-align: middle; }
.bar i { display: block; height: 6px; border-radius: 4px; }
.num { font-weight: 700; }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 5px; }
.tile { height: 100%; }
.t-label { color: #93a89b; font-size: 11px; text-transform: uppercase; letter-spacing: .1em; margin-bottom: 8px; }
.t-row { display: flex; align-items: center; gap: 10px; margin: 6px 0; }
.t-val { min-width: 64px; font-weight: 800; font-size: 17px; font-variant-numeric: tabular-nums; }
.t-own { color: #f0a63c; } .t-sq { color: #4f8df9; }
.win::after { content: " ✓"; color: #3fae6a; font-size: 12px; }
.t-legend { color: #93a89b; font-size: 11px; margin-top: 6px; }
.stack { display: flex; height: 16px; border-radius: 8px; overflow: hidden; border: 1px solid #2c4636; }
.stack i { display: block; height: 100%; }
.fx { display: inline-block; border: 1px solid #2c4636; border-radius: 10px; padding: 7px 12px;
  margin: 4px 6px 0 0; font-size: 12px; background: rgba(16,27,20,.55); }
.fx b { color: #efe7d7; } .fx span { color: #93a89b; }
.empty { border-style: dashed; color: #93a89b; }
.empty b { color: #efe7d7; display: block; margin-bottom: 4px; }
.mini { display: flex; gap: 14px; flex-wrap: wrap; }
.mini .card { flex: 1 1 220px; }
.mini-xp { font-size: 26px; font-weight: 800; color: #efe7d7; }
@media (max-width: 900px) { .cap { flex-direction: column; align-items: flex-start; }
  .cap-xp { font-size: 40px; } .hero-title { font-size: 22px; } .hero-count { font-size: 26px; } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def H(s):
    return html.escape(str(s))


def fmt(v, nd=2, dash="—"):
    if v is None:
        return dash
    try:
        f = float(v)
    except (TypeError, ValueError):
        return dash
    if math.isnan(f):
        return dash
    return f"{f:.{nd}f}"


def dig(d, *ks, default=None):
    for k in ks:
        if not isinstance(d, dict):
            return default
        d = d.get(k)
    return d if d is not None else default


def bar(val, vmax, color):
    pct = 0.0
    try:
        if val is not None and vmax and vmax > 0 and not math.isnan(float(val)):
            pct = max(2.0, min(100.0, float(val) / vmax * 100.0))
    except (TypeError, ValueError):
        pass
    return f'<span class="bar"><i style="width:{pct:.0f}%;background:{color}"></i></span>'


def empty(title, why):
    st.markdown(f'<div class="card empty"><b>{H(title)}</b><span>{H(why)}</span></div>',
                unsafe_allow_html=True)


def sec(title):
    st.markdown(f'<h2 class="sec">{title}</h2>', unsafe_allow_html=True)


def _rerun():
    fn = getattr(st, "rerun", None) or getattr(st, "experimental_rerun", None)
    if fn:
        fn()


@st.cache_data(ttl=300, show_spinner=False)
def load_boot():
    p = DATA / "latest" / "bootstrap.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8-sig"))


@st.cache_data(ttl=300, show_spinner=False)
def load_xp(gw):
    p = DATA / "xp" / f"gw{gw:02d}.csv"
    if not p.exists():
        return None
    return pd.read_csv(p, encoding="utf-8-sig")


@st.cache_data(ttl=300, show_spinner=False)
def load_snapshot(gw):
    d = DATA / "forecasts" / f"gw{gw:02d}"
    files = sorted(d.glob("forecast_*.json")) if d.exists() else []
    if not files:
        return None, None
    return json.loads(files[-1].read_text(encoding="utf-8-sig")), files[-1].name


@st.cache_data(ttl=300, show_spinner=False)
def load_summary():
    p = DATA / "backtest" / "backtest_summary.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8-sig"))


@st.cache_data(ttl=300, show_spinner=False)
def load_rows(gw):
    p = DATA / "backtest" / f"gw{gw:02d}_rows.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, encoding="utf-8-sig")
    for c in ("own_expected_points", "sq_expected_points", "actual_points_gw"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


@st.cache_data(ttl=300, show_spinner=False)
def load_fixtures(gw):
    p = DATA / "latest" / "fixtures.json"
    if not p.exists():
        return []
    fx = json.loads(p.read_text(encoding="utf-8-sig"))
    return sorted([f for f in fx if f.get("event") == gw],
                  key=lambda f: f.get("kickoff_time") or "")


def health_label(pipe, fresh):
    probs = (pipe.get("health") or {}).get("problems") or []
    if probs:
        return "проблема конвейера: " + "; ".join(probs[:2])
    return "свежие данные" if fresh else "данные подостыли — проверь Actions"


@st.cache_data(ttl=60, show_spinner=False)
def pipeline_info():
    info = {"crons": [], "archives": 0, "last_snap": None, "last_dt": None, "exams": [], "health": None}
    hist = DATA / "history"
    if hist.exists():
        info["archives"] = len(list(hist.glob("live_gw*.json")))
    yml = ROOT / ".github" / "workflows" / "collect.yml"
    if yml.exists():
        for c in re.findall(r'cron:\s*"([^"]+)"', yml.read_text(encoding="utf-8-sig")):
            parts = c.split()
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                msk_h = (int(parts[1]) + 3) % 24
                info["crons"].append(f"{msk_h:02d}:{int(parts[0]):02d}")
    info["crons"] = sorted(set(info["crons"]))
    fc = DATA / "forecasts"
    names = [p.name for p in fc.rglob("forecast_*.json")] if fc.exists() else []
    if names:
        last = max(names)
        info["last_snap"] = last
        m = re.search(r"forecast_(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})-(\d{2})Z", last)
        if m:
            info["last_dt"] = datetime.fromisoformat(
                f"{m.group(1)}T{m.group(2)}:{m.group(3)}:{m.group(4)}+00:00")
    s = load_summary()
    if s:
        info["exams"] = dig(s, "aggregate", "gameweeks", default=[]) or []
    hp = DATA / "latest" / "pipeline_health.json"
    if hp.exists():
        try:
            info["health"] = json.loads(hp.read_text(encoding="utf-8-sig"))
        except Exception:
            info["health"] = {"problems": ["pipeline_health.json не читается"]}
    return info


@st.cache_data(ttl=300, show_spinner=False)
def build_frame(gw):
    xp, boot = load_xp(gw), load_boot()
    if xp is None or boot is None:
        return None
    els = {e["id"]: e for e in boot.get("elements", [])}
    shorts = {t["id"]: t.get("short_name") or t.get("name") for t in boot.get("teams", [])}
    snap, _ = load_snapshot(gw)
    sqm = {}
    if snap:
        for p in snap.get("players", []):
            sq = p.get("sideline_quant") or {}
            om = p.get("own_model") or {}
            sqm[p["fpl_id"]] = {"sq_xp": sq.get("xp_gw"),
                                "own_mins": om.get("expected_minutes_gw"),
                                "conf": om.get("confidence_label", "")}

    def f(v):
        try:
            v = float(v)
            return None if math.isnan(v) else v
        except (TypeError, ValueError):
            return None

    rows = []
    for r in xp.to_dict("records"):
        pid = int(r["fpl_id"])
        e = els.get(pid, {})
        s = sqm.get(pid, {})
        price = f(e.get("now_cost"))
        rows.append({
            "fpl_id": pid, "name": r.get("web_name") or e.get("web_name", "?"),
            "short": shorts.get(e.get("team"), ""), "pos": r.get("pos", "?"),
            "opp": r.get("opponents", ""), "xP": f(r.get("xP")),
            "minutes": f(s.get("own_mins")) or f(r.get("minutes_sq")),
            "p_start": f(r.get("p_start")), "p60": f(r.get("p60")),
            "src": r.get("rate_source") or "", "sq_xp": f(s.get("sq_xp")),
            "conf": s.get("conf", ""),
            "price": price / 10.0 if price is not None else None,
            "own_pct": f(e.get("selected_by_percent")),
            "status": e.get("status", "a"), "news": e.get("news") or "",
            "chance": e.get("chance_of_playing_next_round"),
            "xp_goals": f(r.get("xp_goals")), "xp_cs": f(r.get("xp_cs")),
            "xp_app": f(r.get("xp_app")), "xg90": f(r.get("xg90")),
        })
    df = pd.DataFrame(rows)
    df["delta"] = df["xP"] - df["sq_xp"]
    return df


def player_cell(r):
    pc = POS_C.get(r["pos"], MUTED)
    return (f'<b>{H(r["name"])}</b><span class="club">{H(r["short"])}</span>'
            f'<span class="pos" style="color:{pc};border-color:{pc}">{H(r["pos"])}</span>')


def src_dot(s):
    if s == "markstats":
        return f'<span class="dot" style="background:{GREEN}" title="MarkStats per-90"></span>MS'
    if s == "fpl_fallback":
        return f'<span class="dot" style="background:{VIOLET}" title="Fallback FPL + сжатие (A6)"></span>FB'
    return "—"


def render_ranking(df, diag=False):
    vmax = float(df["xP"].max()) if len(df) else 1.0
    head = ["#", "Игрок", "xP v2", "", "SQ", "Δ", "Мин", "Старт", "£", "Own%", "Источник"]
    if diag:
        head += ["Голы", "CS", "Выход", "xG90"]
    th = "".join(f"<th>{H(h)}</th>" for h in head)
    body = []
    for i, r in enumerate(df.to_dict("records"), 1):
        d = r["delta"]
        dcol = GREEN if (d is not None and not math.isnan(d) and d >= 0) else RED
        ds = fmt(d) if d is not None and not math.isnan(d) else "—"
        st_pct = f'{r["p_start"]*100:.0f}%' if r["p_start"] is not None else "—"
        cells = [f'<td>{i}</td>', f"<td>{player_cell(r)}</td>",
                 f'<td class="num" style="color:{AMBER}">{fmt(r["xP"])}</td>',
                 f"<td>{bar(r['xP'], vmax, 'linear-gradient(90deg,#2e8b5f,#f0a63c)')}</td>",
                 f'<td style="color:{BLUE}">{fmt(r["sq_xp"])}</td>',
                 f'<td style="color:{dcol}">{ds}</td>',
                 f"<td>{fmt(r['minutes'], 0)}</td>", f"<td>{st_pct}</td>",
                 f"<td>{fmt(r['price'], 1)}</td>", f"<td>{fmt(r['own_pct'], 1)}</td>",
                 f"<td>{src_dot(r['src'])}</td>"]
        if diag:
            cells += [f"<td>{fmt(r['xp_goals'])}</td>", f"<td>{fmt(r['xp_cs'])}</td>",
                      f"<td>{fmt(r['xp_app'])}</td>", f"<td>{fmt(r['xg90'])}</td>"]
        body.append("<tr>" + "".join(cells) + "</tr>")
    st.markdown(f'<div class="card tbl-wrap"><table class="tbl"><thead><tr>{th}</tr></thead>'
                f'<tbody>{"".join(body)}</tbody></table></div>', unsafe_allow_html=True)


def main():
    boot = load_boot()
    xp_dir = DATA / "xp"
    gws = sorted(int(p.stem[2:]) for p in xp_dir.glob("gw*.csv")) if xp_dir.exists() else []
    if not gws:
        sec("Центр управления")
        empty("Нет расчётов xP", "Появятся после python tools/xp_model.py --data-dir data "
              "или ближайшего прогона робота.")
        return
    default_gw = None
    if boot:
        default_gw = next((e["id"] for e in boot.get("events", []) if e.get("is_next")), None)
    if default_gw not in gws:
        default_gw = max(gws)

    with st.sidebar:
        st.markdown("### 🎛 Пульт")
        gw = st.selectbox("Тур", gws, index=gws.index(default_gw),
                          format_func=lambda g: f"GW{g}", key="gw_sel")
        sort_by = st.selectbox("Сортировка", ["xP ↓", "SQ xP ↓", "Δ own−SQ ↓", "Минуты ↓", "Цена ↑"],
                               key="sort_sel")
        src = st.selectbox("Источник ставок", ["Все", "MarkStats", "Fallback FPL"], key="src_sel")
        field_only = st.checkbox("Только полевые", value=True, key="field_tgl")
        min_start = st.slider("Мин. вероятность старта", 0.0, 1.0, 0.60, 0.05, key="start_sl")
        max_own = st.slider("Ownership дифференциалов ≤, %", 1.0, 30.0, 10.0, 0.5, key="own_sl")
        top_n = st.number_input("Размер шорт-листа", 5, 30, 10, 1, key="topn_num")
        diag = st.checkbox("Диагностика компонентов xP", value=False, key="diag_tgl")
        c1, c2 = st.columns(2)
        if c1.button("⟳ Обновить", use_container_width=True):
            st.cache_data.clear()
            _rerun()
        if c2.button("Сброс", use_container_width=True):
            for k in ("gw_sel", "sort_sel", "src_sel", "field_tgl", "start_sl",
                      "own_sl", "topn_num", "diag_tgl"):
                st.session_state.pop(k, None)
            _rerun()
        st.caption("Фильтры применяются мгновенно · кэш 5 мин · ⟳ сбрасывает кэш")

    now = datetime.now(timezone.utc)
    dl = None
    if boot:
        ev = next((e for e in boot.get("events", []) if e["id"] == gw), None)
        if ev and ev.get("deadline_time"):
            dl = datetime.fromisoformat(ev["deadline_time"].replace("Z", "+00:00"))
    if dl:
        rem = (dl - now).total_seconds()
        count = f"{int(rem//3600)} ч {int(rem%3600//60):02d} мин" if rem > 0 else "дедлайн прошёл"
        dl_text = dl.astimezone(MSK).strftime("%d.%m %H:%M") + " МСК"
    else:
        count, dl_text = "—", "дедлайн неизвестен"
    pipe = pipeline_info()
    fresh = (pipe["last_dt"] and (now - pipe["last_dt"]).total_seconds() < 26 * 3600
             and not ((pipe.get("health") or {}).get("problems")))
    pulse_col = GREEN if fresh else AMBER
    last_txt = pipe["last_dt"].astimezone(MSK).strftime("%d.%m %H:%M") + " МСК" if pipe["last_dt"] else "—"
    st.markdown(
        f'<div class="hero"><div><div class="hero-tag">FPL Intelligence · центр управления</div>'
        f'<div class="hero-title">Gameweek {gw} · решение по повязке</div>'
        f'<div class="hero-sub">дедлайн {H(dl_text)}</div></div>'
        f'<div><div class="hero-tag">до дедлайна</div><div class="hero-count">{H(count)}</div>'
        f'<div class="hero-sub"><span class="pulse" style="background:{pulse_col}"></span>'
        f'данные: {H(last_txt)}</div></div></div>', unsafe_allow_html=True)

    df = build_frame(gw)

    sec("🏆 Капитанский стол <i>· канон: полевые, старт ≥ 60%</i>")
    if df is None:
        empty(f"Нет data/xp/gw{gw:02d}.csv", "Запусти xp_model или дождись робота.")
    else:
        canon = df[(df["pos"] != "GKP") & df["xP"].notna()
                   & (df["p_start"].fillna(0) >= 0.6)].sort_values("xP", ascending=False)
        if canon.empty:
            empty("Кандидатов нет", "Ни один полевой не проходит порог старта 60%.")
        else:
            cap = canon.iloc[0]
            sq_vals = df["sq_xp"].dropna()
            agree = None
            if cap["sq_xp"] is not None and not math.isnan(cap["sq_xp"]) and len(sq_vals):
                rank = int((sq_vals > cap["sq_xp"]).sum()) + 1
                agree = rank <= 3
            chips = []
            if agree is True:
                chips.append('<span class="chip ok">SQ согласен: их топ-3</span>')
            elif agree is False:
                chips.append('<span class="chip warn">расхождение с SQ — проверь новости</span>')
            r12 = load_rows(12)
            if gw != 12 and r12 is not None and r12["own_expected_points"].notna().any():
                t1 = r12.sort_values("own_expected_points", ascending=False).iloc[0]
                a1 = t1["actual_points_gw"]
                chips.append(f'<span class="chip info">экзамен GW12: №1 {H(t1["web_name"])} → '
                             f'{fmt(a1,0)} ({fmt(a1*2,0)} с повязкой)</span>')
            if cap["news"]:
                chips.append(f'<span class="chip bad">⚠ {H(cap["news"][:90])}</span>')
            st.markdown(
                f'<div class="card cap"><div><div class="cap-tag">капитан GW{gw} · наш №1</div>'
                f'<div class="cap-name">{H(cap["name"])}<span class="club">{H(cap["short"])}</span>'
                f'<span class="pos" style="color:{POS_C.get(cap["pos"],MUTED)};'
                f'border-color:{POS_C.get(cap["pos"],MUTED)}">{H(cap["pos"])}</span></div>'
                f'<div class="cap-opp">vs {H(cap["opp"])} · старт '
                f'{fmt((cap["p_start"] or 0)*100,0)}% · {fmt(cap["minutes"],0)} мин · {H(cap["conf"])}</div>'
                f'<div>{"".join(chips)}</div></div>'
                f'<div><div class="cap-xp">{fmt(cap["xP"])}</div><div class="cap-sub">xP v2</div>'
                f'<div class="cap-sq">SQ {fmt(cap["sq_xp"])}</div></div></div>',
                unsafe_allow_html=True)
            mini = []
            for _, r in canon.iloc[1:3].iterrows():
                mini.append(f'<div class="card"><div class="cap-tag">запасной вариант</div>'
                            f'<div style="font-weight:800;font-size:17px">{H(r["name"])}'
                            f'<span class="club">{H(r["short"])}</span></div>'
                            f'<div class="mini-xp">{fmt(r["xP"])} <span style="color:{BLUE};'
                            f'font-size:13px">SQ {fmt(r["sq_xp"])}</span></div>'
                            f'<div class="cap-opp">vs {H(r["opp"])} · {fmt(r["minutes"],0)} мин</div></div>')
            if mini:
                st.markdown(f'<div class="mini">{"".join(mini)}</div>', unsafe_allow_html=True)

    sec("🧪 Экзамен модели <i>· прогноз vs факт, архив бэктеста</i>")
    summary = load_summary()
    if summary is None:
        empty("Бэктест ещё пуст", "Робот считает его автоматически после каждого тура (cron 11:30/12:30 МСК).")
    else:
        agg = summary.get("aggregate", {})
        gws_done = agg.get("gameweeks", [])
        st.caption(f"Отработанные туры: {', '.join('GW'+str(g) for g in gws_done) or '—'} · "
                   "очки сравниваются на общих игроках (intersection) — честно")
        po = dig(agg, "points", "own_intersection", "mae")
        ps = dig(agg, "points", "sideline_quant_intersection", "mae")
        mo = dig(agg, "minutes", "own", "mae")
        ms = dig(agg, "minutes", "sideline_quant", "mae")
        so = dig(agg, "starts", "own", "brier")
        ss = dig(agg, "starts", "sideline_quant", "brier")
        ro = dig(agg, "points", "own_intersection", "rmse")
        rs = dig(agg, "points", "sideline_quant_intersection", "rmse")

        def tile(label, own, sq, legend="own / SQ · меньше — лучше"):
            mx = max(own or 0, sq or 0) or 1
            wo = own is not None and sq is not None and own <= sq
            ws = own is not None and sq is not None and sq < own
            return (f'<div class="card tile"><div class="t-label">{H(label)}</div>'
                    f'<div class="t-row"><span class="t-val t-own{" win" if wo else ""}">{fmt(own)}</span>'
                    f'{bar(own, mx, AMBER)}</div>'
                    f'<div class="t-row"><span class="t-val t-sq{" win" if ws else ""}">{fmt(sq)}</span>'
                    f'{bar(sq, mx, BLUE)}</div>'
                    f'<div class="t-legend">{H(legend)}</div></div>')

        c1, c2, c3, c4 = st.columns(4)
        c1.markdown(tile("Очки · RMSE (общие)", ro, rs, "цель — среднее: сумма очков за сезон"), unsafe_allow_html=True)
        c2.markdown(tile("Очки · MAE", po, ps, "медианная метрика · второстепенная"), unsafe_allow_html=True)
        c3.markdown(tile("Минуты · MAE", mo, ms), unsafe_allow_html=True)
        c4.markdown(tile("Старты · Brier", so, ss), unsafe_allow_html=True)
        pb_o = dig(agg, "points", "own_intersection", "bias")
        pb_s = dig(agg, "points", "sideline_quant_intersection", "bias")
        st.markdown(
            f'<span class="chip warn">own bias {fmt(pb_o)} · цель 0</span>'
            f'<span class="chip sq">SQ bias {fmt(pb_s)}</span>', unsafe_allow_html=True)

        segs = dig(agg, "segments", "by_position", default={}) or {}
        rows_html = []
        for pos in ("FWD", "MID", "DEF", "GKP"):
            s = segs.get(pos, {})
            n = dig(s, "counts", "points_intersection", default=0)
            o = dig(s, "points", "own_intersection", "mae")
            q = dig(s, "points", "sideline_quant_intersection", "mae")
            pc = POS_C[pos]
            if not n:
                rows_html.append(
                    f'<tr><td><span class="pos" style="color:{pc};border-color:{pc}">{pos}</span></td>'
                    f'<td>n=0</td><td colspan="4" style="color:{MUTED}">нет покрытия в этом экзамене '
                    f'(A6-fallback добавлен позже)</td></tr>')
                continue
            mx = max(o or 0, q or 0) or 1
            rows_html.append(
                f'<tr><td><span class="pos" style="color:{pc};border-color:{pc}">{pos}</span></td>'
                f'<td>n={n}</td>'
                f'<td class="num" style="color:{AMBER}">{fmt(o)}</td><td>{bar(o,mx,AMBER)}</td>'
                f'<td class="num" style="color:{BLUE}">{fmt(q)}</td><td>{bar(q,mx,BLUE)}</td></tr>')
        st.markdown(
            '<div class="card tbl-wrap" style="margin-top:10px"><table class="tbl"><thead><tr>'
            "<th>Позиция</th><th>Выборка</th><th>own MAE</th><th></th><th>SQ MAE</th><th></th>"
            f'</tr></thead><tbody>{"".join(rows_html)}</tbody></table></div>',
            unsafe_allow_html=True)

        r12 = load_rows(12)
        if r12 is not None and r12["own_expected_points"].notna().any():
            top_o = r12.dropna(subset=["own_expected_points"]).sort_values(
                "own_expected_points", ascending=False).head(10)
            top_q = r12.dropna(subset=["sq_expected_points"]).sort_values(
                "sq_expected_points", ascending=False).head(10)
            ao, aq = top_o["actual_points_gw"].mean(), top_q["actual_points_gw"].mean()
            hits = "".join(
                f'<span class="chip {"ok" if (r["actual_points_gw"] or 0) >= 8 else "info"}">'
                f'{H(r["web_name"])} → {fmt(r["actual_points_gw"],0)}</span>'
                for _, r in top_o.iterrows())
            win = "ok" if ao >= aq else "warn"
            st.markdown(
                f'<div class="card" style="margin-top:10px"><div class="t-label">капитанский экзамен GW12</div>'
                f'<span class="chip {win}">средний факт топ-10 own: {fmt(ao,1)}</span>'
                f'<span class="chip sq">топ-10 SQ: {fmt(aq,1)}</span>'
                f'<div style="margin-top:6px">{hits}</div></div>', unsafe_allow_html=True)

    sec("📡 Покрытие модели <i>· допущение A6</i>")
    if df is None or boot is None:
        empty("Покрытие неизвестно", "Нужны bootstrap.json и xP CSV.")
    else:
        total = len(boot.get("elements", []))
        covered = int(df["xP"].notna().sum())
        n_ms = int((df["src"] == "markstats").sum())
        n_fb = int((df["src"] == "fpl_fallback").sum())
        w_ms = n_ms / total * 100 if total else 0
        w_fb = n_fb / total * 100 if total else 0
        st.markdown(
            f'<div class="card"><div class="t-label">xP посчитан у {covered} из {total} игроков</div>'
            f'<div class="stack"><i style="width:{w_ms:.1f}%;background:{GREEN}"></i>'
            f'<i style="width:{w_fb:.1f}%;background:{VIOLET}"></i></div>'
            f'<div style="margin-top:8px"><span class="chip ok">● MarkStats per-90: {n_ms}</span>'
            f'<span class="chip" style="color:{VIOLET};border-color:#5b3a6b">● FPL fallback (A6): {n_fb}</span>'
            f'<span class="chip info">сжатие к априору: минуты/(минуты+450)</span></div>'
            f'<div class="t-legend" style="margin-top:6px">экзамен очков: MarkStats-часть {n_ms} игроков · '
            f'A6-fallback ({n_fb}) ещё не экзаменован — первый замер после тура, снятого с A6</div></div>',
            unsafe_allow_html=True)

    sec("📊 Рейтинг xP <i>· фильтры пульта слева</i>")
    if df is None:
        empty("Нет данных рейтинга", f"data/xp/gw{gw:02d}.csv отсутствует.")
    else:
        fdf = df[df["xP"].notna()].copy()
        if field_only:
            fdf = fdf[fdf["pos"] != "GKP"]
        if src == "MarkStats":
            fdf = fdf[fdf["src"] == "markstats"]
        elif src == "Fallback FPL":
            fdf = fdf[fdf["src"] == "fpl_fallback"]
        fdf = fdf[fdf["p_start"].fillna(0) >= min_start]
        smap = {"xP ↓": ("xP", False), "SQ xP ↓": ("sq_xp", False), "Δ own−SQ ↓": ("delta", False),
                "Минуты ↓": ("minutes", False), "Цена ↑": ("price", True)}
        col, asc = smap[sort_by]
        fdf = fdf.sort_values(col, ascending=asc, na_position="last")
        st.caption(f"Проходят фильтры: {len(fdf)} игроков · показаны топ-{int(top_n)}")
        if fdf.empty:
            empty("Пусто под эти фильтры", "Ослабь порог старта или верни источник «Все».")
        else:
            render_ranking(fdf.head(int(top_n)), diag=diag)
            export_cols = ["fpl_id", "name", "short", "pos", "opp", "xP", "sq_xp", "delta",
                           "minutes", "p_start", "price", "own_pct", "src"]
            st.download_button("⬇ Экспорт CSV (весь отфильтрованный срез)",
                               fdf[export_cols].to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"xp_gw{gw}_srez.csv", mime="text/csv",
                               use_container_width=True)

        sec(f"🕵 Дифференциалы <i>· ownership ≤ {fmt(max_own,1)}%</i>")
        dif = df[df["xP"].notna() & (df["own_pct"].fillna(100) <= max_own)
                 & (df["p_start"].fillna(0) >= min_start)]
        if field_only:
            dif = dif[dif["pos"] != "GKP"]
        dif = dif.sort_values("xP", ascending=False).head(int(top_n))
        if dif.empty:
            empty("Дифференциалов нет", "Подними порог ownership или опусти порог старта — "
                  "модель видит ротационников через fallback.")
        else:
            vmax = float(dif["xP"].max())
            rows_html = []
            for i, r in enumerate(dif.to_dict("records"), 1):
                rows_html.append(
                    f'<tr><td>{i}</td><td>{player_cell(r)}</td>'
                    f'<td class="num" style="color:{AMBER}">{fmt(r["xP"])}</td>'
                    f"<td>{bar(r['xP'], vmax, 'linear-gradient(90deg,#5b1f66,#f0a63c)')}</td>"
                    f'<td style="color:{BLUE}">{fmt(r["sq_xp"])}</td>'
                    f'<td>{fmt(r["own_pct"],1)}%</td><td>£{fmt(r["price"],1)}</td>'
                    f'<td>{fmt(r["minutes"],0)}</td><td>{H(r["opp"])}</td><td>{src_dot(r["src"])}</td></tr>')
            st.markdown(
                '<div class="card tbl-wrap"><table class="tbl"><thead><tr>'
                "<th>#</th><th>Игрок</th><th>xP</th><th></th><th>SQ</th><th>Own%</th><th>£</th>"
                "<th>Мин</th><th>Соперник</th><th>Источник</th>"
                f'</tr></thead><tbody>{"".join(rows_html)}</tbody></table></div>',
                unsafe_allow_html=True)

        sec("⚠ Радар рисков <i>· новости FPL по значимым игрокам</i>")
        top_ids = set(df.sort_values("xP", ascending=False).head(30)["fpl_id"])
        risk = df[(df["news"] != "") & ((df["own_pct"].fillna(0) >= 8) | df["fpl_id"].isin(top_ids))]
        if risk.empty:
            st.markdown('<span class="chip ok">✓ свежих новостей по топ-игрокам нет</span>',
                        unsafe_allow_html=True)
        else:
            chips = []
            for _, r in risk.iterrows():
                ch = r["chance"]
                bad = ch is not None and ch < 75
                cls = "bad" if bad else "warn"
                chs = f"{ch}%" if ch is not None else "?"
                chips.append(f'<span class="chip {cls}"><b>{H(r["name"])}</b> · {chs} · '
                             f'{H(r["news"][:90])}</span>')
            st.markdown("".join(chips), unsafe_allow_html=True)

    sec(f"📅 Календарь GW{gw}")
    fx = load_fixtures(gw)
    if not fx or boot is None:
        empty("Матчи не найдены", "fixtures.json отсутствует или тур пуст.")
    else:
        names = {t["id"]: t.get("short_name") or t["name"] for t in boot.get("teams", [])}
        chips = []
        for f in fx:
            ko = f.get("kickoff_time")
            when = "✓ сыгран" if f.get("finished") else (
                datetime.fromisoformat(ko.replace("Z", "+00:00")).astimezone(MSK).strftime("%d.%m %H:%M")
                if ko else "—")
            chips.append(f'<span class="fx"><b>{H(names.get(f.get("team_h"),"?"))}</b>'
                         f' — <b>{H(names.get(f.get("team_a"),"?"))}</b> <span>{H(when)}</span></span>')
        st.markdown("".join(chips), unsafe_allow_html=True)

    sec("🤖 Конвейер <i>· робот автономен</i>")
    crons = " / ".join(pipe["crons"]) + " МСК" if pipe["crons"] else "расписание не найдено"
    exams = ", ".join("GW" + str(g) for g in pipe["exams"]) or "пока нет"
    dot = f'<span class="pulse" style="background:{GREEN if fresh else AMBER}"></span>'
    st.markdown(
        f'<div class="card"><div>{dot}<b>{health_label(pipe, fresh)}</b>'
        f'<span class="club">последний снимок {H(last_txt)}</span></div>'
        f'<div style="margin-top:8px"><span class="chip info">cron: {H(crons)}</span>'
        f'<span class="chip ok">архив туров: {pipe["archives"]}</span>'
        f'<span class="chip sq">экзамены: {H(exams)}</span>'
        f'<span class="chip warn">lock FPL: 09:00 London, берём по готовности матчей</span></div></div>',
        unsafe_allow_html=True)

    st.caption("xP v2 · A6: MarkStats per-90, fallback FPL со сжатием · бенчмарк Sideline Quant "
               "(CC BY 4.0, sidelinequant.com) · страница читает только data/, боевые файлы не меняются")


main()
