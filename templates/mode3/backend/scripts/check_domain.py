"""domain/ dosyası model sınıfını ve deposunu birlikte tutar; sınır dosyada değil sınıftadır. Ayrıştırarak denetler."""

import ast
import sys
from pathlib import Path

QUERY = {"select", "insert", "update", "delete"}
TABLES = {"Repository", "PlatformRepository", "BoundRepository"}  # kurum tablosu, platform tablosu, kuruma bağlı platform tablosu
errors: list[str] = []


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(), str(path))


def is_model(node: ast.ClassDef) -> bool:
    return any(isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "__tablename__" for t in n.targets) for n in node.body)


def repository_of(node: ast.ClassDef) -> str | None:
    for base in node.bases:
        if isinstance(base, ast.Subscript) and getattr(base.value, "id", "") in TABLES:
            return getattr(base.slice, "id", None)
    return None


def queries(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Call) and getattr(n.func, "id", "") in QUERY for n in ast.walk(node))


for path in sorted(Path("src/app/domain").glob("*.py")):
    tree = parse(path)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    models = [n for n in classes if is_model(n)]
    repos = {repository_of(n) for n in classes if repository_of(n)}
    for node in tree.body:
        if not (isinstance(node, ast.ClassDef) and repository_of(node)) and queries(node):
            errors.append(f"{path}:{node.lineno}: sorgu yalnız depo sınıfında yazılır")
    for node in classes:
        if node.name.endswith("Repository") and not repository_of(node):
            errors.append(f"{path}:{node.lineno}: {node.name} ortak tabandan türemiyor: Repository[Kayıt]")
        if repository_of(node) and any(isinstance(n, ast.Raise) for n in ast.walk(node)):
            errors.append(f"{path}:{node.lineno}: {node.name} hata fırlatıyor; kural model sınıfında durur")
    for model in models:
        if model.name not in repos:
            errors.append(f"{path}: {model.name} için aynı dosyada Repository[{model.name}] sınıfı yok")
        methods = [n for n in model.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if any(isinstance(n, ast.AsyncFunctionDef) for n in methods):
            errors.append(f"{path}: {model.name} modelinde async metot var; veritabanı işi depodadır")

    # Depo dışındaki her fonksiyon ve metot kuraldır (model, değer sınıfı, yetki fonksiyonu); testi olmalı.
    rules = any(
        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        for node in tree.body if not (isinstance(node, ast.ClassDef) and repository_of(node))
        for n in ast.walk(node)
    )
    if rules and not Path(f"tests/rules/test_{path.stem}.py").exists():
        errors.append(f"{path}: içinde kural var ama tests/rules/test_{path.stem}.py yok")

for folder in ("features", "interface", "workers"):
    for path in sorted(Path("src/app", folder).rglob("*.py")):
        for n in ast.walk(parse(path)):
            name = getattr(n, "attr", None) or getattr(n, "id", None) or (n.name if isinstance(n, ast.alias) else None)
            if name and name.endswith("Repository"):
                errors.append(f"{path}:{getattr(n, 'lineno', 0)}: depoya UnitOfWork üzerinden erişilir ({name})")

for error in errors:
    print("İHLAL:", error)
sys.exit(1 if errors else 0)
