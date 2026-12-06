import csv, json, os, urllib.request, datetime

UA = {"User-Agent": "Mozilla/5.0"}
FPL = "https://fantasy.premierleague.com/api"
MS = "https://markstats.club/static"
L, S = "England-Premier-League", "2026-2027"
today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

for d in ["data/latest", "data/history", "data/markstats"]:
    os.makedirs(d, exist_ok=True)

def get(url, timeout=90):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def fetch(url, path, optional=False):
    for a in range(3):
        try:
            b = get(url)
            open(path, "wb").write(b)
            print("OK  ", path, len(b), "bytes")
            return b
        except Exception as e:
            print("try", a + 1, "FAIL", url, str(e)[:80])
    if optional:
        print("SKIP", path)
        return None
    raise SystemExit("FATAL: cannot fetch " + url)

MAIN = [
    (FPL + "/bootstrap-static/", "data/latest/bootstrap.json"),
    (FPL + "/fixtures/", "data/latest/fixtures.json"),
    ("https://www.football-data.co.uk/mmz4281/2627/E0.csv", "data/latest/odds_E0.csv"),
    (MS + "/pl_perf_" + L + "_" + S + ".csv", "data/markstats/pl_perf_latest.csv"),
    (MS + "/team_perf_" + L + "_" + S + ".csv", "data/markstats/team_perf_latest.csv"),
    (MS + "/team_table_" + L + "_" + S + ".csv", "data/markstats/team_table_latest.csv"),
    (MS + "/table_odds_" + L + "_" + S + ".csv", "data/markstats/table_odds_latest.csv"),
    (MS + "/matches_" + L + "_" + S + ".json", "data/markstats/matches_latest.json"),
    (MS + "/europe_rating_history.csv", "data/markstats/europe_rating_history.csv"),
]
for u, p in MAIN:
    fetch(u, p)

for u, p in [
    (MS + "/match_shots_" + L + "_" + S + ".json", "data/markstats/match_shots_latest.json"),
    (MS + "/match_players_" + L + "_" + S + ".json", "data/markstats/match_players_latest.json"),
    (MS + "/pl_similar_" + L + "_" + S + ".json", "data/markstats/pl_similar_latest.json"),
]:
    fetch(u, p, optional=True)

boot = json.load(open("data/latest/bootstrap.json", encoding="utf-8"))
cur = [e for e in boot["events"] if e.get("is_current")]
gw = cur[0]["id"] if cur else min(e["id"] for e in boot["events"] if not e.get("finished"))
fetch(FPL + "/event/" + str(gw) + "/live/", "data/latest/live_current.json")
print("current GW:", gw)

fin = [e["id"] for e in boot["events"] if e.get("finished")]
if fin:
    gwf = max(fin)
    fetch(FPL + "/event/" + str(gwf) + "/live/", "data/history/live_gw" + str(gwf) + ".json")
    print("last finished GW saved:", gwf)

# Ready-by-fixtures: все матчи тура сыграны -> берём live, не дожидаясь флага finished (lock FPL 09:00 UK)
fx_all = json.loads(open("data/latest/fixtures.json", encoding="utf-8").read())
fx_by_event = {}
for f in fx_all:
    ev = f.get("event")
    if ev:
        fx_by_event.setdefault(ev, []).append(bool(f.get("finished")))
now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
for e in boot["events"]:
    gid = e["id"]
    if gid > gw or e.get("deadline_time", "9999") > now_iso:
        continue
    states = fx_by_event.get(gid, [])
    if states and all(states):
        lp = "data/history/live_gw" + str(gid) + ".json"
        if not os.path.exists(lp):
            fetch(FPL + "/event/" + str(gid) + "/live/", lp, optional=True)
            print("ready-by-fixtures live_gw" + str(gid))

# Бэкфилл пропущенных туров. Раньше этот цикл стоял ВНУТРИ цикла по турам
# выше и проверял все завершённые туры заново на каждой итерации
# (14×14 проверок за прогон). Здесь достаточно одного прохода.
for g in fin:
    if g == gwf:
        continue
    p = "data/history/live_gw" + str(g) + ".json"
    if not os.path.exists(p):
        fetch(FPL + "/event/" + str(g) + "/live/", p, optional=True)
        print("backfilled live_gw" + str(g))

hist = "data/history/bootstrap_daily.csv"
write_head = not os.path.exists(hist)
with open(hist, "a", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    if write_head:
        w.writerow(["date", "id", "web_name", "team", "pos", "price", "points",
                    "minutes", "starts", "ep_next", "status", "news",
                    "sel_pct", "tr_in", "tr_out"])
    for p in boot["elements"]:
        w.writerow([today, p["id"], p["web_name"], p["team"], p["element_type"],
                    p["now_cost"], p["total_points"], p["minutes"], p["starts"],
                    p["ep_next"], p["status"], p["news"], p["selected_by_percent"],
                    p["transfers_in_event"], p["transfers_out_event"]])
print("DONE, players:", len(boot["elements"]))
