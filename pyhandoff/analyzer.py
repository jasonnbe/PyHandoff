from .rules.environment import inspect_environment
import ast
from collections import Counter
import sys
import tokenize

from .core.notebooks import parse_notebook
from .core.project import ProjectIndex, module_name
from importlib.util import resolve_name
from .core.targets import Reachability
from .core.resolver import Resolver
from .rules.paths import inspect_paths
from .rules.platform import inspect_platform
from .rules.external import inspect_external
from .rules.resources import inspect_resources
from .rules.runtime import inspect_runtime


def parse_python_file(file_path):
    if file_path.suffix.lower() == ".ipynb":
        return parse_notebook(file_path)
    with tokenize.open(file_path) as f:
        source_code = f.read()

    return ast.parse(
        source_code,
        filename=str(file_path)
    )


def relative_candidate(node, value, resolver, source):
    """Resolve a dotted name without importing the package."""
    if not value.startswith(".") or resolver.function_name(node) != "importlib.import_module":
        return value
    package = node.args[1] if len(node.args) > 1 else next(
        (kw.value for kw in node.keywords if kw.arg == "package"), None)
    base = resolver.resolve(package)
    if base and base.kind == "str":
        name = base.text
    elif resolver.names.get(package) in {"__name__", "__package__"} and source:
        name = module_name(source)
        if source.stem != "__init__" and package.id == "__package__":
            name = name.rpartition(".")[0]
    else:
        return ""
    try:
        return resolve_name(value, name)
    except (ImportError, ValueError):
        return ""


def main_guard(tree):
    for stmt in tree.body:
        if not isinstance(stmt, ast.If):
            continue
        test = stmt.test
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq):
            a, b = test.left, test.comparators[0]
            if isinstance(a, ast.Constant):
                a, b = b, a
            if isinstance(a, ast.Name) and a.id == "__name__" and isinstance(b, ast.Constant) and b.value == "__main__":
                return True
    return False


def extract_imports(tree, reach=None, resolver=None, dynamic=None, file_path=None, injected=None):
    imports = set()
    routed = set()

    for node in reach.nodes if reach else ast.walk(tree):
        if reach and not reach.reachable(node):
            continue

        if reach and reach.nodes.get(node, reach.root).optional:
            continue

        if resolver and isinstance(node, ast.Call):
            function = resolver.function_name(node)
            if function in {"exec", "eval", "builtins.exec", "builtins.eval"} and dynamic is not None:
                dynamic.append(dict(file=file_path, line=node.lineno, function=function,
                                    reason="RUNTIME_CODE", candidates=[]))
            arg = resolver.import_argument(node)
            if arg is None:
                continue
            value = resolver.resolve(arg)
            options = resolver.choices.get(arg)
            values = [value] if value else options.values if options else ()
            names = []
            for candidate in values:
                if candidate.kind == "str":
                    name = relative_candidate(node, candidate.text, resolver, file_path)
                    if name and all(p.isidentifier() for p in name.split(".")):
                        names.append({"module": name})
            if value and names:
                imports.add(names[0]["module"].partition(".")[0])
            elif dynamic is not None:
                dynamic.append(dict(file=file_path, line=node.lineno, function=function,
                                    reason="DYNAMIC_IMPORT", candidates=names))

        destination = routed if reach and node in reach.path_imports else imports
        if isinstance(node, ast.Import):
            for alias in node.names:
                destination.add(alias.name.split(".")[0])

        elif isinstance(node, ast.ImportFrom):

            if node.module and node.level == 0:
                destination.add(node.module.split(".")[0])

    if injected is not None:
        injected.update(routed - imports)
    return imports | routed


def tracked(items, label, progress):
    if not progress:
        yield from items
        return
    total = len(items)
    for index, path in enumerate(items):
        progress.update(label, index, total, path)
        yield path
    if total:
        progress.update(label, total, total, None)


def analyze_project(project_path, python_files, local_modules=None, target="all", dynamic=None, progress=None, metrics=None, cache=None, syntax=None, path_imports=None, guards=None):

    if local_modules is None:
        python_files = list(python_files)
        local_modules = get_local_modules(project_path, python_files)

    project_imports = {}
    errors = []
    path_issues = []
    resources = []
    environment_variables = []
    platform_issues = []

    trees = {}
    dynamic_calls = []
    for file_path in tracked(python_files, "Parsing", progress):
        relative_path = file_path.relative_to(project_path)
        if cache and relative_path.as_posix() in cache.entries:
            trees[relative_path] = None
            continue
        try:
            tree = parse_python_file(file_path)
            trees[relative_path] = tree
            errors.extend((relative_path, msg) for msg in getattr(tree, "diagnostics", ()))
        except (SyntaxError, OSError, UnicodeError, ValueError, RecursionError) as error:
            errors.append((relative_path, str(error)))

    index = ProjectIndex(trees, target, loader=lambda path: parse_python_file(project_path / path))
    for relative_path in tracked(trees, "Analyzing", progress):
        tree = trees[relative_path]
        if tree is None:
            imports, paths, variables, platform, pending, measured, feature, injected, guarded = cache.entries[relative_path.as_posix()]
            if guards is not None and guarded:
                guards.add(relative_path.as_posix())
            if syntax is not None:
                syntax[relative_path] = feature
            if injected and path_imports is not None:
                path_imports[relative_path] = set(injected)
            project_imports[relative_path] = set(imports)
            path_issues.extend(paths)
            environment_variables.extend(variables)
            platform_issues.extend(platform)
            dynamic_calls.extend(pending)
            metrics.update(measured)
            cache.stats["reused"] += 1
            cache.stats["analyzed"] -= 1
            continue
        try:
            if cache:
                index.consumer = relative_path
            guarded = main_guard(tree)
            if guarded and guards is not None:
                guards.add(relative_path.as_posix())
            # Extract imports
            resolver = Resolver(tree, relative_path, target=target, project=index)
            reach = Reachability(tree, resolver, target, local_modules)
            pending = []
            measured = Counter() if metrics is not None else None
            injected = set()
            imports = extract_imports(tree, reach, resolver, pending, relative_path, injected)
            if relative_path.as_posix() == "setup.py":
                imports.discard("setuptools")

            # PH001 - Absolute paths
            file_path_issues = inspect_paths(
                tree,
                relative_path,
                resolver,
                reach, metrics=measured,
            )

            # PH003 / PH004 - Resources
            file_resources = inspect_resources(
                tree,
                project_path,
                relative_path,
                resolver,
                reach,
                pending,
            )

            # PH201 / PH202 - Environment variables
            file_environment = inspect_environment(
                tree,
                relative_path,
                reach, metrics=measured,
            )

            file_platform = inspect_platform(
                tree, relative_path, local_modules, resolver=resolver, reach=reach
            )
            file_platform.extend(inspect_external(tree, relative_path, resolver, reach=reach, dynamic=pending, metrics=measured))
            file_platform.extend(inspect_runtime(tree, relative_path, resolver, reach=reach))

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

        if hasattr(tree, "cells"):
            for records in (file_path_issues, file_resources, file_environment, file_platform, pending):
                for item in records:
                    if item["line"] in tree.cells:
                        item["cell"], item["cell_line"] = tree.cells[item["line"]]

        if injected and path_imports is not None:
            path_imports[relative_path] = injected
        if syntax is not None:
            syntax[relative_path] = reach.syntax
        # Resource existence, cwd and candidate paths must always reflect the live filesystem.
        if (cache and not file_resources and not getattr(tree, "diagnostics", ())
                and relative_path.as_posix() in cache.hashes
                and not any("resource" in c for p in pending for c in p["candidates"])):
            cache.entries[relative_path.as_posix()] = (
                imports, file_path_issues, file_environment, file_platform,
                sorted(pending, key=lambda item: item["line"]), measured, reach.syntax, injected, guarded)
        if metrics is not None:
            metrics.update(measured)
        if dynamic is not None:
            dynamic_calls.extend(sorted(pending, key=lambda item: item["line"]))
        # Save analysis results
        project_imports[relative_path] = imports

        path_issues.extend(file_path_issues)

        resources.extend(file_resources)

        environment_variables.extend(file_environment)
        platform_issues.extend(file_platform)

    if cache and not errors:
        cache.save(index)
    if dynamic is not None:
        # A wrapper that always reads a constant file was checked at its definition.
        definite = {(r["file"], r["line"], r["function"], r["resource"]) for r in resources}
        for item in dynamic_calls:
            if item["reason"] == "CALL_ARGUMENT" and all(
                (item["definition"], item["definition_line"], item["function"], c["resource"]) in definite
                for c in item["candidates"]
            ):
                continue
            dynamic.append(item)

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
        if relative_path.suffix.lower() == ".ipynb":
            continue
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
