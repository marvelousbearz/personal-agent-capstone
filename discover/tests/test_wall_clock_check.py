"""Boundary and containment checks; these do not claim observed real time."""
import datetime as dt
from pathlib import Path
import tempfile
import unittest

from discover.tools.wall_clock_check import ScheduleGuard, next_minute


class WallClockHarnessTests(unittest.TestCase):
    def test_next_minute_is_a_future_boundary_on_the_same_date(self):
        local = dt.datetime(2026, 12, 9, 20, 15, 37, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        self.assertEqual(next_minute(local), local.replace(minute=16, second=0))

    def test_midnight_is_rejected_instead_of_claiming_a_rollover(self):
        local = dt.datetime(2026, 12, 9, 23, 59, 30, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        with self.assertRaisesRegex(ValueError, "calendar date"):
            next_minute(local)

    def test_synthetic_schedule_guard_denies_every_network_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            guard = ScheduleGuard(Path(__file__).resolve().parents[2], Path(temp))
            for host in ("example.org", "feeds.bbci.co.uk", "www.theguardian.com"):
                with self.subTest(host=host), self.assertRaises(PermissionError):
                    guard("socket.getaddrinfo", (host, 443))
            with self.assertRaises(PermissionError):
                guard("socket.connect", (None, ("127.0.0.1", 443)))
            with self.assertRaises(PermissionError):
                guard("socket.bind", (None, ("127.0.0.1", 0)))


if __name__ == "__main__":
    unittest.main()
