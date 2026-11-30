# FPL Intelligence — контекст сессии (обновлено 01.12.2026)
Назначение: передача контекста между чатами. Новый чат читает этот файл целиком и продолжает работу.

## 1. Окружение
- Рабочая копия: C:\Users\Vladi\Desktop\fpl-intelligence (git-клон приватного репо Lomzik-mog/fpl-intelligence)
- Собственный venv: .venv (Python 3.12.10, pandas 2.3.3). Команды: & .\.venv\Scripts\python.exe ...
- Старая ZIP-папка fpl-intelligence-main УСТАРЕЛА, не использовать
- PowerShell 5.1: многострочный python -c не работает; паттерн — here-string в временный .py, запуск, Remove-Item. Закрывающий '@ — строго в первом столбце. Кириллица в stderr даёт косметический NativeCommandError; ориентир — exit-код и OK/FAIL
- FPL API с машины пользователя заблокирован (403): свежие данные только через робота GitHub Actions; ассистент читает FPL API облачным web_extractor
- Дашборд: & .\.venv\Scripts\python.exe -m streamlit run dashboard.py -> localhost:8501
- player_map.csv лежит В КОРНЕ (не data/); dashboard.py и xp_model.py имеют fallback на корень. НЕ копировать в data/

## 2. Робот (collect.yml)
- Cron UTC: 05:00 / 08:30 / 09:30 / 12:00 = МСК 08:00 / 11:30 / 12:30 / 15:00. Ручной запуск: Actions -> collect -> Run workflow (main)
- Шаги: unittest -> collect.py -> fetch_sideline_quant -> build_minutes_projection -> xp_model.py --data-dir data --top 5 -> validate_data -> actuals -> backtest -> forecast_archive -> commit (git add data)
- ready-by-fixtures: live тура берётся, когда все матчи finished=True и дедлайн прошёл, БЕЗ ожидания флага event.finished
- run_backtest_pipeline.py: refresh двух последних туров каждый прогон (провизорные -> финальные)
- Правило FPL 2026/27: lock очков 09:00 UK на следующий день после последнего матча тура; флаг finished запаздывает на часы — верим матчам, не флагу
- Прогон без изменений печатает "no changes" и не создаёт коммит — это норма

## 3. Модель xP v2 (допущение A6)
- MarkStats per-90 + fallback FPL со сжатием к позиционному априору; бенчмарк Sideline Quant (CC BY 4.0)
- Покрытие 674/675 (1 пустой xP). rate_source: markstats 243, fpl_fallback 432
- Выход: data/xp/gw{gw:02d}.csv (utf-8-sig). Колонки: fpl_id, web_name, team, pos, opponents, minutes_sq, p_start, p60, xg90, xa90, rate_source, xp_goals, xp_assists, xp_cs, xp_saves, xp_conceded, xp_cards, xp_app, xP, p_cs_avg
- Имена клубов всегда из bootstrap: {t[id]: t[name]}. НЕ хардкодить id: в 2026/27 они сдвинуты (15 = Man City, 17 = Newcastle)
- TEAM_ALIAS для стыковки с MarkStats: C. Palace, Coventry, Hull, Ipswich, Nottm Forest -> полные имена FPL

## 4. Дашборд v0.9.0
- dashboard.py (главная) + pages: command_center (капитанский стол, экзамен модели, покрытие, пайплайн, риски), captaincy (селектор GW), backtest, xp_v2
- Бэктест экзаменует модель автоматически после каждого тура

## 5. Владение данными
- data/ принадлежит роботу. Локальные прогоны — только отладка
- Перед git pull, если локально менялись файлы data/: git stash push -- <пути> либо git checkout -- data. Иначе pull падает с "local changes would be overwritten"

## 6. Статус
- ВЫПОЛНЕНО: расчёт xP в workflow. Подтверждено коммитом fpl-bot 7a5f752 (data/xp/gw13.csv), прогон зелёный
- ВЫПОЛНЕНО: ready-by-fixtures — actuals GW11/GW12 обновлены при event.finished=false
- Наблюдение: forecast-снапшот ~30k строк на прогон, bootstrap_daily +675 строк на прогон. Следить за размером репо
- Следующее: экзамен модели за GW12 на финальных очках, капитанский стол и трансферы на GW13

## 7. Календарь
- GW12: все 10 матчей finished, последний — Arsenal 2:2 Man City, 29.11 16:30 UTC
- GW13: дедлайн 01.12.2026 18:30 UTC = 21:30 МСК
- GW14: дедлайн 05.12.2026 11:00 UTC = 14:00 МСК