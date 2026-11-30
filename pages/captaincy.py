"""Капитан и дифференциалы · FPL Intelligence."""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

try:
    import plotly.graph_objects as go
    HAS_PLOTLY = True
except Exception:
    HAS_PLOTLY = False

st.set_page_config(page_title="Капитан · FPL Intelligence", page_icon="👑", layout="wide")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "tools"))
import captaincy as cap

OWN = "#34d399"; SQ = "#60a5fa"; AMBER = "#fbbf24"; RED = "#f87171"; VIOLET = "#a78bfa"
POS_COLOR = {"GKP": AMBER, "DEF": SQ, "MID": OWN, "FWD": "#e879f9"}

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Unbounded:wght@700;900&family=Manrope:wght@400;600;800&family=JetBrains+Mono:wght@500;700&display=swap');
[data-testid="stAppViewContainer"]{background:radial-gradient(1100px 700px at 88% -12%,rgba(96,165,250,.12),transparent 60%),radial-gradient(900px 650px at -8% 108%,rgba(52,211,153,.08),transparent 55%),linear-gradient(180deg,#160a20 0%,#0f0716 100%);font-family:'Manrope','Segoe UI',system-ui,sans-serif;}
[data-testid="stHeader"]{background:transparent;}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#1d1029 0%,#130a1d 100%);border-right:1px solid rgba(167,139,250,.16);}
[data-testid="stSidebar"] label,[data-testid="stSidebar"] p{color:#cbb8dd !important;}
.block-container{padding-top:1.4rem;padding-bottom:3rem;max-width:1320px;}
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-track{background:#170d22}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#6d28d9,#3b0a45);border-radius:8px;border:2px solid #170d22}
.cap-hero{position:relative;overflow:hidden;padding:24px 28px;border-radius:18px;border:1px solid rgba(167,139,250,.25);background:linear-gradient(115deg,rgba(63,0,72,.95),rgba(34,12,52,.96) 52%,rgba(12,20,44,.94));margin-bottom:16px;}
.cap-over{font-size:11px;letter-spacing:.22em;color:#b9a8c9;font-weight:800;margin-bottom:8px;}
.cap-h1{font-family:'Unbounded';font-size:clamp(22px,3vw,34px);font-weight:900;color:#f6f1fb;margin:0 0 8px;}
.cap-h1 em{font-style:normal;background:linear-gradient(90deg,#34d399,#60a5fa);-webkit-background-clip:text;background-clip:text;color:transparent;}
.cap-sub{color:#cbb8dd;font-size:13.5px;margin:0 0 12px;max-width:720px;}
.cap-badges{display:flex;gap:10px;flex-wrap:wrap;}
.cap-badge{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);font-size:12px;font-weight:800;color:#efe7f7;}
.cap-dot{width:9px;height:9px;border-radius:50%;display:inline-block;}
.cap-sec{margin:24px 0 12px;}
.cap-kick{font-size:11px;letter-spacing:.2em;font-weight:800;color:#a78bfa;}
.cap-sec h2{font-family:'Unbounded';font-size:19px;font-weight:700;color:#f2ecf7;margin:4px 0 2px;}
.cap-sec p{color:#a595bb;font-size:13px;margin:0;}
.cap-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;}
.cap-card{border:1px solid rgba(167,139,250,.22);border-top:3px solid var(--mc,#8b5cf6);border-radius:14px;background:linear-gradient(165deg,rgba(58,20,80,.55),rgba(20,9,30,.92));padding:16px 18px;transition:transform .18s ease;}
.cap-card:hover{transform:translateY(-3px);}
.cap-rank{font-size:11px;font-weight:800;letter-spacing:.16em;color:#9d8bb3;}
.cap-name{font-family:'Unbounded';font-size:18px;font-weight:700;color:#f2ecf7;margin:6px 0 2px;}
.cap-team{font-size:12px;color:#a595bb;margin-bottom:10px;}
.cap-xp{font-family:'JetBrains Mono',monospace;font-size:34px;font-weight:700;color:var(--mc,#34d399);line-height:1;}
.cap-range{font-size:11.5px;color:#b9a8c9;margin-top:10px;line-height:1.6;}
.cap-risk{display:inline-block;padding:4px 10px;border-radius:999px;font-size:11px;font-weight:800;margin-top:8px;}
.cap-risk-low{color:#34d399;background:rgba(52,211,153,.12);border:1px solid rgba(52,211,153,.35);}
.cap-risk-mid{color:#fbbf24;background:rgba(251,191,36,.10);border:1px solid rgba(251,191,36,.35);}
.cap-risk-high{color:#f87171;background:rgba(248,113,113,.10);border:1px solid rgba(248,113,113,.30);}
.cap-note{border:1px solid rgba(251,191,36,.4);background:rgba(251,191,36,.08);border-radius:12px;padding:10px 14px;color:#fde68a;font-size:12.5px;margin:0 0 14px;}
.cap-vs{display:flex;gap:14px;flex-wrap:wrap;margin:14px 0;}
.cap-vs-card{flex:1;min-width:200px;border:1px solid rgba(167,139,250,.22);border-radius:12px;background:rgba(255,255,255,.03);padding:12px 14px;}
.cap-vs-label{font-size:10px;letter-spacing:.16em;font-weight:800;color:#9d8bb3;margin-bottom:6px;}
.cap-vs-value{font-family:'JetBrains Mono',monospace;font-size:20px;font-weight:700;color:#f2ecf7;}
[data-testid="stDataFrame"]{border:1px solid rgba(167,139,250,.18);border-radius:12px;overflow:hidden;}
.stDownloadButton>button{background:linear-gradient(135deg,#7c3aed,#4c1d95) !important;border:1px solid rgba(196,181,253,.5) !important;color:#fff !important;border-radius:10px !important;font-weight:800 !important;}
"""
st.markdown("<style>" + CSS + "</style>", unsafe_allow_html=True)


@st.cache_data(ttl=600, show_spinner="Считаю капитанов и дифференциалы…")
def load(target_gw=None):
    xp, gw, err = cap.load_xp_and_bootstrap(DATA, target_gw)
    if err:
        return None, None, err
    return xp, gw, None


# ---------- Селектор GW в sidebar ----------
try:
    default_gw = cap._detect_target_gw(DATA)
except Exception:
    default_gw = None

available_csvs = sorted((DATA / "xp").glob("gw*.csv")) if (DATA / "xp").exists() else []
gw_options = [int(p.stem[2:]) for p in available_csvs]
if default_gw and default_gw not in gw_options:
    gw_options.append(default_gw)
    gw_options.sort()

selected_gw = st.sidebar.selectbox(
    "Gameweek",
    options=gw_options if gw_options else [None],
    index=gw_options.index(default_gw) if default_gw in gw_options else 0,
    format_func=lambda x: f"GW{x}" if x else "—",
    help="Выбери тур для анализа"
)

xp, gw, err = load(selected_gw)
if err:
    st.warning(f"Данные не загружены: {err}")
    if not available_csvs:
        st.info("Нет файлов xP. Запусти расчёт xP v2 для текущего тура.")
    st.stop()

have = int(xp["xP"].notna().sum())
st.markdown(
    '<div class="cap-hero"><div class="cap-over">FPL INTELLIGENCE · РЕШЕНИЯ НА ТУР</div>'
    '<h1 class="cap-h1">Капитан и <em>дифференциалы</em></h1>'
    '<p class="cap-sub">Кого ставить с повязкой, кого брать «против поля». xP v2 + ownership + P(start).</p>'
    f'<div class="cap-badges"><span class="cap-badge"><i class="cap-dot" style="background:#34d399"></i>GW{gw}</span>'
    f'<span class="cap-badge"><i class="cap-dot" style="background:#60a5fa"></i>xP: {have}/674</span></div></div>',
    unsafe_allow_html=True)

# ---------- Капитаны ----------
st.markdown('<div class="cap-sec"><span class="cap-kick">КАПИТАНСТВО</span><h2>👑 Топ-5 капитанов</h2><p>Floor/ceiling — оценка риска. Риск = доля CS + неопределённость минут.</p></div>', unsafe_allow_html=True)

cap_df = cap.captaincy(xp, min_p_start=0.7, top_n=5)
if cap_df.empty:
    st.info("Нет игроков с P(start) ≥ 0.7")
else:
    cards = []
    for i, (_, r) in enumerate(cap_df.iterrows()):
        c = POS_COLOR.get(r["pos"], OWN)
        risk_cls = "cap-risk-low" if "низкий" in r["risk_label"] else ("cap-risk-mid" if "средний" in r["risk_label"] else "cap-risk-high")
        cards.append(
            f'<div class="cap-card" style="--mc:{c}">'
            f'<div class="cap-rank">#{i+1} · {r["pos"]} · {r["team"]}</div>'
            f'<div class="cap-name">{r["web_name"]}</div>'
            f'<div class="cap-team">vs {r["opponents"]} · {r["p_start"]:.0%} старт</div>'
            f'<div class="cap-xp">{r["xP"]:.2f}</div>'
            f'<div class="cap-range">Floor: {r["floor"]:.2f} · Ceiling: {r["ceiling"]:.2f}</div>'
            f'<div class="cap-risk {risk_cls}">{r["risk_label"]} · {r["ownership"]:.1f}% взяли</div>'
            f'</div>'
        )
    st.markdown('<div class="cap-grid">' + "".join(cards) + '</div>', unsafe_allow_html=True)

    # Сравнение с капитаном толпы
    crowd = xp[xp["ownership"] == xp["ownership"].max()].iloc[0] if not xp.empty else None
    if crowd is not None and crowd["web_name"] != cap_df.iloc[0]["web_name"]:
        st.markdown('<div class="cap-sec"><span class="cap-kick">КАПИТАН ТОЛПЫ</span><h2>👥 Самый популярный выбор</h2></div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="cap-vs">'
            f'<div class="cap-vs-card"><div class="cap-vs-label">ТОЛПА</div><div class="cap-vs-value">{crowd["web_name"]} · {crowd["ownership"]:.0f}%</div><div class="cap-range">xP: {crowd["xP"]:.2f}</div></div>'
            f'<div class="cap-vs-card"><div class="cap-vs-label">ТОП-1 МОДЕЛИ</div><div class="cap-vs-value">{cap_df.iloc[0]["web_name"]} · {cap_df.iloc[0]["ownership"]:.1f}%</div><div class="cap-range">xP: {cap_df.iloc[0]["xP"]:.2f}</div></div>'
            f'</div>',
            unsafe_allow_html=True)

# ---------- Дифференциалы ----------
st.markdown('<div class="cap-sec"><span class="cap-kick">ДИФФЕРЕНЦИАЛЫ</span><h2>🎯 Недооценённые игроки</h2><p>Diff Score = xP × (1 − ownership) × P(start). Ищем тех, кто даст очки, но их мало кто взял.</p></div>', unsafe_allow_html=True)

st.sidebar.markdown("### 🎛 Фильтры")
max_own = st.sidebar.slider("Макс. ownership (%)", 5, 30, 20)
min_p = st.sidebar.slider("Мин. P(start)", 0.3, 0.9, 0.5, 0.05)
poss = st.sidebar.multiselect("Позиции", ["GKP", "DEF", "MID", "FWD"], default=["GKP", "DEF", "MID", "FWD"])
max_price = st.sidebar.slider("Макс. цена (£m)", 4.0, 16.0, 16.0, 0.5)

diff_df = cap.differentials(xp, max_ownership=max_own, min_p_start=min_p, top_n=50)
if not poss:
    diff_df = diff_df.iloc[:0]
else:
    diff_df = diff_df[diff_df["pos"].isin(poss)]
diff_df = diff_df[diff_df["price"] <= max_price]

if diff_df.empty:
    st.info("Под фильтры никто не попал — ослабь параметры в сайдбаре.")
else:
    cols = ["web_name", "team", "pos", "opponents", "xP", "p_start", "ownership", "price", "diff_score"]
    names = ["Имя", "Клуб", "Поз", "Соперник", "xP", "P(start)", "Ownership %", "Цена £m", "Diff Score"]
    show = diff_df[cols].copy()
    show.columns = names
    for c in names[4:]:
        show[c] = pd.to_numeric(show[c], errors="coerce").round(2)
    show = show.fillna("—")

    def style_diff(s):
        styles = pd.DataFrame("", index=s.index, columns=s.columns)
        for idx, v in s["Diff Score"].items():
            try:
                f = float(v)
            except Exception:
                styles.loc[idx, "Diff Score"] = "color:#8b7a9e"; continue
            if f >= 3.5: css = "color:#34d399;font-weight:800"
            elif f >= 3.0: css = "color:#9ae6c3;font-weight:700"
            else: css = "color:#e6dcf2"
            styles.loc[idx, "Diff Score"] = css
        if "Поз" in s.columns:
            for idx, v in s["Поз"].items():
                styles.loc[idx, "Поз"] = f"color:{POS_COLOR.get(v, '#cbb8dd')};font-weight:800"
        return styles

    st.dataframe(show.style.apply(style_diff, axis=None), use_container_width=True, height=420)
    st.download_button("⬇ Скачать CSV (отфильтровано)", data=diff_df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"differentials_gw{gw}.csv", mime="text/csv")

st.caption("Капитан и дифференциалы · xP v2 · минуты: Sideline Quant · ownership: FPL API")
