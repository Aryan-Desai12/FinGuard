from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal


METRIC = "UnblendedCost"

DIMENSIONS = {
    "team": "UNTAGGED",
    "owner": "UNASSIGNED",
    "environment": "UNCLASSIFIED",
}

ZERO = Decimal("0")


def fetch_pages(client, params):
    """Retrieve all pages from Cost Explorer."""
    token = None

    while True:
        request = dict(params)

        if token:
            request["NextPageToken"] = token

        response = client.get_cost_and_usage(**request)

        yield response

        token = response.get("NextPageToken")

        if not token:
            break


def extract_amount(metric):
    """Convert the AWS cost string without using floats."""
    if metric["Unit"] != "USD":
        raise ValueError("Unexpected billing currency")

    return Decimal(metric["Amount"])


def fetch_daily_costs(client, target_date, dimension=None):
    """Retrieve total or dimension-grouped costs for one UTC day."""
    start = target_date.isoformat()
    end = (target_date + timedelta(days=1)).isoformat()

    params = {
        "TimePeriod": {
            "Start": start,
            "End": end,
        },
        "Granularity": "DAILY",
        "Metrics": [METRIC],
    }

    if dimension:
        if dimension not in DIMENSIONS:
            raise ValueError("Unsupported cost dimension")

        params["GroupBy"] = [
            {"Type": "DIMENSION", "Key": "SERVICE"},
            {"Type": "TAG", "Key": dimension},
        ]

    rows = defaultdict(Decimal)
    totals = []
    estimated = False
    found_period = False

    for page in fetch_pages(client, params):
        for period in page.get("ResultsByTime", []):
            if period["TimePeriod"]["Start"] != start:
                raise ValueError("Unexpected billing period")

            found_period = True
            estimated = estimated or period.get("Estimated", False)

            if not dimension:
                totals.append(
                    extract_amount(period["Total"][METRIC])
                )
                continue

            for group in period.get("Groups", []):
                service, raw_tag = group["Keys"]

                prefix, separator, value = raw_tag.partition("$")

                if separator != "$" or prefix != dimension:
                    raise ValueError("Unexpected tag format")

                value = value or DIMENSIONS[dimension]

                amount = extract_amount(group["Metrics"][METRIC])

                rows[(service, value)] += amount

    if not found_period:
        raise ValueError("Cost data unavailable for requested day")

    if not dimension:
        if len(totals) != 1:
            raise ValueError("Unexpected account total response")

        return totals[0], estimated

    normalized = [
        {
            "service": service,
            dimension: value,
            "amount": amount,
        }
        for (service, value), amount in rows.items()
    ]

    return normalized, estimated


def collect_daily_costs(client, target_date: date):
    """Collect independent cost views and reconcile each with the total."""
    account_total, estimated = fetch_daily_costs(
        client, target_date
    )

    views = {}
    reconciliation_delta = {}

    for dimension in DIMENSIONS:
        records, is_estimated = fetch_daily_costs(
            client, target_date, dimension
        )

        views[dimension] = records
        estimated = estimated or is_estimated

        grouped_total = sum(
            (record["amount"] for record in records),
            ZERO,
        )

        reconciliation_delta[dimension] = (
            grouped_total - account_total
        )

    return {
        "date": target_date.isoformat(),
        "currency": "USD",
        "account_total": account_total,
        "estimated": estimated,
        "views": views,
        "reconciliation_delta": reconciliation_delta,
    }
