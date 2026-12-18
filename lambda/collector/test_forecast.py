import json
import unittest

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from forecast import collect_forecast
from handler import build_preview, resolve_target_date


class DataUnavailableException(Exception):
    pass


class FakeForecastClient:

    exceptions = SimpleNamespace(
        DataUnavailableException=DataUnavailableException
    )

    def __init__(self, unavailable=False):
        self.unavailable = unavailable
        self.request = None

    def get_cost_forecast(self, **kwargs):
        self.request = kwargs

        if self.unavailable:
            raise DataUnavailableException()

        return {
            "Total": {
                "Amount": "10.25",
                "Unit": "USD",
            }
        }


class ForecastTests(unittest.TestCase):

    def test_available_forecast(self):
        client = FakeForecastClient()

        result = collect_forecast(
            client, date(2026, 12, 18)
        )

        self.assertEqual(result["status"], "AVAILABLE")

        self.assertEqual(
            result["remaining_month_cost"],
            Decimal("10.25")
        )

    def test_month_boundary(self):
        client = FakeForecastClient()

        collect_forecast(client, date(2026, 12, 18))

        self.assertEqual(
            client.request["TimePeriod"],
            {
                "Start": "2026-12-18",
                "End": "2027-01-01",
            }
        )

    def test_unavailable_forecast(self):
        client = FakeForecastClient(unavailable=True)

        result = collect_forecast(
            client, date(2026, 12, 18)
        )

        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertIsNone(result["remaining_month_cost"])

    def test_default_collection_date(self):
        result = resolve_target_date(
            {}, date(2026, 12, 18)
        )

        self.assertEqual(result, date(2026, 12, 17))

    @patch("handler.collect_daily_costs")
    def test_preview_serialization(self, mock_collect):
        mock_collect.return_value = {
            "date": "2026-12-17",
            "currency": "USD",
            "account_total": Decimal("15.00"),
            "estimated": True,
            "views": {
                "team": [{}, {}],
                "owner": [{}, {}],
                "environment": [{}, {}],
            },
            "reconciliation_delta": {
                "team": Decimal("0"),
                "owner": Decimal("0"),
                "environment": Decimal("0"),
            },
        }

        result = build_preview(
            FakeForecastClient(),
            date(2026, 12, 17),
            date(2026, 12, 18),
        )

        self.assertTrue(result["reconciliation"]["passed"])
        self.assertEqual(result["account_total"], "15.00")

        json.dumps(result)


if __name__ == "__main__":
    unittest.main()