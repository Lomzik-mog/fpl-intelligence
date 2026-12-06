"""xP v2 · Рейтинги — кто наберёт очки в туре. Источник минут: Sideline Quant."""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

try:
    import plotly.graph_objects as go
    HAS_PLOTLY = True
except Exception:
    HAS_PLOTLY = False

st.set_page_config(page_title="xP v2 · FPL Intelligence", page_icon="🎯", layout="wide")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "tools"))
import xp_model as xm
import minutes_source as msrc

OWN = "#34d399"; SQ = "#60a5fa"; AMBER = "#fbbf24"; VIOLET = "#a78bfa"; RED = "#f87171"; GREY = "#94a3b8"
POS_COLOR = {"GKP": AMBER, "DEF": SQ, "MID": OWN, "FWD": "#e879f9"}
COMP = [("xp_goals", "Голы", OWN), ("xp_assists", "Ассисты", SQ), ("xp_cs", "CS", VIOLET),
        ("xp_saves", "Сейвы", AMBER), ("xp_app", "Выход", GREY),
        ("xp_conceded", "Пропущ.", RED), ("xp_cards", "Карточки", "#fb923c")]

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Unbounded:wght@700;900&family=Manrope:wght@400;600;800&family=JetBrains+Mono:wght@500;700&display=swap');
[data-testid="stAppViewContainer"]{background:radial-gradient(1100px 700px at 88% -12%,rgba(96,165,250,.12),transparent 60%),radial-gradient(900px 650px at -8% 108%,rgba(52,211,153,.08),transparent 55%),linear-gradient(180deg,#160a20 0%,#0f0716 100%);font-family:'Manrope','Segoe UI',system-ui,sans-serif;}
[data-testid="stHeader"]{background:transparent;}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#1d1029 0%,#130a1d 100%);border-right:1px solid rgba(167,139,250,.16);}
[data-testid="stSidebar"] label,[data-testid="stSidebar"] p{color:#cbb8dd !important;}
.block-container{padding-top:1.4rem;padding-bottom:3rem;max-width:1320px;}
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-track{background:#170d22}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#6d28d9,#3b0a45);border-radius:8px;border:2px solid #170d22}
.xp-hero{position:relative;overflow:hidden;padding:24px 28px;border-radius:18px;border:1px solid rgba(167,139,250,.25);background:linear-gradient(115deg,rgba(63,0,72,.95),rgba(34,12,52,.96) 52%,rgba(12,20,44,.94));margin-bottom:16px;}
.xp-over{font-size:11px;letter-spacing:.22em;color:#b9a8c9;font-weight:800;margin-bottom:8px;}
.xp-h1{font-family:'Unbounded';font-size:clamp(22px,3vw,34px);font-weight:900;color:#f6f1fb;margin:0 0 8px;}
.xp-h1 em{font-style:normal;background:linear-gradient(90deg,#34d399,#60a5fa);-webkit-background-clip:text;background-clip:text;color:transparent;}
.xp-sub{color:#cbb8dd;font-size:13.5px;margin:0 0 12px;max-width:720px;}
.xp-badges{display:flex;gap:10px;flex-wrap:wrap;}
.xp-badge{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);font-size:12px;font-weight:800;color:#efe7f7;}
.xp-dot{width:9px;height:9px;border-radius:50%;display:inline-block;}
.xp-sec{margin:24px 0 12px;}
.xp-kick{font-size:11px;letter-spacing:.2em;font-weight:800;color:#a78bfa;}
.xp-sec h2{font-family:'Unbounded';font-size:19px;font-weight:700;color:#f2ecf7;margin:4px 0 2px;}
.xp-sec p{color:#a595bb;font-size:13px;margin:0;}
.xp-podium{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;}
.xp-card{border:1px solid rgba(167,139,250,.22);border-top:3px solid var(--mc,#8b5cf6);border-radius:14px;background:linear-gradient(165deg,rgba(58,20,80,.55),rgba(20,9,30,.92));padding:16px 18px;transition:transform .18s ease;}
.xp-card:hover{transform:translateY(-3px);}
.xp-rank{font-size:11px;font-weight:800;letter-spacing:.16em;color:#9d8bb3;}
.xp-name{font-family:'Unbounded';font-size:18px;font-weight:700;color:#f2ecf7;margin:6px 0 2px;}
.xp-team{font-size:12px;color:#a595bb;margin-bottom:10px;}
.xp-xp{font-family:'JetBrains Mono',monospace;font-size:34px;font-weight:700;color:var(--mc,#34d399);line-height:1;}
.xp-comp{font-size:11.5px;color:#b9a8c9;margin-top:10px;line-height:1.6;}
.xp-note{border:1px solid rgba(251,191,36,.4);background:rgba(251,191,36,.08);border-radius:12px;padding:10px 14px;color:#fde68a;font-size:12.5px;margin:0 0 14px;}
[data-testid="stDataFrame"]{border:1px solid rgba(167,139,250,.18);border-radius:12px;overflow:hidden;}
[data-testid="stExpander"]{border:1px solid rgba(167,139,250,.20);border-radius:12px;background:rgba(255,255,255,.02);}
.stDownloadButton>button{background:linear-gradient(135deg,#7c3aed,#4c1d95) !important;border:1px solid rgba(196,181,253,.5) !important;color:#fff !important;border-radius:10px !important;font-weight:800 !important;}
"""
st.markdown("<style>" + CSS + "</style>", unsafe_allow_html=True)


@st.cache_data(ttl=600, show_spinner="Считаю xP v2…")
def load():
    df, gw, err = xm.build_xp(DATA)
    if err:
        return None, gw, err, {}
    sq_xp = {}
    found = msrc.latest_snapshot(DATA, gw)
    if found:
        for r in (found[2].get("players") or []):
            sq = r.get("sideline_quant")
            if isinstance(sq, dict) and sq.get("xp_gw") is not None:
                sq_xp[r.get("fpl_id")] = sq["xp_gw"]
    df["xp_sq"] = df["fpl_id"].map(sq_xp)
    return df, gw, None, sq_xp


df, gw, err, _ = load()
if err:
    st.warning(f"xP не посчитан: {err}")
    st.stop()

have = int(df["xP"].notna().sum())
have_minutes = int(df["minutes_sq"].notna().sum()) if "minutes_sq" in df.columns else 0
st.markdown(
    '<div class="xp-hero"><div class="xp-over">FPL INTELLIGENCE · EXPECTED POINTS v2</div>'
    '<h1 class="xp-h1">Кто наберёт очки: <em>прогноз на тур</em></h1>'
    '<p class="xp-sub">Голы и ассисты — MarkStats per-90 × минуты Sideline Quant. Сухие матчи — Пуассон из командных xG/xGA. Сейвы и карточки — FPL. Бонус и defcon — Sideline Quant. Каждый компонент виден отдельно.</p>'
    f'<div class="xp-badges"><span class="xp-badge"><i class="xp-dot" style="background:#34d399"></i>GW{gw} · предматчевый снимок</span>'
    f'<span class="xp-badge"><i class="xp-dot" style="background:#60a5fa"></i>минуты: SQ {have_minutes}/{len(df)}</span>'
    f'<span class="xp-badge"><i class="xp-dot" style="background:#fbbf24"></i>xP: {have}/{len(df)}</span></div></div>',
    unsafe_allow_html=True)
missing = len(df) - have
if missing:
    st.markdown(
        f'<div class="xp-note">⚠️ У {missing} игроков нет продвинутой статистики MarkStats — их xP = пусто, а не ноль. Это честно: модель не выдумывает очки для тех, о ком нет данных.</div>',
        unsafe_allow_html=True)

ranked = df.dropna(subset=["xP"]).sort_values("xP", ascending=False)

# ---------- Подиум ----------
st.markdown('<div class="xp-sec"><span class="xp-kick">ПОДИУМ</span><h2>🏆 Топ-3 тура</h2></div>', unsafe_allow_html=True)
cards = []
for i, (_, r) in enumerate(ranked.head(3).iterrows()):
    c = POS_COLOR.get(r["pos"], OWN)
    comp = " · ".join(f"{label} {r[key]:.2f}" for key, label, _ in COMP if pd.notna(r[key]) and abs(r[key]) > 0.005)
    cards.append(f'<div class="xp-card" style="--mc:{c}"><div class="xp-rank">#{i+1} · {r["pos"]} · {r["team"]}</div>'
                 f'<div class="xp-name">{r["web_name"]}</div><div class="xp-team">vs {r["opponents"]} · {r["minutes_sq"]:.0f} мин (SQ)</div>'
                 f'<div class="xp-xp">{r["xP"]:.2f}</div><div class="xp-comp">{comp}</div></div>')
st.markdown('<div class="xp-podium">' + "".join(cards) + '</div>', unsafe_allow_html=True)

# ---------- Раскладка топ-15 ----------
st.markdown('<div class="xp-sec"><span class="xp-kick">РАСКЛАДКА</span><h2>🧱 Из чего складывается xP · топ-15</h2><p>Штрафы (пропущенные, карточки) уходят вниз</p></div>', unsafe_allow_html=True)
top = ranked.head(15)
if HAS_PLOTLY:
    fig = go.Figure()
    for key, label, color in COMP:
        vals = top[key].fillna(0).tolist()
        if any(abs(v) > 0.005 for v in vals):
            fig.add_trace(go.Bar(name=label, x=top["web_name"].tolist(), y=vals, marker_color=color,
                                 hovertemplate="%{x} · " + label + ": %{y:.2f}<extra></extra>"))
    fig.update_layout(barmode="relative", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Manrope, Segoe UI, sans-serif", color="#cbb8dd", size=12),
                      height=380, margin=dict(l=8, r=8, t=30, b=8), bargap=.3,
                      legend=dict(orientation="h", y=1.12, x=0),
                      yaxis=dict(gridcolor="rgba(255,255,255,0.06)", title="очки"),
                      xaxis=dict(gridcolor="rgba(0,0,0,0)"))
    st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
else:
    st.dataframe(top[["web_name"] + [k for k, _, _ in COMP] + ["xP"]], width='stretch')

# ---------- Фильтры ----------
st.sidebar.markdown("### 🎛 Фильтры рейтинга")
poss = st.sidebar.multiselect("Позиции", ["GKP", "DEF", "MID", "FWD"], default=["GKP", "DEF", "MID", "FWD"])
teams = ["Все"] + sorted(df["team"].dropna().unique().tolist())
team = st.sidebar.selectbox("Клуб", teams)
q = st.sidebar.text_input("Поиск по имени", "", placeholder="Salah…")
minm = st.sidebar.slider("Мин. минуты (SQ)", 0, 90, 0)
only_xp = st.sidebar.checkbox("Только с xP", value=True)
show_sq = st.sidebar.checkbox("Сравнить с xP от SQ", value=True)

d = ranked.copy() if only_xp else df.copy()
if poss:
    d = d[d["pos"].isin(poss)]
if team != "Все":
    d = d[d["team"] == team]
if q.strip():
    d = d[d["web_name"].astype(str).str.contains(q.strip(), case=False, na=False, regex=False)]
d = d[d["minutes_sq"].fillna(0) >= minm]
d = d.sort_values("xP", ascending=False, na_position="last")

# ---------- Таблица ----------
st.markdown(f'<div class="xp-sec"><span class="xp-kick">РЕЙТИНГ</span><h2>📋 Все игроки · GW{gw}</h2><p>Найдено: {len(d)}</p></div>', unsafe_allow_html=True)
cols = ["web_name", "team", "pos", "opponents", "minutes_sq", "p60", "xg90", "xa90",
        "xp_goals", "xp_assists", "xp_cs", "xp_saves", "xp_app", "xp_conceded", "xp_cards", "xP"]
names = ["Имя", "Клуб", "Поз", "Соперник", "Мин SQ", "P60", "xG90", "xA90",
         "Голы", "Ассисты", "CS", "Сейвы", "Выход", "Пропущ.", "Карточки", "xP"]
if show_sq:
    cols += ["xp_sq"]; names += ["xP SQ"]
show = d[cols].copy()
show.columns = names
for c in names[4:]:
    show[c] = pd.to_numeric(show[c], errors="coerce").round(2)
show = show.fillna("—")


def style_xp(s):
    styles = pd.DataFrame("", index=s.index, columns=s.columns)
    for idx, v in s["xP"].items():
        try:
            f = float(v)
        except Exception:
            styles.loc[idx, "xP"] = "color:#8b7a9e"; continue
        if f >= 4: css = "color:#34d399;font-weight:800"
        elif f >= 3: css = "color:#9ae6c3;font-weight:700"
        elif f >= 2: css = "color:#e6dcf2"
        else: css = "color:#9d8bb3"
        styles.loc[idx, "xP"] = css
    if "Поз" in s.columns:
        for idx, v in s["Поз"].items():
            styles.loc[idx, "Поз"] = f"color:{POS_COLOR.get(v, '#cbb8dd')};font-weight:800"
    return styles


st.dataframe(show.style.apply(style_xp, axis=None), width='stretch', height=520)
st.download_button("⬇ Скачать CSV (отфильтровано)", data=d.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"xp_v2_gw{gw}.csv", mime="text/csv")

# ---------- Разбор игрока ----------
st.markdown('<div class="xp-sec"><span class="xp-kick">МИКРОСКОП</span><h2>🔬 Разбор одного игрока</h2></div>', unsafe_allow_html=True)
pick = st.selectbox("Игрок", ranked["web_name"].tolist(), index=0)
row = ranked[ranked["web_name"] == pick].iloc[0]
c1, c2 = st.columns([1, 2])
with c1:
    st.markdown(f"**{row['web_name']}** · {row['pos']} · {row['team']} · vs {row['opponents']}")
    st.metric("xP v2", f"{row['xP']:.2f}")
    st.caption(f"Минуты SQ: {row['minutes_sq']:.1f} · P старта: {row['p_start']:.2f} · P60: {row['p60']:.2f}")
    if pd.notna(row.get("p_cs_avg")):
        st.caption(f"Средняя P(CS): {row['p_cs_avg']:.2f}")
    if pd.notna(row.get("xp_sq")):
        delta = row["xP"] - row["xp_sq"]
        st.caption(f"xP от SQ: {row['xp_sq']:.2f} · расхождение: {delta:+.2f}")
with c2:
    if HAS_PLOTLY:
        labels = [label for _, label, _ in COMP]
        vals = [float(row[k]) if pd.notna(row[k]) else 0.0 for k, _, _ in COMP]
        wf = go.Figure(go.Waterfall(
            x=labels + ["xP"], y=vals + [float(row["xP"])],
            measure=["relative"] * len(vals) + ["total"],
            connector=dict(line=dict(color="rgba(255,255,255,.2)")),
            increasing=dict(marker=dict(color=OWN)), decreasing=dict(marker=dict(color=RED)),
            totals=dict(marker=dict(color=VIOLET))))
        wf.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                         font=dict(family="Manrope, Segoe UI, sans-serif", color="#cbb8dd", size=12),
                         height=300, margin=dict(l=8, r=8, t=20, b=8),
                         yaxis=dict(gridcolor="rgba(255,255,255,0.06)"))
        st.plotly_chart(wf, width='stretch', config={"displayModeBar": False})
    else:
        st.dataframe(pd.DataFrame({"Компонент": [l for _, l, _ in COMP],
                                   "Очки": [row[k] for k, _, _ in COMP]}), width='stretch')

with st.expander("📐 Допущения модели (явные, проверяются бэктестом)"):
    st.markdown("- **A1**: xG/xGA MarkStats — ставки за 90 минут\n- **A2**: в DGW минуты SQ делятся поровну между матчами\n- **A3**: home/away-факторы 1.10/0.95\n- **A4**: сейвы и карточки — сезонные per-90 из FPL\n- **A5**: пенальтисты не учитываются (нет данных)\n- Бонусные очки (BPS) пока не моделируются — xP слегка занижен у топ-перформеров")
st.caption("xP v2 · минуты: Sideline Quant (основной) · наша minutes-v0.1 в теневом режиме · сравнение моделей после 8 туров")
