import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from readiness import ReadinessTimeout, wait_for_application


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.elapsed = 0.0

    def clock(self):
        return self.elapsed

    def pause(self, duration):
        self.elapsed += duration

    def test_temporary_dns_failure_is_retained_before_three_successes(self):
        replies = iter([{"reachable": False, "error": "Temporary failure in name resolution"},
                        *[{"reachable": True, "status": 200}] * 3])
        samples = wait_for_application(lambda: next(replies), clock=self.clock, pause=self.pause)
        self.assertEqual(len(samples), 4)
        self.assertFalse(samples[0]["reachable"])

    def test_nonconsecutive_successes_do_not_establish_readiness(self):
        ok = {"reachable": True, "status": 200}
        replies = iter([ok, {"reachable": False}, ok, ok, ok])
        samples = wait_for_application(lambda: next(replies), clock=self.clock, pause=self.pause)
        self.assertEqual(len(samples), 5)

    def test_permanent_failure_stops_with_observations(self):
        with self.assertRaises(ReadinessTimeout) as error:
            wait_for_application(lambda: {"reachable": False}, timeout=1,
                                 clock=self.clock, pause=self.pause)
        self.assertEqual(len(error.exception.samples), 2)


if __name__ == "__main__":
    unittest.main()
