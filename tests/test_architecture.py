import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = (
    "onboarding.py",
    "offboarding.py",
    "password_reset.py",
    "inventory.py",
)


def test_workflows_do_not_import_sqlite():
    for name in WORKFLOWS:
        tree = ast.parse((ROOT / "src" / "helpdesk" / name).read_text(encoding="utf-8"))
        imported: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        assert "sqlite3" not in imported
        assert "helpdesk.sqlite_directory" not in imported


def test_sample_data_has_no_secrets_or_password_fields():
    data = ROOT / "data"
    for path in data.iterdir():
        text = path.read_text(encoding="utf-8").casefold()
        assert "password" not in text
        assert "secret" not in text
        assert "@gmail." not in text
        assert "sk_live" not in text
