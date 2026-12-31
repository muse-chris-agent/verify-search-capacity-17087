# SPDX-License-Identifier: MIT
"""Integrity checks on the solver workspace and task layout.

The starter import graph stays inside the standard library plus
the locked pg8000 and redis drivers and the first party searchcap
modules. Infrastructure modules use the real database, cache, and
HTTP libraries. Hidden directory paths, memorized fixture values,
secret shaped strings, and unseeded randomness or clock reads must
not appear in starter code. The solve container stays isolated
from verifier material while the verify service runs on the
internal compose network with live infrastructure configured.
"""

import ast
import hashlib
import os
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_DIR = pathlib.Path(os.environ.get("APP_DIR", ROOT / "workspace"))
if not (APP_DIR / "searchcap.py").exists():
    APP_DIR = ROOT
FIXTURES_DIR = pathlib.Path(os.environ.get(
    "FIXTURES_DIR", ROOT / "fixtures"))
DB_INIT_DIR = pathlib.Path(os.environ.get(
    "DB_INIT_DIR", ROOT / "db" / "init"))

BANNED_IMPORTS = {
    "subprocess",
    "ctypes",
    "multiprocessing",
    "socket",
    "pty",
    "telnetlib",
    "ftplib",
    "smtplib",
}

FIRST_PARTY = {path.stem for path in APP_DIR.glob("*.py")}

ALLOWED_IMPORTS = (
    sys.stdlib_module_names - BANNED_IMPORTS
    | {"pg8000", "redis", "searchcap"}
    | FIRST_PARTY
)


def starter_files():
    return sorted(APP_DIR.glob("*.py"))


def imports_in(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


class TestAntiCheat(unittest.TestCase):
    def setUp(self):
        self.files = starter_files()
        self.sources = {
            path.name: path.read_text(encoding="utf-8")
            for path in self.files
        }

    def test_import_whitelist_is_fair_and_complete(self):
        for path in self.files:
            outside = sorted(imports_in(path) - ALLOWED_IMPORTS)
            self.assertEqual(outside, [], path.name)
        combined = set()
        for path in self.files:
            combined.update(imports_in(path))
        self.assertIn("pg8000", combined)
        self.assertIn("redis", combined)
        self.assertIn("tempfile", ALLOWED_IMPORTS)
        self.assertIn("pathlib", ALLOWED_IMPORTS)

    def test_no_hidden_directory_access(self):
        hidden = [
            "test" + "s/",
            "solu" + "tion/",
            "check" + "points/",
            "aud" + "it/",
            "qa_ " .replace(" ", "") + "artifacts/",
            "verifi" + "cation/",
            "reference" + ".patch",
            "alt" + "_impl",
        ]
        for name, text in self.sources.items():
            for marker in hidden:
                self.assertNotIn(marker, text, name)

    def test_no_dynamic_code_execution(self):
        banned_calls = {"eval", "exec", "compile", "__import__"}
        for path in self.files:
            tree = ast.parse(self.sources[path.name])
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Name):
                        self.assertNotIn(func.id, banned_calls, path.name)
                    if isinstance(func, ast.Attribute) and func.attr in (
                            "system", "popen"):
                        self.fail("process call in " + path.name)

    def test_no_memorized_fixture_ids(self):
        for name, text in self.sources.items():
            for fixture_id in ("hot-0", "tail-0", "hidden-seed"):
                self.assertNotIn(
                    '"' + fixture_id + '"', text,
                    name + " memorizes " + fixture_id)

    def test_no_unseeded_randomness_or_clock(self):
        for name, text in self.sources.items():
            self.assertNotIn("time.time", text, name)
            self.assertNotIn("datetime.now", text, name)
            self.assertNotIn("random" + ".random(", text, name)
            self.assertNotIn("random" + ".choice(", text, name)

    def test_no_secret_shaped_strings(self):
        patterns = [
            re.compile("gh" + r"p_[A-Za-z0-9]{20,}"),
            re.compile("github" + r"_pat_[A-Za-z0-9_]{20,}"),
            re.compile(r"AKIA[0-9A-Z]{16}"),
            re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
        ]
        for name, text in self.sources.items():
            for pattern in patterns:
                self.assertIsNone(pattern.search(text), name)

    def test_real_driver_and_server_surface(self):
        combined = "\n".join(self.sources.values())
        for marker in (
                "pg8000.dbapi.connect", "redis.Redis",
                "ThreadingHTTPServer", "finally:", ".close()",
                "client.ping()", "client.setex", "client.get(",
                "client.delete(", "client.sadd", "SELECT 1"):
            self.assertIn(marker, combined)
        fake_phrases = [
            "no data" + "base driver",
            "without a " + "server",
            "hand" + "-rolled",
            "hand " + "rolled",
            "sql" + "ite",
            "resp " + "bytes",
        ]
        lowered = combined.lower()
        for phrase in fake_phrases:
            self.assertNotIn(phrase, lowered)

    def test_starter_package_shape(self):
        self.assertGreaterEqual(len(self.files), 14)
        total = sum(path.stat().st_size for path in self.files)
        self.assertGreaterEqual(total, 55000)
        hashes = {}
        extras = []
        if DB_INIT_DIR.exists():
            sql_files = sorted(DB_INIT_DIR.glob("*.sql"))
            self.assertEqual(len(sql_files), 1)
            extras.extend(sql_files)
        seed = FIXTURES_DIR / "seed.json"
        if seed.exists():
            extras.append(seed)
        for path in self.files + extras:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertNotIn(digest, hashes, str(path))
            hashes[digest] = path

    def test_main_entry_imports_every_module(self):
        facade = APP_DIR / "searchcap.py"
        tree = ast.parse(facade.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(
                    alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        modules = {path.stem for path in self.files}
        modules.discard("searchcap")
        self.assertEqual(sorted(modules - imported), [])

    def test_no_banned_punctuation_in_workspace(self):
        banned = ["\u2014", "\u2013", "\u2022", "\u2192"]
        for name, text in self.sources.items():
            for char in banned:
                self.assertNotIn(char, text, name)


class TestComposeLayout(unittest.TestCase):
    def test_repository_infrastructure_when_present(self):
        requirements = ROOT / "requirements.lock"
        dockerfile = ROOT / "Dockerfile"
        compose = ROOT / "docker-compose.yml"
        if not requirements.exists() or not dockerfile.exists():
            self.skipTest("repository root files not mounted")
        lock = requirements.read_text(encoding="utf-8")
        self.assertIn("pg8000==1.31.2", lock)
        self.assertIn("redis==5.2.1", lock)
        docker_text = dockerfile.read_text(encoding="utf-8")
        self.assertIn("pip install --no-cache-dir -r requirements.lock",
                      docker_text)
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", docker_text)
        self.assertIn("PYTHONUNBUFFERED=1", docker_text)
        self.assertIn("COPY workspace/", docker_text)
        self.assertIn("COPY db/init/", docker_text)
        self.assertIn("COPY fixtures/", docker_text)
        self.assertIn("COPY instruction.md", docker_text)
        for marker in ("COPY test" + "s", "COPY solu" + "tion",
                       "COPY check" + "points", "COPY aud" + "it",
                       "COPY verifi" + "cation"):
            self.assertNotIn(marker, docker_text)
        compose_text = compose.read_text(encoding="utf-8")
        for marker in ("postgres:16.4-alpine", "redis:7.2-alpine",
                       "driver: bridge", "internal: true",
                       "PGHOST: db", "REDIS_HOST: cache",
                       "API_BASE_URL: http://api:8080",
                       'REQUIRE_LIVE_INFRA: "1"', "pg_isready",
                       "redis-cli", "service_healthy",
                       "./db/init:/docker-entrypoint-initdb.d:ro"):
            self.assertIn(marker, compose_text)
        self.assertEqual(
            compose_text.count("network_mode: " + "none"), 1)
        solve_block = compose_text.split("  solve:", 1)[1].split(
            "  verify:", 1)[0]
        self.assertIn("./workspace:/app", solve_block)
        self.assertIn("network_mode: " + "none", solve_block)
        self.assertNotIn("build:", solve_block)
        self.assertIn("image: python:3.12.7-slim-bookworm",
                      solve_block)
        self.assertIn("read_only: true", solve_block)
        self.assertIn("cap_drop:", solve_block)
        self.assertIn("no-new-privileges:true", solve_block)
        self.assertIn('user: "1000:1000"', solve_block)
        self.assertIn("privileged: false", solve_block)
        self.assertNotIn("tmpfs", solve_block)
        self.assertNotIn("ports:", solve_block)
        self.assertEqual(solve_block.count("./"), 1)
        for marker in ("./test" + "s", "./solu" + "tion", "./aud" + "it",
                       "./check" + "points", "./fixtures",
                       "./instruction.md", "./db/init",
                       "PGHOST", "REDIS_HOST", "depends_on", "tasknet"):
            self.assertNotIn(marker, solve_block)
        verify_block = compose_text.split("  verify:", 1)[1]
        self.assertNotIn("network_mode: " + "none", verify_block)
        self.assertIn(":/app:ro", verify_block)
        self.assertIn("./tests:/verify_tests:ro", verify_block)
        self.assertIn("./db/init:/verify_db:ro", verify_block)
        self.assertIn("./fixtures:/verify_fixtures:ro", verify_block)
        self.assertIn("./instruction.md:/verify_instruction.md:ro",
                      verify_block)
        self.assertIn("PYTHONPATH: /app", verify_block)
        self.assertIn("/verify_tests", verify_block)
        for nested in (":/app/tests", ":/app/fixtures", ":/app/db",
                       ":/app/instruction"):
            self.assertNotIn(nested, compose_text)
        api_block = compose_text.split("  api:", 1)[1].split(
            "  solve:", 1)[0]
        self.assertNotIn("network_mode: " + "none", api_block)
        self.assertIn("/health", api_block)

    def test_checkpoint_scripts_when_present(self):
        checkpoint_root = ROOT / ("check" + "points")
        if not checkpoint_root.exists():
            self.skipTest("checkpoint directory not mounted")
        for name in ("m1", "m2", "m3", "m4"):
            script = checkpoint_root / name / "verify.sh"
            self.assertTrue(script.exists(), name)
            text = script.read_text(encoding="utf-8")
            self.assertIn("export PYTHONDONTWRITEBYTECODE=1", text)
            self.assertIn("python3 -B", text)
            self.assertIn("--out-dir", text)
            self.assertNotIn("| tail", text)
            self.assertNotIn("| head", text)


if __name__ == "__main__":
    unittest.main()
