import os
import unittest
from unittest.mock import patch

from cleanup_snapshots import main


class CleanupCliTests(unittest.TestCase):
    def setUp(self):
        self.account = "0" * 8 + "6337"
        self.enterContext(patch.dict(os.environ, EXPECTED_ACCOUNT_ID=self.account))
        self.session = self.enterContext(patch("cleanup_snapshots.boto3.Session")).return_value
        self.identity = self.session.client.return_value.get_caller_identity
        self.identity.return_value = {"Account": self.account}
        self.cleanup = self.enterContext(patch("cleanup_snapshots.cleanup", return_value=[]))
        self.enterContext(patch("builtins.print"))
        self.args = ["--date", "2020-12-17"]

    def test_default_has_no_writer(self):
        main(self.args)
        self.assertIsNone(self.cleanup.call_args.kwargs["writer"])
        self.session.client.assert_called_once()
        self.assertEqual(self.session.client.call_args.args[0], "sts")

    def test_wrong_account_stops_before_table(self):
        self.identity.return_value = {"Account": "different"}
        with self.assertRaises(RuntimeError):
            main(self.args)
        self.session.resource.assert_not_called()
        self.cleanup.assert_not_called()

    def test_requires_full_execution_flags(self):
        with patch("sys.stderr"):
            for extra in (["--execute"], ["--exec"], ["--execute", "--dry-run"],
                          ["--execute", "--run-id", "abc"], ["--review", "abc"]):
                with self.subTest(extra=extra), self.assertRaises(SystemExit):
                    main(self.args + extra)
        self.session.client.assert_not_called()
