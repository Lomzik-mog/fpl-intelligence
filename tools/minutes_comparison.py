"""Side-by-side comparison of FPL Intelligence and Sideline Quant minute forecasts.

This module measures agreement between two forecasts, not forecast accuracy.
Accuracy can only be assessed after comparing stored forecasts with actual minutes.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

CLOSE_MINUTES = 10.0
LARGE_GAP_MINUTES = 20.0
CLOSE_START_PP = 5.0
LARGE_START_PP = 15.0


def build_minutes_comparison(
    frame: pd.DataFrame,
    close_minutes: float = CLOSE_MINUTES,
    large_gap_minutes: float = LARGE_GAP_MINUTES,
    close_start_pp: float = CLOSE_START_PP,
    large_start_pp: float = LARGE_START_PP,
) -> pd.DataFrame:
    """Add comparable minute/start deltas without treating missing values as zero.

    A comparison is valid only when both models have a projection and both cover
    the same number of fixtures for that player's team in the target GW.
    Blank GWs are explicitly excluded from agreement statistics.
    """
    result = frame.copy()
    required = {
        "target_fixture_count",
        "expected_minutes_gw",
        "start_probability_per_fixture",
        "sq_fixture_count",
        "sq_e_mins_gw",
        "sq_p_start_mean",
    }
    missing = required - set(result.columns)
    if missing:
        raise ValueError(f"Для сравнения минут отсутствуют колонки: {sorted(missing)}")

    numeric_columns = [
        "target_fixture_count", "expected_minutes_gw", "start_probability_per_fixture",
        "sq_fixture_count", "sq_e_mins_gw", "sq_p_start_mean",
    ]
    for column in numeric_columns:
        result[column] = pd.to_numeric(result[column], errors="coerce")

    own_start_values = result["start_probability_per_fixture"].dropna()
    if ((own_start_values < 0) | (own_start_values > 100)).any():
        raise ValueError("Наша вероятность старта должна быть в процентах от 0 до 100")
    sq_start_values = result["sq_p_start_mean"].dropna()
    if ((sq_start_values < 0) | (sq_start_values > 1)).any():
        raise ValueError("Sideline Quant p_start должен быть вероятностью от 0 до 1")

    target_count = result["target_fixture_count"]
    sq_count = result["sq_fixture_count"]
    has_target_fixtures = target_count.notna() & (target_count > 0)
    blank_gw = target_count.notna() & (target_count == 0)
    has_sq_rows = sq_count.notna()
    fixture_counts_match = has_target_fixtures & has_sq_rows & (target_count == sq_count)
    own_minutes_present = result["expected_minutes_gw"].notna()
    sq_minutes_present = result["sq_e_mins_gw"].notna()

    comparable = (
        fixture_counts_match
        & own_minutes_present
        & sq_minutes_present
    )

    status = pd.Series("Сравнение недоступно", index=result.index, dtype="object")
    status.loc[blank_gw] = "Blank GW"
    status.loc[has_target_fixtures & ~has_sq_rows] = "Нет строки Sideline Quant"
    status.loc[has_target_fixtures & has_sq_rows & (target_count != sq_count)] = "Разное число матчей"
    status.loc[fixture_counts_match & ~own_minutes_present] = "Нет прогноза нашей модели"
    status.loc[fixture_counts_match & own_minutes_present & ~sq_minutes_present] = "Нет минут Sideline Quant"
    status.loc[comparable] = "Сравнение доступно"

    result["minutes_comparable"] = comparable
    result["minutes_comparison_status"] = status
    result["minutes_diff_ours_minus_sq"] = (
        result["expected_minutes_gw"] - result["sq_e_mins_gw"]
    ).where(comparable)
    result["minutes_abs_diff"] = result["minutes_diff_ours_minus_sq"].abs()

    result["minutes_agreement"] = "Не сравнивается"
    result.loc[comparable & (result["minutes_abs_diff"] <= close_minutes), "minutes_agreement"] = "Близко (≤10 мин)"
    result.loc[
        comparable
        & (result["minutes_abs_diff"] > close_minutes)
        & (result["minutes_abs_diff"] <= large_gap_minutes),
        "minutes_agreement",
    ] = "Умеренно (10–20 мин)"
    result.loc[comparable & (result["minutes_abs_diff"] > large_gap_minutes), "minutes_agreement"] = "Сильное (>20 мин)"

    start_comparable = (
        comparable
        & result["start_probability_per_fixture"].notna()
        & result["sq_p_start_mean"].notna()
    )
    # minutes_model.py stores its probability columns in percentage points
    # (0..100), while Sideline Quant stores probabilities as fractions (0..1).
    # Convert both to percentage points before subtraction.
    own_start_pct = result["start_probability_per_fixture"]
    sq_start_pct = result["sq_p_start_mean"] * 100.0
    result["start_probability_diff_pp_ours_minus_sq"] = (
        own_start_pct - sq_start_pct
    ).where(start_comparable)
    result["start_probability_abs_diff_pp"] = result["start_probability_diff_pp_ours_minus_sq"].abs()
    result["start_agreement"] = "Не сравнивается"
    result.loc[
        start_comparable & (result["start_probability_abs_diff_pp"] <= close_start_pp),
        "start_agreement",
    ] = "Близко (≤5 п.п.)"
    result.loc[
        start_comparable
        & (result["start_probability_abs_diff_pp"] > close_start_pp)
        & (result["start_probability_abs_diff_pp"] <= large_start_pp),
        "start_agreement",
    ] = "Умеренно (5–15 п.п.)"
    result.loc[
        start_comparable & (result["start_probability_abs_diff_pp"] > large_start_pp),
        "start_agreement",
    ] = "Сильное (>15 п.п.)"

    result["minutes_forecast_lead"] = "Нет сравнения"
    result.loc[comparable & (result["minutes_diff_ours_minus_sq"] >= close_minutes), "minutes_forecast_lead"] = "Наша модель выше"
    result.loc[comparable & (result["minutes_diff_ours_minus_sq"] <= -close_minutes), "minutes_forecast_lead"] = "Sideline Quant выше"
    result.loc[comparable & (result["minutes_abs_diff"] < close_minutes), "minutes_forecast_lead"] = "Прогнозы близки"
    return result



def summarize_minutes_comparison(
    frame: pd.DataFrame,
    large_gap_minutes: float = LARGE_GAP_MINUTES,
) -> dict[str, Any]:
    """Return descriptive inter-model agreement statistics, never accuracy claims."""
    if "minutes_comparable" not in frame:
        raise ValueError("Сначала вызови build_minutes_comparison")

    comparable = frame.loc[frame["minutes_comparable"]].copy()

    signed_diff = pd.to_numeric(
        comparable["minutes_diff_ours_minus_sq"], errors="coerce"
    ).dropna()

    abs_diff = signed_diff.abs()

    start_diff = pd.to_numeric(
        comparable["start_probability_abs_diff_pp"], errors="coerce"
    ).dropna()

    total_with_fixtures = int(
        (pd.to_numeric(frame["target_fixture_count"], errors="coerce") > 0).sum()
    )

    n = int(signed_diff.count())

    def pct(count: int, denom: int) -> float | None:
        return (100.0 * count / denom) if denom else None

    within_10 = int((abs_diff <= CLOSE_MINUTES).sum())
    within_20 = int((abs_diff <= large_gap_minutes).sum())

    # Positive delta: our model predicts more minutes.
    # Negative delta: Sideline Quant predicts more minutes.
    ours_higher = int((signed_diff > large_gap_minutes).sum())
    sq_higher = int((signed_diff < -large_gap_minutes).sum())

    return {
        "players_comparable": n,
        "players_with_target_fixtures": total_with_fixtures,
        "coverage_pct": pct(n, total_with_fixtures),

        "mean_abs_minutes_difference": float(abs_diff.mean()) if n else None,
        "median_abs_minutes_difference": float(abs_diff.median()) if n else None,
        "mean_signed_minutes_difference": float(signed_diff.mean()) if n else None,

        "within_10_minutes": within_10,
        "within_10_minutes_pct": pct(within_10, n),

        "within_20_minutes": within_20,
        "within_20_minutes_pct": pct(within_20, n),

        "over_20_minutes": int((abs_diff > large_gap_minutes).sum()),
        "over_20_minutes_pct": pct(
            int((abs_diff > large_gap_minutes).sum()), n
        ),

        "ours_higher_over_20": ours_higher,
        "ours_higher_over_20_pct": pct(ours_higher, n),

        "sq_higher_over_20": sq_higher,
        "sq_higher_over_20_pct": pct(sq_higher, n),

        "mean_abs_start_probability_difference_pp": (
            float(start_diff.mean()) if len(start_diff) else None
        ),
    }

