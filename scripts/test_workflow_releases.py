import unittest

from check_workflow_releases import verify


SHA = "a" * 40
OBJECT = "b" * 40
BASE = "repos/example/tools"
PATH = ".github/workflows/test.yml"
PIN = f"example/tools/{PATH}@{SHA}"


class ReleaseTests(unittest.TestCase):
    def graph(self, status="diverged", tag=None):
        data = {
            f"{BASE}/contents/{PATH}?ref={SHA}": "file",
            BASE: "trunk",
            f"{BASE}/compare/trunk...{SHA}?per_page=1&page=2": status,
        }
        if tag:
            data[f"{BASE}/git/ref/tags/compat"] = tag
        return data

    def check(self, data, tags=()):
        return verify(PIN, tags, lambda endpoint, projection: data[endpoint])

    def test_orphan_still_has_contents(self):
        with self.assertRaisesRegex(ValueError, "lacks a matching"):
            self.check(self.graph())

    def test_default_ancestor(self):
        self.assertEqual(self.check(self.graph("behind")), "default branch trunk")

    def test_lightweight_and_annotated_tags(self):
        self.assertEqual(self.check(self.graph(tag=f"commit\t{SHA}"), ["compat"]), "tag compat")
        data = self.graph(tag=f"tag\t{OBJECT}")
        data[f"{BASE}/git/tags/{OBJECT}"] = f"commit\t{SHA}"
        self.assertEqual(self.check(data, ["compat"]), "tag compat")

    def test_wrong_tag_target(self):
        with self.assertRaisesRegex(ValueError, "lacks a matching"):
            self.check(self.graph(tag=f"commit\t{OBJECT}"), ["compat"])

    def test_missing_file_fails_even_with_tag(self):
        data = self.graph(tag=f"commit\t{SHA}")
        data[f"{BASE}/contents/{PATH}?ref={SHA}"] = "dir"
        with self.assertRaisesRegex(ValueError, "Workflow file missing"):
            self.check(data, ["compat"])


if __name__ == "__main__":
    unittest.main()
