"""Isolated DynamoDB emulator fixtures, no AWS connection."""
from datetime import date
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

import boto3
from moto import mock_aws

from handler import collect_snapshot
from idempotency import day_key, read
from refresh import Refresh
from test_cost_explorer import FakeCostExplorer
from test_forecast import FakeForecastClient, DataUnavailableException


class SnapshotCase(TestCase):
    day = "2026-12-17"

    def setUp(self):
        self.enterContext(mock_aws())
        session = boto3.Session(region_name="ap-southeast-2")
        self.table = session.resource("dynamodb").create_table(
            TableName="test-history", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"},
                       {"AttributeName": "SK", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"}
                                  for k in ("PK", "SK")],
        )
        self.writer = session.client("dynamodb")
        self.ce = Mock()
        self.ce.get_cost_and_usage.side_effect = FakeCostExplorer().get_cost_and_usage
        self.ce.get_cost_forecast.side_effect = FakeForecastClient().get_cost_forecast
        self.ce.exceptions.DataUnavailableException = DataUnavailableException

    def collect(self, refresh=None):
        return collect_snapshot(self.table, self.writer, self.ce,
                                date.fromisoformat(self.day), date(2026, 12, 26), refresh)

    def current(self):
        return read(self.table, day_key(self.day))

    def request(self):
        return Refresh(self.day, self.current()["committed_run_id"], str(uuid4()))
