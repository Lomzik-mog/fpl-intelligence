"""Настройки личного использования сервиса.

Правится руками, без кода. Все ограничения здесь — про то, что
ПОЛЬЗОВАТЕЛЬ не хочет видеть в рекомендациях, а не про возможности модели.
"""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

# Буквы, которые NFKD не раскладывает на базовую + диакритику.
_SPECIAL_CHARS = str.maketrans({
    "ø": "o", "æ": "ae", "ł": "l", "đ": "d", "ð": "d",
    "þ": "th", "ı": "i", "ß": "ss", "œ": "oe",
})

DEFAULTS = {
    # Игроки, которых нельзя рекомендовать к покупке ни при каких условиях.
    # Сравнение по нормализованному имени, поэтому "Haaland", "Холанд",
    # "E. Haaland" и "erling haaland" попадут в запрет одинаково.
    "exclude_buy": [
        "Erling Haaland",
    ],
    # Горизонт планирования по умолчанию.
    "horizon_gws": 5,
    # Сколько вариантов замены показывать по каждому слабому месту.
    "replacement_candidates": 5,
    # Не рекомендовать игроков дороже этой доли банка.
    # 1.0 — можно потратить весь банк.
    "max_share_of_bank": 1.0,
    # Штраф за замену сверх свободных. В FPL это фиксированные -4 очка.
    "hit_cost": 4,
}


def _norm(name):
    """Нормализация имени для сравнения запретов.

    Убирает инициалы, диакритику и регистр. "E. Haaland", "Haaland" и
    "ERLING HAALAND" должны попадать в один запрет, поэтому сравниваем
    ещё и по фамилии — последнему слову.
    """
    s = (name or "").strip().lower()
    # NFKD раскладывает большинство диакритики, но не Ø, Ł, Đ и подобные
    # буквы без разложения. Их заменяем явно, иначе "Ødegaard" и "Odegaard"
    # считались бы разными игроками.
    s = s.translate(_SPECIAL_CHARS)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    # Убираем инициалы вида "e. " в начале.
    if len(s) > 3 and s[1] in ". " and s[0].isalpha():
        s = s[2:].strip()
    s = " ".join(s.replace("-", " ").split())
    return s


def _surname(name):
    """Последнее слово имени — то, что FPL показывает в web_name."""
    parts = _norm(name).split()
    return parts[-1] if parts else ""


def load_config(path="config/personal.json"):
    """Читает личный конфиг, дополняя недостающее значениями по умолчанию."""
    cfg = json.loads(json.dumps(DEFAULTS))  # глубокая копия
    p = Path(path)
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            for k, v in raw.items():
                cfg[k] = v
            cfg["_source"] = str(p)
        except (OSError, ValueError) as exc:
            cfg["_error"] = f"конфиг не прочитан: {exc}"
    else:
        cfg["_source"] = "встроенные значения"
    names = cfg.get("exclude_buy") or []
    # Храним и полное имя, и фамилию: FPL в web_name пишет "Haaland",
    # а пользователь в конфиге — "Erling Haaland".
    cfg["_excluded_norm"] = {_norm(x) for x in names}
    cfg["_excluded_surname"] = {_surname(x) for x in names if _surname(x)}
    return cfg


def is_excluded(name, cfg):
    """Запрещён ли игрок к покупке.

    Совпадение по полному имени или по фамилии. Фамилия нужна, потому что
    FPL показывает короткое имя, а в конфиге удобнее писать полное.
    """
    n = _norm(name)
    if not n:
        return False
    if n in cfg.get("_excluded_norm", set()):
        return True
    # Фамилия из web_name: последнее слово.
    return n.split()[-1] in cfg.get("_excluded_surname", set())
