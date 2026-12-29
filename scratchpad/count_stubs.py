import ast
from pathlib import Path

stubs = []
total = 0
for path in sorted(Path("tests").glob("test_*.py")):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            total += 1
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                body = body[1:]
            if len(body) == 1 and isinstance(body[0], ast.Pass):
                stubs.append(f"{path.name}::{node.name}")

print(f"TOTAL_TEST_FUNCTIONS={total}")
print(f"PASS_ONLY_STUBS={len(stubs)}")
for s in stubs:
    print(s)
