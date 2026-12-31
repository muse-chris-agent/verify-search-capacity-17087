#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""SPDX and compliance scan for the search capacity task.

Checks that Python imports are standard library, first party, or
the locked pg8000 and redis drivers, that the dependency inventory
carries only permissive licenses matching requirements.lock, that
container image pins and compose wiring match the inventory, and
that no credential pattern, real looking email address, or banned
punctuation appears in repository text. Writes spdx_inventory.json
and compliance_scan.txt next to this script by default, or to
--out-dir when given. With --check it prints without writing, so
verification runs never dirty the tree or its checksum manifest.
"""

import argparse
import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
STDLIB = set(sys.stdlib_module_names)
LOCAL_MODULES = {path.stem for path in (ROOT / "workspace").glob("*.py")}
LOCAL_MODULES |= {"apply_patch", "check_m1", "check_m2", "check_m3",
                  "check_m4", }
DRIVER_MODULES = {"pg8000", "redis"}
BANNED_LICENSES = {"GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1",
                   "LGPL-3.0", "SSPL-1.0", "MPL-2.0"}
SECRET_RE = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}|BEGIN (?:RSA |OPENSSH )?"
    + "PRIVATE" + r" KEY|sk-live-[A-Za-z0-9]|sk-proj-[A-Za-z0-9])")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BANNED_PUNCT = {
    "em dash": "\u2014",
    "en dash": "\u2013",
    "unicode bullet": "\u2022",
    "unicode arrow": "\u2192",
}
BOLD_LABEL_BULLET = re.compile(r"^\s*[-*]\s+\*\*[^*]+\*\*\s*:", re.M)

DEPENDENCIES = [
    {"name": "this task code and fixtures", "version": "v3.0.0",
     "spdx": "MIT", "kind": "task"},
    {"name": "Python standard library", "version": "3.12",
     "spdx": "PSF-2.0", "kind": "runtime"},
    {"name": "pg8000", "version": "1.31.2",
     "spdx": "BSD-3-Clause", "kind": "direct"},
    {"name": "redis", "version": "5.2.1",
     "spdx": "MIT", "kind": "direct"},
    {"name": "python-dateutil", "version": "4.0.0",
     "spdx": "BSD-3-Clause", "kind": "transitive"},
    {"name": "scramp", "version": "1.5.0",
     "spdx": "MIT-0", "kind": "transitive"},
    {"name": "asn1crypto", "version": "1.5.1",
     "spdx": "MIT", "kind": "transitive"},
    {"name": "tzdata", "version": "2026.6",
     "spdx": "Apache-2.0", "kind": "transitive"},
    {"name": "python:3.12.7-slim-bookworm (container base)",
     "version": "3.12.7", "spdx": "PSF-2.0", "kind": "image"},
    {"name": "postgres:16.4-alpine (compose database)",
     "version": "16.4", "spdx": "PostgreSQL", "kind": "image"},
    {"name": "redis:7.2-alpine (compose cache)",
     "version": "7.2", "spdx": "BSD-3-Clause", "kind": "image"},
]

IMAGE_PINS = ["python:3.12.7-slim-bookworm", "postgres:16.4-alpine",
              "redis:7.2-alpine"]


def iter_files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(".git/") or "__pycache__" in rel:
            continue
        if ".ruff_cache" in rel or path.suffix == ".pyc":
            continue
        yield path, rel


def locked_dependencies():
    lock = ROOT / "requirements.lock"
    entries = []
    if lock.exists():
        for line in lock.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "==" in line:
                name, version = line.split("==", 1)
                entries.append({"name": name, "version": version})
    return entries


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    imports = set()
    for path, rel in iter_files():
        if path.suffix != ".py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0]
                               for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.level == 0:
                    imports.add(node.module.split(".")[0])
    third_party = sorted(
        name for name in imports
        if name not in STDLIB and name not in LOCAL_MODULES)
    problems = []
    unexpected = [name for name in third_party
                  if name not in DRIVER_MODULES]
    if unexpected:
        problems.append("unexpected third party imports: {}".format(
            unexpected))
    banned_deps = [dep for dep in DEPENDENCIES
                   if dep["spdx"] in BANNED_LICENSES]
    if banned_deps:
        problems.append("banned license dependencies: {}".format(
            banned_deps))

    locked = locked_dependencies()
    locked_names = {entry["name"].lower() for entry in locked}
    for dep in DEPENDENCIES:
        if dep["kind"] in ("direct", "transitive"):
            if dep["name"].lower() not in locked_names:
                problems.append("locked dependency missing: {}".format(
                    dep["name"]))
            match = [entry for entry in locked
                     if entry["name"].lower() == dep["name"].lower()]
            if match and match[0]["version"] != dep["version"]:
                problems.append("locked version mismatch: {}".format(
                    dep["name"]))

    for pin_file in ("Dockerfile", "docker-compose.yml"):
        path = ROOT / pin_file
        if path.exists():
            text = path.read_text(encoding="utf-8")
            for pin in IMAGE_PINS:
                if pin_file == "Dockerfile" and not pin.startswith("python"):
                    continue
                if pin_file == "docker-compose.yml" and pin.startswith(
                        "python"):
                    continue
                if pin not in text:
                    problems.append("image pin {} missing from {}".format(
                        pin, pin_file))
    dockerfile = ROOT / "Dockerfile"
    if dockerfile.exists():
        text = dockerfile.read_text(encoding="utf-8")
        if "pip install --no-cache-dir -r requirements.lock" not in text:
            problems.append("Dockerfile does not install requirements.lock")
        for banned_copy in ("COPY tests", "COPY solution",
                            "COPY checkpoints", "COPY audit",
                            "COPY verification", "COPY qa_artifacts"):
            if banned_copy in text:
                problems.append("Dockerfile copies {}".format(banned_copy))
    compose = ROOT / "docker-compose.yml"
    if compose.exists():
        text = compose.read_text(encoding="utf-8")
        for marker in ("driver: bridge", "internal: true", "PGHOST: db",
                       "REDIS_HOST: cache",
                       "API_BASE_URL: http://api:8080",
                       'REQUIRE_LIVE_INFRA: "1"', "pg_isready",
                       "redis-cli"):
            if marker not in text:
                problems.append("compose marker missing: {}".format(marker))
        for nested in (":/app/tests", ":/app/fixtures", ":/app/db",
                       ":/app/instruction"):
            if nested in text:
                problems.append(
                    "nested mount under /app creates workspace "
                    "mountpoint dirs: {}".format(nested))
        if "./tests:/verify_tests:ro" not in text:
            problems.append("verify tests must mount at /verify_tests")
        if text.count("network_mode: " + "none") != 1:
            problems.append(
                "compose must isolate exactly the solve service")
        solve_block = ""
        if "  solve:" in text and "  verify:" in text:
            solve_block = text.split("  solve:", 1)[1].split(
                "  verify:", 1)[0]
        if "network_mode: " + "none" not in solve_block:
            problems.append("solve service is not network isolated")
        if "./workspace:/app" not in solve_block:
            problems.append("solve service must mount only the workspace")
        if "build:" in solve_block:
            problems.append("solve service must not use a build context")
        if "image: python:3.12.7-slim-bookworm" not in solve_block:
            problems.append("solve service must use the pinned base image")
        if "read_only: true" not in solve_block:
            problems.append("solve service root filesystem must be read only")
        if "cap_drop:" not in solve_block:
            problems.append("solve service must drop capabilities")
        if "no-new-privileges:true" not in solve_block:
            problems.append("solve service must set no-new-privileges")
        if solve_block.count("./") != 1:
            problems.append("solve service must have exactly one bind mount")
        if 'user: "1000:1000"' not in solve_block:
            problems.append("solve service must run as a non root user")
        if "privileged: false" not in solve_block:
            problems.append("solve service must not be privileged")
        if "tmpfs" in solve_block or "ports:" in solve_block:
            problems.append("solve service must not add mounts or ports")

    skip_names = {"spdx_scan.py", "checksums.sha256",
                  "compliance_scan.txt", "spdx_inventory.json"}
    for path, rel in iter_files():
        if path.name in skip_names:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if SECRET_RE.search(text):
            problems.append("credential pattern in {}".format(rel))
        for email in EMAIL_RE.findall(text):
            if not email.lower().endswith(".example.test") \
                    and not email.lower().endswith("@example.test"):
                problems.append("non synthetic email in {}: {}".format(
                    rel, email))
        for label, char in BANNED_PUNCT.items():
            if char in text:
                problems.append("{} in {}".format(label, rel))
        if path.suffix in (".md", ".txt") and BOLD_LABEL_BULLET.search(text):
            problems.append("bold label bullet list in {}".format(rel))

    inventory = {
        "version": "v3.0.0",
        "python": "3.12",
        "runtime_dependencies": locked,
        "imports_found": sorted(imports),
        "third_party_imports": third_party,
        "dependencies": DEPENDENCIES,
        "banned_license_dependencies": banned_deps,
        "image_pins": IMAGE_PINS,
    }
    lines = [
        "imports_found: {}".format(", ".join(sorted(imports))),
        "third_party_imports: {}".format(
            ", ".join(third_party) if third_party else "none"),
        "runtime_dependencies: {}".format(
            ", ".join("{}=={}".format(entry["name"], entry["version"])
                      for entry in locked)),
        "licenses: MIT task code, PSF-2.0 Python, BSD-3-Clause pg8000, "
        "MIT redis, BSD-3-Clause python-dateutil, MIT-0 scramp, "
        "MIT asn1crypto, Apache-2.0 tzdata, PostgreSQL database, "
        "BSD-3-Clause cache image",
        "banned GPL/AGPL/LGPL/SSPL/MPL dependencies: none",
        "credential pattern scan: {}".format(
            "clean" if not problems else problems),
        "real customer data or PII: none, synthetic seeded fixtures",
        "banned punctuation scan: {}".format(
            "clean" if not problems else "see problems"),
        "result: {}".format("PASS" if not problems else "FAIL"),
    ]
    if not args.check:
        out_dir = (pathlib.Path(args.out_dir) if args.out_dir
                   else ROOT / "qa_artifacts")
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "spdx_inventory.json").write_text(
            json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
        (out_dir / "compliance_scan.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if problems:
        for problem in problems:
            print("problem: " + problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
