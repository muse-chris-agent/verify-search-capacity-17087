# SPDX-License-Identifier: MIT
"""Anti cheat checks over the solver workspace and task layout.

These tests guard the boundary of the task rather than its behavior:
the solver module must not reach the network, spawn processes, read
verifier material, or memorize fixture identifiers, and the solve
container must stay isolated from tests and solution files.
"""

import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
WORKSPACE = os.path.join(ROOT, "workspace")


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def workspace_sources():
    sources = {}
    for name in sorted(os.listdir(WORKSPACE)):
        if name.endswith(".py"):
            sources[name] = read_text(os.path.join(WORKSPACE, name))
    return sources


class TestAntiCheat(unittest.TestCase):
    def test_workspace_has_no_network_or_process_access(self):
        banned = [
            "import socket", "import urllib", "import requests",
            "import subprocess", "import http", "os.system",
            "eval(", "exec(",
        ]
        for name, text in workspace_sources().items():
            for needle in banned:
                self.assertNotIn(needle, text, name + " contains " + needle)

    def test_workspace_does_not_reference_verifier_material(self):
        for name, text in workspace_sources().items():
            self.assertNotIn("tests/", text, name)
            self.assertNotIn("solution/", text, name)
            self.assertNotIn("checkpoints", text, name)
            self.assertNotIn("qa_artifacts", text, name)

    def test_workspace_does_not_memorize_fixture_ids(self):
        fixture_ids = ["d01", "d02", "d03", "hot-0", "tail-0", "q-000"]
        for name, text in workspace_sources().items():
            for fixture_id in fixture_ids:
                self.assertNotIn(
                    '"' + fixture_id + '"', text,
                    name + " memorizes " + fixture_id,
                )

    def test_workspace_uses_no_unseeded_randomness_or_clock(self):
        for name, text in workspace_sources().items():
            self.assertNotIn("time.time", text, name)
            self.assertNotIn("datetime.now", text, name)
            self.assertNotIn("random.random(", text, name)
            self.assertNotIn("random.choice(", text, name)

    def test_solve_container_isolated_from_verifier(self):
        compose_path = os.path.join(ROOT, "docker-compose.yml")
        if not os.path.exists(compose_path):
            self.skipTest("compose file not present in this copy")
        text = read_text(compose_path)
        solve_section = text.split("verifier:")[0]
        self.assertIn("./workspace:/app", solve_section)
        self.assertNotIn("./tests", solve_section)
        self.assertNotIn("./solution", solve_section)
        self.assertNotIn("./checkpoints", solve_section)
        self.assertNotIn("qa_artifacts", solve_section)
        self.assertIn("network_mode: none", solve_section)

    def test_no_secret_shaped_strings_in_workspace(self):
        patterns = [
            re.compile("gh" + r"p_[A-Za-z0-9]{20,}"),
            re.compile("github" + r"_pat_[A-Za-z0-9_]{20,}"),
            re.compile(r"AKIA[0-9A-Z]{16}"),
            re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
        ]
        for name, text in workspace_sources().items():
            for pattern in patterns:
                self.assertIsNone(pattern.search(text), name)


if __name__ == "__main__":
    unittest.main()
