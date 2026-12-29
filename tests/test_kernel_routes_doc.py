"""Keep the kernel reference docs in sync with the source tree."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIP = ROOT / "docs/SHIP_ARCHITECTURE.md"
HUB = ROOT / "docs/hub_state_v1.md"


def test_ship_architecture_routes_match_server():
    server = ROOT / "tools/verdance_kernel/server.py"
    tree = ast.parse(server.read_text(encoding="utf-8-sig"))
    served = {
        f"{handler.name[3:]} {node.value}"
        for handler in ast.walk(tree)
        if isinstance(handler, ast.FunctionDef) and handler.name in ("do_GET", "do_POST")
        for node in ast.walk(handler)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and node.value.startswith("/api/")
    }

    # Expand the old /api/a|b shorthand too, so stale alternatives are reported.
    documented = set()
    for method, paths in re.findall(r"(?:(GET|POST)\s+)?/api/([\w./-]+(?:\|[\w.-]+)*)",
                                    SHIP.read_text(encoding="utf-8")):
        for path in paths.split("|"):
            documented.add(f"{method} /api/{path}".strip())
    assert served == documented, (
        f"Undocumented: {sorted(served - documented)}\n"
        f"Not served: {sorted(documented - served)}"
    )


def test_kernel_docs_cite_existing_tools():
    missing = [
        f"{doc.name}: {path}"
        for doc in (SHIP, HUB)
        for path in re.findall(r"\btools/[\w./-]+\.py\b", doc.read_text(encoding="utf-8"))
        if not (ROOT / path).is_file()
    ]
    assert not missing, f"Missing tools: {missing}"
