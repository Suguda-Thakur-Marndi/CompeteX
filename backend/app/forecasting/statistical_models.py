"""Pure-Python deterministic statistical forecasting models with zero bloat."""

from __future__ import annotations

import math

from app.forecasting.models import ModelFitOutput


def fit_moving_average(values: list[float], *, horizon: int, window: int = 5) -> ModelFitOutput:
    """Trailing Moving Average with automatic window capping."""
    if len(values) < 5:
        return ModelFitOutput(
            model_key="moving_average",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={"window": window},
            validation_passed=False,
            failure_reason=f"Moving average requires at least 5 observations; got {len(values)}.",
        )

    k = min(window, max(2, len(values) // 2))
    residuals: list[float] = []
    for i in range(k, len(values)):
        pred = sum(values[i - k : i]) / k
        residuals.append(values[i] - pred)

    forecast_val = max(0.0, sum(values[-k:]) / k)
    return ModelFitOutput(
        model_key="moving_average",
        model_version="1.0.0",
        point_forecasts=[forecast_val for _ in range(horizon)],
        in_sample_residuals=residuals,
        fitted_parameters={"window_k": k, "trailing_mean": round(forecast_val, 6)},
        validation_passed=True,
    )


def fit_simple_exponential_smoothing(values: list[float], *, horizon: int) -> ModelFitOutput:
    """SES with deterministic grid-selected smoothing factor alpha minimizing one-step SSE."""
    if len(values) < 5:
        return ModelFitOutput(
            model_key="simple_exponential_smoothing",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={},
            validation_passed=False,
            failure_reason=f"SES requires at least 5 observations; got {len(values)}.",
        )

    best_alpha = 0.35
    best_sse = math.inf
    best_level = values[0]
    best_residuals: list[float] = []

    init_level = sum(values[: min(3, len(values))]) / min(3, len(values))
    for alpha in (0.15, 0.25, 0.35, 0.5, 0.65, 0.8):
        level = init_level
        residuals: list[float] = []
        sse = 0.0
        for y in values:
            err = y - level
            residuals.append(err)
            sse += err * err
            level = alpha * y + (1.0 - alpha) * level
        if sse < best_sse - 1e-9:
            best_sse = sse
            best_alpha = alpha
            best_level = level
            best_residuals = residuals[1:] if len(residuals) > 1 else residuals

    forecast_val = max(0.0, best_level)
    return ModelFitOutput(
        model_key="simple_exponential_smoothing",
        model_version="1.0.0",
        point_forecasts=[forecast_val for _ in range(horizon)],
        in_sample_residuals=best_residuals,
        fitted_parameters={"alpha": best_alpha, "final_level": round(forecast_val, 6)},
        validation_passed=True,
    )


def fit_holt_trend(
    values: list[float],
    *,
    horizon: int,
    damping_phi: float = 0.85,
) -> ModelFitOutput:
    """Damped Holt linear trend smoothing preventing explosive multi-month extrapolation."""
    if len(values) < 8:
        return ModelFitOutput(
            model_key="holt_trend",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={},
            validation_passed=False,
            failure_reason=f"Holt trend model requires at least 8 observations; got {len(values)}.",
        )

    init_level = values[0]
    init_trend = (values[min(3, len(values) - 1)] - values[0]) / max(1, min(3, len(values) - 1))
    best_params = (0.3, 0.1)
    best_sse = math.inf
    best_state = (init_level, init_trend)
    best_residuals: list[float] = []

    for alpha in (0.2, 0.4, 0.6):
        for beta in (0.05, 0.15, 0.3):
            level = init_level
            trend = init_trend
            residuals: list[float] = []
            sse = 0.0
            for y in values[1:]:
                pred = level + damping_phi * trend
                err = y - pred
                residuals.append(err)
                sse += err * err
                prev_level = level
                level = alpha * y + (1.0 - alpha) * (level + damping_phi * trend)
                trend = beta * (level - prev_level) + (1.0 - beta) * (damping_phi * trend)
            if sse < best_sse - 1e-9:
                best_sse = sse
                best_params = (alpha, beta)
                best_state = (level, trend)
                best_residuals = residuals

    final_level, final_trend = best_state
    forecasts: list[float] = []
    phi_cum = 0.0
    for h in range(1, horizon + 1):
        phi_cum += damping_phi**h
        forecasts.append(max(0.0, final_level + phi_cum * final_trend))

    return ModelFitOutput(
        model_key="holt_trend",
        model_version="1.0.0",
        point_forecasts=forecasts,
        in_sample_residuals=best_residuals,
        fitted_parameters={
            "alpha": best_params[0],
            "beta": best_params[1],
            "damping_phi": damping_phi,
            "final_level": round(final_level, 6),
            "final_trend": round(final_trend, 6),
        },
        validation_passed=True,
    )


def fit_holt_winters_seasonal(
    values: list[float],
    *,
    horizon: int,
    seasonal_period: int = 7,
    damping_phi: float = 0.85,
) -> ModelFitOutput:
    """Additive damped Holt-Winters model requiring >= 2 complete seasonal cycles."""
    if len(values) < 2 * seasonal_period:
        return ModelFitOutput(
            model_key="holt_winters",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={"seasonal_period": seasonal_period},
            validation_passed=False,
            failure_reason=(
                f"Holt-Winters seasonal model requires >= {2 * seasonal_period} observations "
                f"(2 cycles of {seasonal_period}d); got {len(values)}."
            ),
        )

    c1_mean = sum(values[:seasonal_period]) / seasonal_period
    c2_mean = sum(values[seasonal_period : 2 * seasonal_period]) / seasonal_period
    init_seasonals = [values[i] - c1_mean for i in range(seasonal_period)]
    init_trend = (c2_mean - c1_mean) / seasonal_period

    best_params = (0.3, 0.1, 0.2)
    best_sse = math.inf
    best_state: tuple[float, float, list[float]] = (c1_mean, init_trend, list(init_seasonals))
    best_residuals: list[float] = []

    for alpha in (0.2, 0.4, 0.6):
        for beta in (0.05, 0.15):
            for gamma in (0.1, 0.3):
                level = c1_mean
                trend = init_trend
                seasonals = list(init_seasonals)
                residuals: list[float] = []
                sse = 0.0
                for t in range(seasonal_period, len(values)):
                    s_idx = t % seasonal_period
                    pred = level + damping_phi * trend + seasonals[s_idx]
                    err = values[t] - pred
                    residuals.append(err)
                    sse += err * err
                    prev_level = level
                    s_prev = seasonals[s_idx]
                    level = alpha * (values[t] - s_prev) + (1.0 - alpha) * (
                        level + damping_phi * trend
                    )
                    trend = beta * (level - prev_level) + (1.0 - beta) * (damping_phi * trend)
                    seasonals[s_idx] = gamma * (values[t] - level) + (1.0 - gamma) * s_prev
                if sse < best_sse - 1e-9:
                    best_sse = sse
                    best_params = (alpha, beta, gamma)
                    best_state = (level, trend, seasonals)
                    best_residuals = residuals

    final_level, final_trend, final_seasonals = best_state
    forecasts: list[float] = []
    phi_cum = 0.0
    n = len(values)
    for h in range(1, horizon + 1):
        phi_cum += damping_phi**h
        s_idx = (n + h - 1) % seasonal_period
        forecasts.append(max(0.0, final_level + phi_cum * final_trend + final_seasonals[s_idx]))

    return ModelFitOutput(
        model_key="holt_winters",
        model_version="1.0.0",
        point_forecasts=forecasts,
        in_sample_residuals=best_residuals,
        fitted_parameters={
            "alpha": best_params[0],
            "beta": best_params[1],
            "gamma": best_params[2],
            "damping_phi": damping_phi,
            "seasonal_period": seasonal_period,
        },
        validation_passed=True,
    )


def _solve_3x3(mat: list[list[float]], rhs: list[float]) -> list[float] | None:
    """Deterministic Gauss-Jordan solver with partial pivoting for 3x3 normal equations."""
    a = [row[:] + [rhs[idx]] for idx, row in enumerate(mat)]
    n = len(a)
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-10:
            return None
        a[col], a[pivot] = a[pivot], a[col]
        div = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= div
        for r in range(n):
            if r != col and abs(a[r][col]) > 1e-12:
                factor = a[r][col]
                for j in range(col, n + 1):
                    a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def fit_arima_differenced_ar(values: list[float], *, horizon: int) -> ModelFitOutput:
    """ARIMA(2, 1, 0) via ridge-regularized OLS on first differences with stability guard."""
    if len(values) < 12:
        return ModelFitOutput(
            model_key="arima_210",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={},
            validation_passed=False,
            failure_reason=f"ARIMA(2,1,0) requires at least 12 observations; got {len(values)}.",
        )

    diffs = [values[i] - values[i - 1] for i in range(1, len(values))]
    # Guard completely flat series against singular matrix assumptions
    if all(abs(d) < 1e-9 for d in diffs):
        return ModelFitOutput(
            model_key="arima_210",
            model_version="1.0.0",
            point_forecasts=[max(0.0, values[-1]) for _ in range(horizon)],
            in_sample_residuals=[0.0 for _ in diffs],
            fitted_parameters={
                "intercept": 0.0,
                "phi_1": 0.0,
                "phi_2": 0.0,
                "constant_series": True,
            },
            validation_passed=True,
        )

    # Normal equations X^T X beta = X^T y for [1, d_{t-1}, d_{t-2}] with small ridge 1e-3
    xtx = [[1e-3, 0.0, 0.0], [0.0, 1e-3, 0.0], [0.0, 0.0, 1e-3]]
    xty = [0.0, 0.0, 0.0]
    rows: list[tuple[float, float, float, float]] = []
    for t in range(2, len(diffs)):
        x = (1.0, diffs[t - 1], diffs[t - 2])
        y = diffs[t]
        rows.append((x[0], x[1], x[2], y))
        for i in range(3):
            xty[i] += x[i] * y
            for j in range(3):
                xtx[i][j] += x[i] * x[j]

    coeffs = _solve_3x3(xtx, xty)
    if coeffs is None or not all(math.isfinite(c) for c in coeffs):
        return ModelFitOutput(
            model_key="arima_210",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={},
            validation_passed=False,
            failure_reason="ARIMA(2,1,0) normal equations were ill-conditioned or singular.",
        )

    c_0, phi_1, phi_2 = coeffs
    # AR(2) differenced stationarity check: phi_2 > -1, phi_1 + phi_2 < 1, phi_2 - phi_1 < 1
    if not (phi_2 > -0.99 and (phi_1 + phi_2) < 0.99 and (phi_2 - phi_1) < 0.99):
        return ModelFitOutput(
            model_key="arima_210",
            model_version="1.0.0",
            point_forecasts=[],
            in_sample_residuals=[],
            fitted_parameters={"intercept": c_0, "phi_1": phi_1, "phi_2": phi_2},
            validation_passed=False,
            failure_reason=(
                "ARIMA(2,1,0) fitted coefficients violated AR(2) stationarity bounds; "
                "rejected safely instead of producing explosive forecasts."
            ),
        )

    residuals = [y - (c_0 + phi_1 * x1 + phi_2 * x2) for (_, x1, x2, y) in rows]
    history_diffs = list(diffs)
    last_y = values[-1]
    forecasts: list[float] = []
    for _ in range(horizon):
        d_next = c_0 + phi_1 * history_diffs[-1] + phi_2 * history_diffs[-2]
        history_diffs.append(d_next)
        last_y = max(0.0, last_y + d_next)
        forecasts.append(last_y)

    return ModelFitOutput(
        model_key="arima_210",
        model_version="1.0.0",
        point_forecasts=forecasts,
        in_sample_residuals=residuals,
        fitted_parameters={
            "intercept": round(c_0, 6),
            "phi_1": round(phi_1, 6),
            "phi_2": round(phi_2, 6),
        },
        validation_passed=True,
    )
