# FPL Intelligence — контекст сессии (обновлено 01.12.2026, вечер МСК)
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
- Порядок шагов: unittest -> collect -> fetch_sideline_quant -> build_minutes -> archive_forecast -> xp_model -> validate -> actuals -> backtest -> pipeline_health -> commit
- ВАЖНО: archive теперь идёт ДО xp_model, чтобы xP сразу считался по свежему снимку с компонентами.
- ready-by-fixtures: live тура берётся, когда все матчи finished=True и дедлайн прошёл, БЕЗ ожидания флага event.finished
- run_backtest_pipeline.py: refresh двух последних туров каждый прогон (провизорные -> финальные)
- Правило FPL 2026/27: lock очков 09:00 UK на следующий день после последнего матча тура; верим матчам, не флагу.
- Pipeline health: tools/pipeline_health.py запускается всегда (if: always) и пишет data/latest/pipeline_health.json. Это гарантирует коммит даже при "no changes" и делает тихую поломку видимой в дашборде.

## 3. Модель xP v2 (допущение A6)
- MarkStats per-90 + fallback FPL со сжатием к позиционному априору; бенчмарк Sideline Quant (CC BY 4.0)
- Покрытие 674/675. rate_source: markstats 243, fpl_fallback 432
- Выход: data/xp/gw{gw:02d}.csv (utf-8-sig). Колонки включают xp_bonus и xp_defcon (из SQ).
- Имена клубов всегда из bootstrap: {t[id]: t[name]}. НЕ хардкодить id: в 2026/27 они сдвинуты (15 = Man City, 17 = Newcastle)
- TEAM_ALIAS для стыковки с MarkStats: C. Palace, Coventry, Hull, Ipswich, Nottm Forest -> полные имена FPL
- Пороговые очки: сейвы и пропущенные голы считаются через E[floor(G/k)] (функция e_floor_poisson), а не линейным делением.
- КОНСТАНТЫ: HOME_ADV=1.10, AWAY_ADV=0.95 (h/a=1.1579). Калибровка 01.12.2026 по 120 матчам дала MLE h/a=1.2802, но бутстрэп 95% ДИ [1.0240..1.5807] накрывает текущее значение. Подгонка ухудшает предсказание гостевых сухарей. Решение: константы сохранены, пересмотр после 20+ туров.
- ПРИОРИТЕТ ИСТОЧНИКОВ: PRIMARY = sideline_quant для минут, стартов, бонуса и defcon. Теневой режим own_model сохраняется для бэктеста, но в xP не подмешивается.

## 4. Дашборд v0.9.0
- dashboard.py (главная) + pages: command_center, captaincy, backtest, xp_v2
- Экзамен модели: заглавные метрики — RMSE и bias (цель: среднее, так как в FPL максимизируется сумма очков). MAE оставлена как второстепенная "медианная метрика".
- xp_v2.py: latest_snapshot теперь вызывается с привязкой к gw, чтобы не показывать минуты чужого тура.
- Индикатор свежести в command_center читает pipeline_health.json и краснеет, если есть проблемы конвейера.

## 5. Владение данными
- data/ принадлежит роботу. Локальные прогоны — только отладка.
- Перед git pull, если локально менялись файлы data/: git checkout -- data/ или git stash.

## 6. Статус и календарь
- ВЫПОЛНЕНО: расчёт xP в workflow, ready-by-fixtures, пороговые очки, компоненты в снимке, health-чек, привязка снимков к GW.
- ПЕРВЫЙ ПОЛНЫЙ ЭКЗАМЕН НОВОЙ МОДЕЛИ: пт 04.12.2026, 12:30 МСК (после lock GW13). Включает все 674 игрока, вратарей и атрибуцию по компонентам.
- GW13: дедлайн 01.12.2026 18:30 UTC = 21:30 МСК.