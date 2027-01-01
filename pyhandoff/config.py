VERSION = "0.2.0"

AUTHOR = "Jasonnbe"

DESCRIPTION = "Python Project Portability Inspector"


# Directories excluded from scanning
IGNORE_DIRS = {
    ".venv",
    "venv",
    "__pycache__",
    ".git",
    ".idea",
    ".vscode",
    "node_modules",
    "build",
    "dist",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
}


# Import name to distribution name mapping
IMPORT_PACKAGE_MAP = {
    "PIL": "pillow",
    "yaml": "pyyaml",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
    "Crypto": "pycryptodome",
    "dateutil": "python-dateutil",
    "serial": "pyserial",
    "flask_sqlalchemy": "flask-sqlalchemy",
}