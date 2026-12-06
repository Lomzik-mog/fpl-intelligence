"""Единая карта соответствия названий клубов между источниками.

Проблема, которую решает модуль: до 06.12.2026 алиасы были продублированы
в четырёх местах (xp_model.TEAM_ALIAS, validate_data.py, dashboard.py,
tools/validate_data.py) с разным набором записей. Это давало молчаливые
пропуски клубов и NaN в расчётах (например Crystal Palace).

Единая точка правды: сопоставление по НОРМАЛИЗОВАННОМУ имени, а не по
жёсткому словарю. Нормализация убирает регистр, пунктуацию, апострофы и
диакритику, поэтому "Nott'm Forest" == "Nottm Forest" == "Nottingham Forest"
автоматически, без ручных алиасов.

Источники названий (проверено 06.12.2026):
  - FPL bootstrap teams[].name: "Nott'm Forest", "Spurs", "Man Utd", "Crystal Palace"
  - MarkStats team_perf_latest.csv "Team": "Nottm Forest", "Spurs", "Man Utd", "C. Palace",
    "Coventry", "Hull", "Ipswich"
  - football-data.co.uk odds_E0.csv: "Nott'm Forest", "Tottenham", "Man United",
    "Crystal Palace", "Coventry", "Hull", "Ipswich"
"""
from __future__ import annotations

import re
import unicodedata

# Явные алиасы нужны только там, где нормализация не помогает:
# названия исторически разные, а не просто по-разному записаны.
# Ключ и значение — уже нормализованные имена.
_EXPLICIT_ALIASES = {
    # FPL "Spurs" <-> MarkStats "Spurs" <-> odds "Tottenham"
    "tottenham": "spurs",
    "tottenham hotspur": "spurs",
    # odds "Man United" <-> FPL/MarkStats "Man Utd"
    "man united": "man utd",
    # MarkStats "C. Palace" -> FPL "Crystal Palace"
    "c palace": "crystal palace",
    # Odds-файл пишет короткие названия без "City"/"Town"
    "coventry": "coventry city",
    "hull": "hull city",
    "ipswich": "ipswich town",
    # MarkStats "Nottm Forest" -> FPL "Nott'm Forest"
    "nottingham forest": "nottm forest",
    "nott m forest": "nottm forest",
}


def normalize(value: object) -> str:
    """Нормализовать название клуба для сравнения.

    Снимает диакритику, приводит к нижнему регистру, заменяет любые
    не-буквенно-цифровые символы на пробел и сжимает пробелы.
    """
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def canonical(value: object) -> str:
    """Каноническое имя клуба для склейки данных из разных источников."""
    key = normalize(value)
    return _EXPLICIT_ALIASES.get(key, key)


def build_lookup(names, source_label: str = "") -> dict[str, str]:
    """Построить {каноническое_имя: исходное_имя} из списка названий.

    Падает с понятной ошибкой, если два разных исходных названия
    схлопываются в один ключ — это признак ошибки в данных, а не
    повод для молчаливого выбора одного из них.
    """
    lookup: dict[str, str] = {}
    collisions: list[str] = []
    for name in names:
        key = canonical(name)
        if not key:
            continue
        if key in lookup and lookup[key] != name:
            collisions.append(f"{lookup[key]!r} / {name!r} -> {key!r}")
            continue
        lookup[key] = name
    if collisions:
        where = f" ({source_label})" if source_label else ""
        raise ValueError("Коллизия названий клубов" + where + ": " + "; ".join(collisions))
    return lookup


def match_all(reference_names, other_names, reference_label: str = "reference",
              other_label: str = "other") -> tuple[dict[str, str], list[str]]:
    """Сопоставить два набора названий клубов.

    Возвращает ({(ref_name, other_name)}, [несопоставленные ref_names]).
    Несопоставленные клубы возвращаются явно, чтобы вызывающий код мог
    показать их пользователю, а не тихо получить NaN.
    """
    ref_lookup = build_lookup(reference_names, reference_label)
    other_lookup = build_lookup(other_names, other_label)
    pairs: dict[str, str] = {}
    missing: list[str] = []
    for key, ref_name in ref_lookup.items():
        other_name = other_lookup.get(key)
        if other_name is None:
            missing.append(ref_name)
        else:
            pairs[ref_name] = other_name
    return pairs, missing
