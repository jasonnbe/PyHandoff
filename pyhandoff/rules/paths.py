import ast

from ..core.readers import READERS, DIRECTORY_READERS
from ..core.resolver import Resolver

from pathlib import PureWindowsPath, PurePosixPath


# ============================================================
# PH001 - Hardcoded absolute paths
# ============================================================

RULE_ID = "PH001"


# ============================================================
# Supported path-related functions
# ============================================================

PATH_FUNCTIONS = {
    # Python built-in functions
    "open",
    "io.open",

    # pathlib
    "Path",
    "PurePath",
    "PureWindowsPath",
    "PurePosixPath",
    "pathlib.Path",
    "pathlib.PurePath",
    "pathlib.PureWindowsPath",
    "pathlib.PurePosixPath",

    # os
    "os.chdir",
    "os.listdir",
    "os.scandir",
    "os.walk",
    "os.mkdir",
    "os.makedirs",
    "os.remove",
    "os.unlink",
    "os.rmdir",
    "os.stat",
    "os.chmod",

    # os.path
    "os.path.exists",
    "os.path.isfile",
    "os.path.isdir",
    "os.path.join",
    "os.path.abspath",
    "os.path.getsize",
    "os.path.realpath",

    # shutil
    "shutil.rmtree",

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
    "cv2.imwrite",

    # pandas
    "pd.read_csv",
    "pd.read_excel",
    "pd.read_json",
    "pandas.read_csv",
    "pandas.read_excel",
    "pandas.read_json",

    # numpy
    "np.load",
    "np.save",
    "numpy.load",
    "numpy.save",
}


# ============================================================
# Functions with multiple path arguments
# ============================================================

MULTI_PATH_FUNCTIONS = {
    "os.rename": (0, 1),
    "os.replace": (0, 1),
    "shutil.copy": (0, 1),
    "shutil.copy2": (0, 1),
    "shutil.copyfile": (0, 1),
    "shutil.move": (0, 1),
    "shutil.copytree": (0, 1),
    "pygame.image.save": (1,),
}


# ============================================================
# Path-related variable names
# ============================================================

PATH_VARIABLE_NAMES = {
    "path",
    "paths",
    "file",
    "filename",
    "filepath",
    "directory",
    "dir",
    "folder",
    "root",
    "base_dir",
    "base_path",
    "project_root",
    "data_dir",
    "data_path",
    "config_path",
    "asset_path",
    "assets_path",
    "image_path",
    "output_path",
    "input_path",
    "model_path",
    "save_path",
    "log_path",
    "font_path",
}


PATH_VARIABLE_SUFFIXES = (
    "_path",
    "_paths",
    "_dir",
    "_directory",
    "_folder",
    "_file",
    "_filename",
    "_filepath",
    "_root",
)


# ============================================================
# Path-related keyword arguments
# ============================================================

PATH_KEYWORDS = {
    "path",
    "file",
    "filename",
    "filepath",
    "filepath_or_buffer",
    "path_or_buf",
    "directory",
    "src",
    "dst",
}


# ============================================================
# Determine the absolute path type
# ============================================================

def get_path_type(value):

    if not isinstance(value, str):
        return None

    if not value:
        return None

    # Ignore common URL schemes
    if value.lower().startswith((
        "http://",
        "https://",
        "ftp://",
        "s3://",
        "gs://",
        "data:",
    )):
        return None

    # UNC network paths
    if value.startswith(("\\\\", "//")):

        if PureWindowsPath(value).is_absolute():
            return "UNC"

    # Windows absolute paths
    if PureWindowsPath(value).is_absolute():
        return "Windows"

    # Linux / macOS / POSIX absolute paths
    if PurePosixPath(value).is_absolute():
        return "POSIX"

    return None


# ============================================================
# Determine whether a variable represents a path
# ============================================================

def is_path_variable(name):

    if not isinstance(name, str):
        return False

    name = name.lower()

    if name in PATH_VARIABLE_NAMES:
        return True

    return name.endswith(PATH_VARIABLE_SUFFIXES)


# ============================================================
# Create path issue
# ============================================================

def create_path_issue(node, value, file_path):

    path_type = get_path_type(value)

    if path_type is None:
        return None

    return {
        "rule": RULE_ID,
        "file": file_path,
        "line": node.lineno,
        "column": node.col_offset + 1,
        "path": value,
        "type": path_type,
        "severity": "warning",
    }


# ============================================================
# Check a statically known path
# ============================================================

def check_expression(node, file_path, resolver, observed=None):
    value = resolver.resolve(node)
    if observed is not None and (value.kind != "number" if value else not isinstance(node, ast.Constant)):
        observed[node] = value is not None
    if not value or value.anchored or value.kind == "number":
        return None
    issue = create_path_issue(node, value.text, file_path)
    if issue:
        issue["origins"] = value.origins
    return issue


def check_function_call(node, file_path, resolver, observed=None):

    issues = []

    function_name = resolver.function_name(node)

    # Determine which arguments contain paths
    if function_name in MULTI_PATH_FUNCTIONS:

        positions = MULTI_PATH_FUNCTIONS[function_name]

    elif function_name in PATH_FUNCTIONS or function_name in READERS or function_name in DIRECTORY_READERS:

        positions = (0,)

    else:
        return issues

    # Check positional arguments
    for position in positions:

        if position >= len(node.args):
            continue

        argument = node.args[position]

        issue = check_expression(argument, file_path, resolver, observed)

        if issue:
            issues.append(issue)

    # Check keyword arguments
    for keyword in node.keywords:

        if (keyword.arg not in PATH_KEYWORDS and keyword.arg not in READERS.get(function_name, ())
                and keyword.arg != DIRECTORY_READERS.get(function_name, "")):
            continue

        issue = check_expression(keyword.value, file_path, resolver, observed)

        if issue:
            issues.append(issue)

    return issues


# ============================================================
# Check variable assignments
# ============================================================

def check_assignment(node, file_path, resolver, observed=None):

    issues = []

    if isinstance(node, ast.Assign):

        targets = node.targets
        value = node.value

    elif isinstance(node, ast.AnnAssign):

        targets = [node.target]
        value = node.value

    else:
        return issues

    if value is None:
        return issues

    for target in targets:

        # Example: image_path = "D:/Game/player.png"
        if isinstance(target, ast.Name):

            variable_name = target.id

        # Example: self.image_path = "D:/Game/player.png"
        elif isinstance(target, ast.Attribute):

            variable_name = target.attr

        else:
            continue

        if not is_path_variable(variable_name):
            continue

        # Names like "path" and "root" also describe graphs and trees. Require
        # actual string/path evidence before counting a name-only assignment.
        if not resolver.inferred(value) and value not in resolver.path_nodes:
            continue
        issue = check_expression(value, file_path, resolver, observed)

        if issue:
            issues.append(issue)

    return issues


# ============================================================
# Inspect a single AST
# ============================================================

def inspect_paths(tree, file_path, resolver=None, reach=None, metrics=None):
    observed = {} if metrics is not None else None

    resolver = resolver or Resolver(tree, file_path)

    issues = []

    for node in reach.nodes if reach else ast.walk(tree):
        if reach and not reach.reachable(node):
            continue

        # Inspect function calls
        if isinstance(node, ast.Call):

            issues.extend(
                check_function_call(
                    node,
                    file_path,
                    resolver, observed,
                )
            )

        # Inspect variable assignments
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):

            issues.extend(
                check_assignment(
                    node,
                    file_path,
                    resolver, observed,
                )
            )

    if metrics is not None:
        metrics["expressions"] += len(observed)
        metrics["unknown_expressions"] += sum(not resolved for resolved in observed.values())

    # Remove duplicate findings
    unique_issues = {}

    for issue in issues:

        key = (
            issue["file"],
            issue["line"],
            issue["column"],
            issue["path"],
        )

        unique_issues[key] = issue

    return sorted(
        unique_issues.values(),
        key=lambda issue: (
            issue["line"],
            issue["column"]
        )
    )
