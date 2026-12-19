"""Unit tests for engine/web/webjobs.py: additional jobs and purchase requests from the store.

    python -m unittest tests/test_webjobs.py -v
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine"))
from web import webjobs as J  # noqa: E402


def user(role, extra=None):
    return {"id": 1, "role": role, "web_jobs": json.dumps(extra) if extra is not None else None}


class Jobs(unittest.TestCase):
    def test_no_additional_jobs_is_unchanged(self):
        u = user("storekeeper")
        for m in ("inventory", "procurement", "accounts"):
            for a in ("view", "edit", "approve"):
                self.assertEqual(J.can(u, m, a), J._orig_can(u, m, a), (m, a))

    def test_additional_job_adds_rights(self):
        u = user("storekeeper", ["accountant"])
        self.assertTrue(J.can(u, "accounts", "edit"))
        self.assertTrue(J.can(u, "inventory", "edit"))         # main job kept
        self.assertFalse(J.can(user("storekeeper"), "accounts", "edit"))

    def test_admin_and_main_job_are_ignored(self):
        u = user("storekeeper", ["admin", "storekeeper", "", 5])
        self.assertEqual(J.jobs_of(u), [])
        self.assertFalse(J.can(u, "admin", "edit"))

    def test_unknown_job_gives_nothing(self):
        self.assertFalse(J.can(user("storekeeper", ["no_such_job"]), "accounts", "edit"))

    def test_perms_is_the_union(self):
        p = J.perms(user("storekeeper", ["accountant"]))
        self.assertIn("edit", p["accounts"])
        self.assertIn("edit", p["inventory"])

    def test_no_user(self):
        self.assertFalse(J.can(None, "inventory", "view"))


class PurchaseRequests(unittest.TestCase):
    def tearDown(self):
        pass

    def with_rule(self, fn):
        tok = J._PR.set(True)
        try:
            return fn()
        finally:
            J._PR.reset(tok)

    def test_storekeeper_only_inside_a_purchase_request_call(self):
        u = user("storekeeper")
        self.assertFalse(J.can(u, "procurement", "edit"))                      # e.g. a purchase order
        self.assertTrue(self.with_rule(lambda: J.can(u, "procurement", "edit")))
        self.assertFalse(self.with_rule(lambda: J.can(u, "procurement", "approve")))

    def test_storekeeper_as_additional_job(self):
        self.assertTrue(J.may_raise_pr(user("site_engineer", ["storekeeper"])))

    def test_other_jobs_not_given_it(self):
        u = user("site_engineer")
        self.assertFalse(J.may_raise_pr(u))
        self.assertFalse(self.with_rule(lambda: J.can(u, "procurement", "edit")))

    def test_require_message(self):
        with self.assertRaises(J.core.ApiError):
            J.require(user("storekeeper"), "procurement", "edit")


if __name__ == "__main__":
    unittest.main()
