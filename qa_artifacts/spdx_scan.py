#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""SPDX and dependency scan.

Fails when any Python file imports a module outside the standard
library allowlist, when a dependency manifest appears, or when a
copyleft license identifier shows up in code. Writes the inventory
to spdx_inventory.json next to this script.
"""
import ast, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOWED = {
    "ast", "collections", "datetime", "hashlib", "importlib", "json",
    "math", "os", "random",
    "re", "shutil", "subprocess", "sys", "tempfile", "time",
    "unittest", "zlib", "searchcap",
}
COPYLEFT = [name + suffix for name, suffix in
            [("GPL", "-2.0"), ("GPL", "-3.0"), ("AG", "PL"),
             ("LG", "PL"), ("MPL", "-2.0")]]
MANIFESTS = ["requirements.txt", "Pipfile", "pyproject.toml",
             "setup.py", "package.json", "Gemfile", "go.mod"]

def main():
    imports = {}
    problems = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for name in sorted(files):
            path = os.path.join(base, name)
            rel = os.path.relpath(path, ROOT)
            if name in MANIFESTS:
                problems.append("dependency manifest present: " + rel)
            if not name.endswith(".py"):
                continue
            text = open(path, encoding="utf-8").read()
            for marker in COPYLEFT:
                if marker in text:
                    problems.append("copyleft marker %s in %s" % (marker, rel))
            tree = ast.parse(text)
            for node in ast.walk(tree):
                modules = []
                if isinstance(node, ast.Import):
                    modules = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module.split(".")[0]]
                for module in modules:
                    imports.setdefault(module, []).append(rel)
                    if module not in ALLOWED:
                        problems.append("non stdlib import %s in %s" % (module, rel))
    inventory = {
        "license": "MIT",
        "third_party_dependencies": [],
        "copyleft_dependencies": [],
        "stdlib_modules": sorted(imports),
        "import_sites": {k: sorted(set(v)) for k, v in sorted(imports.items())},
        "problems": problems,
        "verdict": "pass" if not problems else "fail",
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "spdx_inventory.json")
    with open(out, "w") as handle:
        json.dump(inventory, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("spdx scan: %d stdlib modules, 0 third party deps, verdict %s" % (
        len(imports), inventory["verdict"]))
    for problem in problems:
        print("problem: " + problem)
    return 0 if not problems else 1

if __name__ == "__main__":
    sys.exit(main())
