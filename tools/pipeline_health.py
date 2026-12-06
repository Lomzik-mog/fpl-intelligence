"""Здоровье конвейера по артефактам, а не по кодам возврата.

ИСПРАВЛЕНО 06.12.2026. Две проблемы, из-за которых отчёт был бесполезен:

1. Ложный красный флаг. Проверка `ready_gws - exam_gws` сравнивала ВСЕ
   завершённые туры со списком в backtest_summary. Но архивные снимки
   до GW12 не существуют (архив появился позже), поэтому экзамен по
   турам 1..11 невозможен by design. Отчёт вечно писал "экзамен не
   отработал туры: 1..11" и маскировал настоящие поломки.

2. Не проверялась ЗАПОЛНЕННОСТЬ. `xp/gw15.csv` существовал, но содержал
   0 непустых xP — health при этом молчал. Именно это скрыло поломку
   фида Sideline Quant на GW14-GW15.

Теперь: проверяем долю заполненных xP и свежесть фида SQ, а экзамен
считаем только по турам, для которых предматчевый снимок существует.
"""
from __future__ import annotations
import argparse, csv, json, re
from datetime import datetime, timezone
from pathlib import Path

# Минимальная доля игроков с непустым xP, ниже которой файл считаем пустым.
MIN_XP_FILL_RATIO = 0.90
# Допустимый возраст фида Sideline Quant (часы). Фид публикуется раз в сутки.
MAX_SQ_AGE_HOURS = 48


def _dt(s):
    if not s:
        return None
    t = str(s).strip().replace("Z", "+00:00")
    t = re.sub(r"T(\d{2})-(\d{2})-(\d{2})", r"T\1:\2:\3", t)
    try:
        d = datetime.fromisoformat(t)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _xp_fill_ratio(path: Path):
    """Доля строк с непустым xP. None, если файл не читается как CSV."""
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if not reader.fieldnames or "xP" not in reader.fieldnames:
                return None
            total = filled = 0
            for row in reader:
                total += 1
                value = (row.get("xP") or "").strip().lower()
                if value not in ("", "nan", "none", "null"):
                    try:
                        float(value)
                    except ValueError:
                        continue
                    filled += 1
    except Exception:
        return None
    return (filled / total) if total else None


def build_health(data_dir, now=None):
    d = Path(data_dir)
    now = now or datetime.now(timezone.utc)
    problems, checks = [], {}
    boot = _load(d / "latest" / "bootstrap.json") or {}
    events = boot.get("events") or []
    nxt = next((e for e in events if e.get("is_next")), None)
    next_gw = int(nxt["id"]) if nxt else None
    deadline = _dt(nxt.get("deadline_time")) if nxt else None
    checks["next_gw"] = next_gw
    if next_gw is None:
        problems.append("bootstrap: не найден is_next тур")
    snaps = {}
    fdir = d / "forecasts"
    if fdir.exists():
        for p in fdir.glob("gw*/*.json"):
            doc = _load(p)
            if not doc:
                problems.append("битый снимок: " + p.name)
                continue
            meta = doc.get("snapshot") if isinstance(doc.get("snapshot"), dict) else doc
            if meta.get("is_pre_match") is not True:
                continue
            gw, ts = meta.get("target_gw"), _dt(meta.get("generated_at_utc"))
            if gw is None or ts is None:
                continue
            cur = snaps.get(int(gw))
            if cur is None or ts > cur[0]:
                snaps[int(gw)] = (ts, p.name)
    last = max((v[0] for v in snaps.values()), default=None)
    age = (now - last).total_seconds() / 3600 if last else None
    checks["snapshot_gws"] = sorted(snaps)
    checks["last_snapshot_age_hours"] = round(age, 2) if age is not None else None
    if age is None:
        problems.append("нет ни одного предматчевого снимка")
    elif age > 26:
        problems.append("последний снимок старше 26 ч (%.1f)" % age)
    if next_gw is not None:
        has = next_gw in snaps
        checks["next_gw_snapshot"] = has
        if not has and deadline and (deadline - now).total_seconds() < 86400:
            problems.append("нет предматчевого снимка GW%d при дедлайне <24 ч" % next_gw)
        xp = d / "xp" / ("gw%02d.csv" % next_gw)
        checks["next_gw_xp_file"] = xp.exists()
        if has and not xp.exists():
            problems.append("снимок GW%d есть, а data/xp/gw%02d.csv нет" % (next_gw, next_gw))
        elif xp.exists():
            fill = _xp_fill_ratio(xp)
            checks["next_gw_xp_fill_ratio"] = round(fill, 4) if fill is not None else None
            if fill is None:
                problems.append("data/xp/gw%02d.csv нечитаем" % next_gw)
            elif fill < MIN_XP_FILL_RATIO:
                problems.append(
                    "data/xp/gw%02d.csv почти пустой: xP заполнен у %.1f%% игроков (порог %.0f%%)"
                    % (next_gw, fill * 100, MIN_XP_FILL_RATIO * 100)
                )

    # Свежесть и совпадение тура у фида Sideline Quant — главный источник
    # минут. Проверяем метаданные, а не только наличие файла.
    sq_meta = _load(d / "latest" / "sideline_quant_meta.json") or {}
    if sq_meta:
        sq_gw = sq_meta.get("gameweek")
        sq_gen = _dt(sq_meta.get("generated_at"))
        sq_age = (now - sq_gen).total_seconds() / 3600 if sq_gen else None
        checks["sideline_quant_gw"] = sq_gw
        checks["sideline_quant_age_hours"] = round(sq_age, 2) if sq_age is not None else None
        checks["sideline_quant_status"] = sq_meta.get("status")
        if sq_meta.get("status") == "unavailable":
            problems.append("фид Sideline Quant недоступен: свежий тур получить не удалось")
        elif sq_age is not None and sq_age > MAX_SQ_AGE_HOURS:
            problems.append("фид Sideline Quant старше %d ч (%.1f)" % (MAX_SQ_AGE_HOURS, sq_age))
        if next_gw is not None and sq_gw is not None and int(sq_gw) != int(next_gw):
            problems.append(
                "фид Sideline Quant на GW%s, а ожидается GW%d" % (sq_gw, next_gw)
            )
    fx = _load(d / "latest" / "fixtures.json") or []
    ready = set()
    for e in events:
        gid = int(e["id"])
        gf = [f for f in fx if f.get("event") == gid]
        dl = _dt(e.get("deadline_time"))
        if gf and all(f.get("finished") for f in gf) and dl and dl <= now:
            ready.add(gid)
    have = set()
    adir = d / "actuals"
    if adir.exists():
        for p in adir.glob("gw*/actuals_gw*.json"):
            m = re.search(r"actuals_gw(\d+)\.json$", p.name)
            if m:
                have.add(int(m.group(1)))
    summ = _load(d / "backtest" / "backtest_summary.json") or {}
    exams = [int(g) for g in ((summ.get("aggregate") or {}).get("gameweeks") or [])]
    checks["ready_gws"] = sorted(ready)
    checks["exam_gws"] = exams
    miss_a = sorted(ready - have)
    # Экзамен имеет смысл только для туров, где есть предматчевый снимок:
    # без неизменяемого снимка проверить прогноз нечем.
    examinable = ready & set(snaps)
    miss_e = sorted(examinable - set(exams))
    checks["examinable_gws"] = sorted(examinable)
    checks["exam_skipped_no_snapshot"] = sorted(ready - set(snaps))
    checks["actuals_missing"] = miss_a
    checks["exam_missing"] = miss_e
    if miss_a:
        problems.append("нет фактов для туров: " + ", ".join(str(g) for g in miss_a))
    if miss_e:
        problems.append("экзамен не отработал туры: " + ", ".join(str(g) for g in miss_e))
    return {"schema_version": 2, "generated_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ok": not problems, "problems": problems, "checks": checks}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--now-utc", default=None)
    a = ap.parse_args()
    try:
        rep = build_health(a.data_dir, _dt(a.now_utc) if a.now_utc else None)
    except Exception as exc:
        rep = {"schema_version": 1, "ok": False, "problems": ["health crashed: %s" % exc], "checks": {}}
    out = Path(a.data_dir) / "latest" / "pipeline_health.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("health ok" if rep["ok"] else "HEALTH PROBLEMS: " + "; ".join(rep["problems"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
