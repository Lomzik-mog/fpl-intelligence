# FPL Intelligence — контекст сессии (обновлено 30.11.2026, вечер МСК)
Назначение: передача контекста между чатами. Новый чат читает этот файл целиком и продолжает работу.

## 1. Окружение
- Рабочая копия: C:\Users\Vladi\Desktop\fpl-intelligence (git-клон приватного репо Lomzik-mog/fpl-intelligence)
- Собственный venv: .venv (Python 3.12.10, pandas 2.3.3). Команды: & .\.venv\Scripts\python.exe ...
- Git 2.56 установлен; синхронизация git pull / git push
- Старая ZIP-папка fpl-intelligence-main УСТАРЕЛА, не использовать
- PowerShell 5.1: многострочный python -c не работает; паттерн — here-string в временный .py (Set-Content -Encoding UTF8), запуск, Remove-Item. Кириллица в stderr даёт косметический NativeCommandError; ориентир — exit-код и OK/FAIL
- FPL API с машины пользователя заблокирован (403): свежие данные только через робота GitHub Actions; ассистент может читать FPL API облачным web_extractor
- Дашборд: & .\.venv\Scripts\python.exe -m streamlit run dashboard.py → localhost:8501
- player_map.csv в репо лежит В КОРНЕ (не data/); dashboard.py и xp_model.py имеют fallback на корень. НЕ копировать карту в data/ — застынет относительно обновлений робота

## 2. Робот (collect.yml, GitHub Actions)
- Cron UTC: 05:00 / 08:30 / 09:30 / 12:00 = МСК 08:00 / 11:30 / 12:30 / 15:00 (09:30 London: зимой GMT=09:30 UTC, летом BST=08:30 UTC, оба в расписании)
- Ручной запуск: Actions → collect → Run workflow (main)
- collect.py: bootstrap/fixtures/live_current; live последнего finished-тура; backfill пропущенных live_gw*; ready-by-fixtures — берёт live тура, у которого все матчи finished=True и дедлайн прошёл, НЕ дожидаясь флага event.finished
- run_backtest_pipeline.py: факты по готовности (флаг ИЛИ все матчи сыграны) + refresh двух последних туров каждый прогон (провизорные → финальные)
- Правило FPL 2026/27: lock очков 09:00 UK на следующий день после последнего матча тура; флаг finished запаздывает на часы — верим матчам, не флагу
- НЕ ВЫПОЛНЕНО (первая задача нового чата): в workflow нет шага расчёта xP. data/xp/g

cd C:\Users\Vladi\Desktop\fpl-intelligence
$ctx = @'
# FPL Intelligence — контекст сессии (обновлено 30.11.2026, вечер МСК)
Назначение: передача контекста между чатами. Новый чат читает этот файл целиком и продолжает работу.

## 1. Окружение
- Рабочая копия: C:\Users\Vladi\Desktop\fpl-intelligence (git-клон приватного репо Lomzik-mog/fpl-intelligence)
- Собственный venv: .venv (Python 3.12.10, pandas 2.3.3). Команды: & .\.venv\Scripts\python.exe ...
- Git 2.56 установлен; синхронизация git pull / git push
- Старая ZIP-папка fpl-intelligence-main УСТАРЕЛА, не использовать
- PowerShell 5.1: многострочный python -c не работает; паттерн — here-string в временный .py (Set-Content -Encoding UTF8), запуск, Remove-Item. Кириллица в stderr даёт косметический NativeCommandError; ориентир — exit-код и OK/FAIL
-_here-string закрывается символом '@ в самом начале строки, без отступа; длинная вставка в консоль может обрезаться
- FPL API с машины пользователя заблокирован (403): свежие данные только через робота GitHub Actions; ассистент может читать FPL API облачным web_extractor
- Дашборд: & .\.venv\Scripts\python.exe -m streamlit run dashboard.py -> localhost:8501
- player_map.csv в репо лежит В КОРНЕ (не data/); dashboard.py и xp_model.py имеют fallback на корень. НЕ копировать карту в data/ — застынет относительно обновлений робота

## 2. Робот (collect.yml, GitHub Actions)
- Cron UTC: 05:00 / 08:30 / 09:30 / 12:00 = МСК 08:00 / 11:30 / 12:30 / 15:00 (09:30 London: зимой GMT=09:30 UTC, летом BST=08:30 UTC, оба в расписании)
- Ручной запуск: Actions -> collect -> Run workflow (main)
- collect.py: bootstrap/fixtures/live_current; live последнего finished-тура; backfill пропущенных live_gw*; ready-by-fixtures — берёт live тура, у которого все матчи finished=True и дедлайн прошёл, НЕ дожидаясь флага event.finished
- run_backtest_pipeline.py: факты по готовности (флаг ИЛИ все матчи сыграны) + refresh двух последних туров каждый прогон (провизорные -> финальные)
- Правило FPL 2026/27: lock очков 09:00 UK на следующий день после последнего матча тура; флаг finished запаздывает на часы — верим матчам, не флагу

## 3. Модель xP v2 (допущение A6)
- MarkStats per-90 + fallback FPL со сжатием к позиционному априору
- Покрытие 674/675 игроков; бенчмарк — Sideline Quant

## 4. Дашборд v0.9.0
- dashboard.py (главная) + страницы: command center (капитанский стол, экзамен модели, риски), captaincy (селектор GW), backtest, xp v2
- Бэктест экзаменует модель автоматически после каждого тура

## 5. НЕ ВЫПОЛНЕНО — первая задача нового чата
В collect.yml нет шага расчёта xP: файлы data/xp/gw*.csv робот не обновляет, xP считается только локально.
Нужно: добавить шаг расчёта xP в workflow после collect/backtest, включить data/xp в commit/push робота, проверить на ручном Run workflow.