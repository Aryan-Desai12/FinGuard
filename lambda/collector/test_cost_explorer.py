import unittest

from datetime import date
from decimal import Decimal

from cost_explorer import (
    collect_daily_costs,
    fetch_pages,
)


class FakeCostExplorer:

    def get_cost_and_usage(self, **kwargs):
        period = {
            "TimePeriod": {
                "Start": kwargs["TimePeriod"]["Start"],
                "End": kwargs["TimePeriod"]["End"],
            },
            "Estimated": True,
            "Total": {},
            "Groups": [],
        }

        def metric(amount):
            return {
                "UnblendedCost": {
                    "Amount": amount,
                    "Unit": "USD",
                }
            }

        if "GroupBy" not in kwargs:
            period["Total"] = metric("15.00")
        else:
            dimension = kwargs["GroupBy"][1]["Key"]

            period["Groups"] = [
                {
                    "Keys": ["Amazon S3", f"{dimension}$platform"],
                    "Metrics": metric("12.00"),
                },
                {
                    "Keys": ["Amazon S3", f"{dimension}$"],
                    "Metrics": metric("3.00"),
                },
            ]

        return {"ResultsByTime": [period]}


class PaginationClient:

    def get_cost_and_usage(self, **kwargs):
        if "NextPageToken" not in kwargs:
            return {"NextPageToken": "page2"}

        return {"ResultsByTime": []}


class CostCollectorTests(unittest.TestCase):

    def setUp(self):
        self.result = collect_daily_costs(
            FakeCostExplorer(),
            date(2026, 12, 17),
        )

    def test_account_total(self):
        self.assertEqual(
            self.result["account_total"],
            Decimal("15.00"),
        )

    def test_untagged_costs(self):
        records = self.result["views"]["team"]

        untagged = next(
            row for row in records
            if row["team"] == "UNTAGGED"
        )

        self.assertEqual(
            untagged["amount"],
            Decimal("3.00"),
        )

    def test_reconciliation(self):
        for delta in self.result["reconciliation_delta"].values():
            self.assertEqual(delta, Decimal("0"))

    def test_pagination(self):
        pages = list(fetch_pages(PaginationClient(), {}))

        self.assertEqual(len(pages), 2)

    def test_estimated_status(self):
        self.assertTrue(self.result["estimated"])


if __name__ == "__main__":
    unittest.main()
