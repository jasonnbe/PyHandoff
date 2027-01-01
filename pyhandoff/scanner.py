import os
from pathlib import Path

from .config import IGNORE_DIRS


def scan_python_files(project_path):
    python_files = []

    for root, dirs, files in os.walk(project_path):

        # Skip ignored directories
        dirs[:] = [
            d for d in dirs
            if d not in IGNORE_DIRS
        ]

        for file in files:

            if file.endswith(".py"):
                file_path = Path(root) / file
                python_files.append(file_path)

    return sorted(python_files)