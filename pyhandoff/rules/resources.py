import ast
import os
import stat

from pathlib import Path, PureWindowsPath

from ..core.resolver import Resolver
from .paths import get_path_type


# ============================================================
# PH004 - Missing referenced resources
# ============================================================

RULE_ID = "PH004"


# ============================================================
# Supported resource reading functions
# ============================================================

RESOURCE_FUNCTIONS = {
    # Python built-in
    "open",
    "io.open",

    # pygame
    "pygame.image.load",
    "pygame.mixer.Sound",
    "pygame.mixer.music.load",
    "pygame.font.Font",

    # Pillow
    "Image.open",
    "PIL.Image.open",

    # OpenCV
    "cv2.imread",

    # pandas
    "pd.read_csv",
    "pd.read_excel",
    "pd.read_json",
    "pandas.read_csv",
    "pandas.read_excel",
    "pandas.read_json",

    # numpy
    "np.load",
    "numpy.load",
}


# ============================================================
# Supported resource keyword arguments
# ============================================================

RESOURCE_KEYWORDS = {
    "file",
    "filename",
    "filepath",
    "filepath_or_buffer",
    "path",
    "path_or_buf",
    "fp",
}


# ============================================================
# Determine whether open() requires an existing file
# ============================================================

def requires_existing_file(node, resolver, position=1):
    mode_node = node.args[position] if len(node.args) > position else None
    for keyword in node.keywords:
        if keyword.arg is None:
            return None
        if keyword.arg == "mode":
            mode_node = keyword.value
    if mode_node is None:
        return True
    mode = resolver.resolve(mode_node)
    if not mode or mode.kind != "str":
        return None
    if any(char in mode.text for char in "wax"):
        return False
    return True if "r" in mode.text else None


# Extract resource argument
# ============================================================

def get_resource_argument(node):

    # Positional argument
    if node.args:
        return node.args[0]

    # Keyword argument
    for keyword in node.keywords:

        if keyword.arg in RESOURCE_KEYWORDS:
            return keyword.value

    return None


# ============================================================
# Determine whether the value is a resource candidate
# ============================================================

def is_resource_candidate(value):

    if not isinstance(value, str):
        return False

    if not value.strip():
        return False

    # Ignore null bytes and multiline strings
    if any(char in value for char in ("\x00", "\n", "\r")):
        return False

    # Ignore URLs and remote resources
    if "://" in value:
        return False

    # Ignore data URLs
    if value.lower().startswith("data:"):
        return False

    # Absolute paths are handled by PH001
    if get_path_type(value) is not None:
        return False

    return True


# ============================================================
# Check whether a project-local file exists
# ============================================================

def check_local_file(project_path, base_path, resource):

    try:

        windows_path = PureWindowsPath(resource)

        # Skip drive-relative and rooted Windows paths
        if windows_path.drive or windows_path.root:
            return "UNVERIFIED"

        # Skip paths requiring expansion
        if resource.startswith(("~", "$", "%")):
            return "UNVERIFIED"

        # Avoid interpreting Windows separators as POSIX names
        if os.name != "nt" and "\\" in resource:
            return "UNVERIFIED"

        # Skip special Windows file names
        if os.name == "nt":

            if ":" in resource:
                return "UNVERIFIED"

            if windows_path.is_reserved():
                return "UNVERIFIED"

        root = project_path.resolve()

        candidate = base_path / Path(resource)

        # Do not inspect resources outside the project
        resolved = candidate.resolve(strict=False)

        if not resolved.is_relative_to(root):
            return "UNVERIFIED"

        # Check file metadata without reading contents
        file_stat = resolved.stat()

        if stat.S_ISREG(file_stat.st_mode):
            return "FOUND"

        # Existing directory or special file
        return "UNVERIFIED"

    except (FileNotFoundError, NotADirectoryError):

        return "MISSING"

    except (OSError, ValueError, RuntimeError):

        return "UNVERIFIED"


# ============================================================
# Resolve resource status
# ============================================================

def get_resource_status(
    project_path,
    file_path,
    resource
):

    # First assume the project root is the working directory
    root_status = check_local_file(
        project_path,
        project_path,
        resource
    )

    if root_status == "FOUND":
        return "FOUND"

    if root_status == "UNVERIFIED":
        return "UNVERIFIED"

    # Check relative to the source file directory
    source_directory = project_path / file_path.parent

    if source_directory != project_path:

        source_status = check_local_file(
            project_path,
            source_directory,
            resource
        )

        if source_status == "FOUND":
            return "CWD_RISK"

        if source_status == "UNVERIFIED":
            return "UNVERIFIED"

    return "MISSING"


# ============================================================
# Inspect a single resource function call
# ============================================================

def inspect_resource_call(node, project_path, file_path, resolver):
    function_name = resolver.function_name(node)
    mode_position = None
    if function_name in RESOURCE_FUNCTIONS:
        argument = get_resource_argument(node)
        if function_name in {"open", "io.open"}:
            mode_position = 1
    elif isinstance(node.func, ast.Attribute) and node.func.attr in {
        "open", "read_text", "read_bytes"
    }:
        argument = node.func.value
        receiver = resolver.resolve(argument)
        if not receiver or receiver.kind != "path":
            return None
        function_name = f"Path.{node.func.attr}"
        if node.func.attr == "open":
            mode_position = 0
    else:
        return None

    value = resolver.resolve(argument)
    if not value or value.kind == "number" or not is_resource_candidate(value.text):
        return None

    reading = True
    if mode_position is not None:
        reading = requires_existing_file(node, resolver, mode_position)
        if reading is False:
            return None

    resource = value.text
    if reading is None:
        status = "UNVERIFIED"
    elif value.anchored:
        # __file__ was substituted with the project-relative source path.
        # Do not try a second, unrelated working directory.
        status = check_local_file(project_path, project_path, resource)
    else:
        status = get_resource_status(project_path, file_path, resource)

    rule = {"MISSING": RULE_ID, "CWD_RISK": "PH003"}.get(status)
    return {
        "rule": rule,
        "file": file_path,
        "line": argument.lineno,
        "resource": resource,
        "origins": value.origins,
        "anchored": value.anchored,
        "function": function_name,
        "status": status,
        "severity": "warning" if rule else "info",
    }


def inspect_resources(
    tree,
    project_path,
    file_path,
    resolver=None,
    reach=None,
):

    resolver = resolver or Resolver(tree, file_path)
    resources = []

    for node in ast.walk(tree):

        if not isinstance(node, ast.Call) or (reach and not reach.reachable(node)):
            continue

        result = inspect_resource_call(
            node,
            project_path,
            file_path,
            resolver,
        )

        if result:
            resources.append(result)

    return sorted(
        resources,
        key=lambda item: item["line"]
    )
