from .rules.environment import inspect_environment
import ast
import sys
import tokenize

from .core.targets import Reachability
from .core.resolver import Resolver
from .rules.paths import inspect_paths
from .rules.platform import inspect_platform
from .rules.external import inspect_external
from .rules.resources import inspect_resources


def parse_python_file(file_path):
    with tokenize.open(file_path) as f:
        source_code = f.read()

    return ast.parse(
        source_code,
        filename=str(file_path)
    )


def extract_imports(tree, reach=None):
    imports = set()

    for node in ast.walk(tree):
        if reach and not reach.reachable(node):
            continue

        if isinstance(node, ast.Import):

            for alias in node.names:
                imports.add(alias.name.split(".")[0])

        elif isinstance(node, ast.ImportFrom):

            if node.module and node.level == 0:
                imports.add(node.module.split(".")[0])

    return imports


def analyze_project(project_path, python_files, local_modules=None, target="all"):

    if local_modules is None:
        python_files = list(python_files)
        local_modules = get_local_modules(project_path, python_files)

    project_imports = {}
    errors = []
    path_issues = []
    resources = []
    environment_variables = []
    platform_issues = []

    for file_path in python_files:

        relative_path = file_path.relative_to(project_path)

        try:

            # Parse Python source code
            tree = parse_python_file(file_path)

            # Extract imports
            resolver = Resolver(tree, relative_path, target=target)
            reach = Reachability(tree, resolver, target, local_modules)
            imports = extract_imports(tree, reach)

            # PH001 - Absolute paths
            file_path_issues = inspect_paths(
                tree,
                relative_path,
                resolver,
                reach,
            )

            # PH003 / PH004 - Resources
            file_resources = inspect_resources(
                tree,
                project_path,
                relative_path,
                resolver,
                reach,
            )

            # PH201 / PH202 - Environment variables
            file_environment = inspect_environment(
                tree,
                relative_path,
                reach,
            )

            file_platform = inspect_platform(
                tree, relative_path, local_modules, resolver=resolver, reach=reach
            )
            file_platform.extend(inspect_external(tree, relative_path, resolver, reach=reach))

        except (
            SyntaxError,
            OSError,
            UnicodeError,
            ValueError,
            RecursionError
        ) as error:

            errors.append(
                (relative_path, str(error))
            )

            continue

        # Save analysis results
        project_imports[relative_path] = imports

        path_issues.extend(file_path_issues)

        resources.extend(file_resources)

        environment_variables.extend(file_environment)
        platform_issues.extend(file_platform)

    return (
        project_imports,
        errors,
        path_issues,
        resources,
        environment_variables,
        platform_issues,
    )

def get_local_modules(project_path, python_files):
    local_modules = set()

    for file_path in python_files:

        relative_path = file_path.relative_to(project_path)
        parts = relative_path.parts

        if len(parts) == 1:
            local_modules.add(file_path.stem)

        else:
            local_modules.add(parts[0])

        if parts[0] == "src" and len(parts) >= 2:

            if len(parts) == 2:
                local_modules.add(file_path.stem)

            else:
                local_modules.add(parts[1])

    return local_modules


def classify_imports(project_imports, local_modules):

    standard_library = set()
    third_party = set()
    local = set()

    all_imports = set()

    for imports in project_imports.values():
        all_imports.update(imports)

    for module in all_imports:

        if module in local_modules:
            local.add(module)

        elif module in sys.stdlib_module_names or module == "tomllib":
            standard_library.add(module)

        else:
            third_party.add(module)

    return {
        "standard": standard_library,
        "third_party": third_party,
        "local": local
    }
