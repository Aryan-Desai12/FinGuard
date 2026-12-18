from calendar import monthrange
from datetime import timedelta

from cost_explorer import extract_amount


def collect_forecast(client, today):
    last_day = monthrange(today.year, today.month)[1]

    end_date = today.replace(day=last_day) + timedelta(days=1)

    forecast = {
        "forecast_start": today.isoformat(),
        "forecast_end_exclusive": end_date.isoformat(),
        "currency": "USD",
        "remaining_month_cost": None,
    }

    try:
        response = client.get_cost_forecast(
            TimePeriod={
                "Start": today.isoformat(),
                "End": end_date.isoformat(),
            },
            Metric="UNBLENDED_COST",
            Granularity="MONTHLY",
            PredictionIntervalLevel=80,
        )

        forecast["status"] = "AVAILABLE"
        forecast["remaining_month_cost"] = extract_amount(
            response["Total"]
        )

    except client.exceptions.DataUnavailableException:
        forecast["status"] = "UNAVAILABLE"
        forecast["reason"] = "Forecast data unavailable"

    return forecast