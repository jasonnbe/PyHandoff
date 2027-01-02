import ast
import re
from urllib.parse import urlsplit

from ..core.readers import READERS
from .paths import PATH_FUNCTIONS


NETWORK_PREFIXES = (
    "requests.", "httpx.", "aiohttp.", "urllib.request.", "urllib3.",
    "websockets.", "websocket.",
)
NETWORK_EXACT = {
    "urllib.request.urlopen", "urllib.request.Request",
    "socket.create_connection", "http.client.HTTPConnection", "http.client.HTTPSConnection",
    "smtplib.SMTP", "smtplib.SMTP_SSL", "ftplib.FTP", "ftplib.FTP_TLS",
    "poplib.POP3", "imaplib.IMAP4", "telnetlib.Telnet",
}
DB_FUNCTIONS = {
    "sqlite3.connect", "aiosqlite.connect", "duckdb.connect",
    "psycopg2.connect", "psycopg.connect", "pymysql.connect", "MySQLdb.connect",
    "mysql.connector.connect", "cx_Oracle.connect", "oracledb.connect",
    "pyodbc.connect", "pymssql.connect",
    "sqlalchemy.create_engine", "sqlalchemy.engine.create_engine",
    "sqlalchemy.ext.asyncio.create_async_engine", "sqlmodel.create_engine",
    "databases.Database", "pymongo.MongoClient", "motor.motor_asyncio.AsyncIOMotorClient",
    "redis.Redis", "redis.StrictRedis", "redis.from_url", "aioredis.from_url",
}
FONT_FUNCTIONS = {
    "pygame.font.SysFont", "PIL.ImageFont.truetype", "ImageFont.truetype",
    "matplotlib.font_manager.findfont", "matplotlib.font_manager.FontProperties",
    "tkinter.font.Font", "tkinter.font.nametofont",
}
HARDWARE_PREFIXES = (
    "torch.cuda", "torch.backends.cuda", "torch.backends.mps", "torch.version.cuda",
    "torch.xpu", "tensorflow.test.is_gpu_available", "tensorflow.test.gpu_device_name",
    "tensorflow.config.list_physical_devices", "tensorflow.config.experimental.list_physical_devices",
    "onnxruntime.get_available_providers", "numba.cuda", "cupy.", "pycuda.",
)
HARDWARE_MODULES = {"cupy", "cupyx", "pycuda", "tensorrt", "torch_directml"}
HOME_FUNCTIONS = {"os.path.expanduser", "pathlib.Path.home", "Path.home"}
PATH_CALLS = set(PATH_FUNCTIONS) | set(READERS)
LOCALE_DIRECTIVES = re.compile(r"%(?:[aAbBcpxXZ%])")
SECRET_DSN_HOST = re.compile(r"(?:^|\s)host\s*=\s*([^\s]+)", re.I)


def _url_detail(text):
    if "://" not in text:
        return None
    try:
        parts = urlsplit(text)
        host = parts.hostname
        if not parts.scheme or not host:
            return None
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.split("+", 1)[0].lower()
    if not scheme:
        return None
    if ":" in host:
        host = f"[{host}]"
    return f"{scheme}://{host}" + (f":{port}" if port else "")


def _resolved(node, resolver):
    value = resolver.resolve(node)
    if value and value.kind == "str":
        return value.text
    return None


def _keyword(node, *names):
    for keyword in node.keywords:
        if keyword.arg in names:
            return keyword.value
    return None


def _resolved_scalar(node, resolver):
    value = resolver.resolve(node)
    if value:
        return value.text
    return None


def _call_values(node, resolver):
    for arg in node.args:
        text = _resolved(arg, resolver)
        if text:
            yield text
        if isinstance(arg, ast.Tuple) and arg.elts:
            first = _resolved(arg.elts[0], resolver)
            if first:
                second = _resolved_scalar(arg.elts[1], resolver) if len(arg.elts) > 1 else None
                yield f"{first}:{second}" if second else first
    for keyword in node.keywords:
        text = _resolved(keyword.value, resolver)
        if text:
            yield text


def _network_detail(node, function, resolver):
    if function.startswith(NETWORK_PREFIXES) or function in NETWORK_EXACT:
        pass
    elif isinstance(node.func, ast.Attribute) and node.func.attr in {"connect", "connect_ex"}:
        receiver = node.func.value
        if isinstance(receiver, ast.Call) and resolver.function_name(receiver) == "socket.socket":
            pass
        else:
            return None
    else:
        return None
    candidates = list(_call_values(node, resolver))
    for text in candidates:
        detail = _url_detail(text)
        if detail:
            return detail
    if function in {"socket.create_connection", "http.client.HTTPConnection", "http.client.HTTPSConnection"} or (
        isinstance(node.func, ast.Attribute) and node.func.attr in {"connect", "connect_ex"}
    ):
        for text in candidates:
            if "://" in text:
                continue
            if text:
                return text if re.fullmatch(r"[^\s:@/\\]+(?::\d{1,5})?", text) else None
    return None


def _database_detail(node, function, resolver):
    if function not in DB_FUNCTIONS:
        return None
    target = None
    for text in _call_values(node, resolver):
        if "://" in text:
            detail = _url_detail(text)
            if detail:
                target = detail
                break
        if "=" in text and " " in text:
            match = SECRET_DSN_HOST.search(text)
            if match:
                target = match.group(1)
                break
        if function.startswith(("sqlite3.", "aiosqlite.", "duckdb.")):
            if text.startswith((":memory:", "file::memory:")):
                return None
            target = text
            break
    host = _keyword(node, "host", "hostname", "server")
    if host is not None:
        host_text = _resolved(host, resolver)
        if host_text:
            port = _keyword(node, "port")
            port_text = _resolved_scalar(port, resolver) if port is not None else None
            target = f"{host_text}:{port_text}" if port_text else host_text
    if target:
        return f"{function} ({target})"
    return function


def _font_detail(node, function, resolver):
    if function not in FONT_FUNCTIONS:
        return None
    if function in {"PIL.ImageFont.truetype", "ImageFont.truetype"}:
        argument = node.args[0] if node.args else _keyword(node, "font")
        text = _resolved(argument, resolver) if argument is not None else None
        if text and ("/" in text or "\\" in text):
            return None
        return text or function
    if function == "pygame.font.SysFont":
        argument = node.args[0] if node.args else _keyword(node, "name")
        text = _resolved(argument, resolver) if argument is not None else None
        return text or function
    if function in {"tkinter.font.Font", "matplotlib.font_manager.FontProperties"}:
        argument = _keyword(node, "family")
        if argument is not None:
            text = _resolved(argument, resolver)
            if text:
                return text
            if isinstance(argument, (ast.List, ast.Tuple)) and argument.elts:
                text = _resolved(argument.elts[0], resolver)
                if text:
                    return text
        if function == "tkinter.font.Font" and node.args:
            text = _resolved(node.args[0], resolver)
            if text:
                return text
        return None
    argument = node.args[0] if node.args else _keyword(node, "family")
    text = _resolved(argument, resolver) if argument is not None else None
    return text or function


def _hardware_detail(node, resolver):
    if not isinstance(node, ast.Call):
        return None
    name = resolver.function_name(node)
    if name in {"torch.device", "tensorflow.device", "tf.device"} or name.endswith(".device"):
        for arg in node.args:
            text = _resolved(arg, resolver)
            if text and any(token in text.lower() for token in ("cuda", "mps", "xpu", "gpu")):
                return f"{name}({text})"
    if name.startswith(HARDWARE_PREFIXES):
        return name
    for argument in [*node.args, *(keyword.value for keyword in node.keywords)]:
        for child in ast.walk(argument):
            if isinstance(child, ast.Attribute):
                qualified = resolver.names.get(child, "")
                if qualified.startswith(HARDWARE_PREFIXES):
                    return qualified
    return None


def inspect_runtime(tree, file_path, resolver, reach=None):
    issues = []
    seen = set()
    nodes = list(reach.nodes) if reach else list(ast.walk(tree))
    for node in nodes:
        if reach and not reach.reachable(node):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                modules = [node.module] if node.module else []
            for module in modules:
                root = module.partition(".")[0]
                if root in HARDWARE_MODULES:
                    key = ("PH505", node.lineno)
                    if key not in seen:
                        seen.add(key)
                        issues.append(dict(rule="PH505", file=file_path, line=node.lineno, detail=root))
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            if value is not None and not any(isinstance(child, ast.Call) for child in ast.walk(value)):
                for child in ast.walk(value):
                    if isinstance(child, (ast.Attribute, ast.Name)):
                        name = resolver.names.get(child, "")
                        if name.startswith(HARDWARE_PREFIXES):
                            key = ("PH505", node.lineno)
                            if key not in seen:
                                seen.add(key)
                                issues.append(dict(rule="PH505", file=file_path, line=node.lineno, detail=name))
            continue
        if not isinstance(node, ast.Call):
            continue
        function = resolver.function_name(node)
        detail = None
        if function in HOME_FUNCTIONS or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "expanduser"
        ):
            detail = function or "expanduser()"
        elif function in PATH_CALLS or (
            isinstance(node.func, ast.Attribute) and node.func.attr in {"read_text", "read_bytes", "open", "iterdir"}
        ):
            values = [*node.args, *(keyword.value for keyword in node.keywords)]
            for argument in values:
                text = _resolved(argument, resolver)
                if text and text.startswith(("~", "$HOME", "%USERPROFILE%")):
                    detail = f"{function} {text}".strip()
                    break
        if detail:
            key = ("PH005", node.lineno, detail)
            if key not in seen:
                seen.add(key)
                issues.append(dict(rule="PH005", file=file_path, line=node.lineno, detail=detail))
        detail = _network_detail(node, function, resolver)
        if detail:
            key = ("PH502", node.lineno, detail)
            if key not in seen:
                seen.add(key)
                issues.append(dict(rule="PH502", file=file_path, line=node.lineno, detail=detail))
        detail = _database_detail(node, function, resolver)
        if detail:
            key = ("PH503", node.lineno, detail)
            if key not in seen:
                seen.add(key)
                issues.append(dict(rule="PH503", file=file_path, line=node.lineno, detail=detail))
        detail = _font_detail(node, function, resolver)
        if detail:
            key = ("PH504", node.lineno, detail)
            if key not in seen:
                seen.add(key)
                issues.append(dict(rule="PH504", file=file_path, line=node.lineno, detail=detail))
        detail = _hardware_detail(node, resolver)
        if detail:
            key = ("PH505", node.lineno)
            if key not in seen:
                seen.add(key)
                issues.append(dict(rule="PH505", file=file_path, line=node.lineno, detail=detail))
        detail = _locale_detail(node, function, resolver)
        if detail:
            key = ("PH506", node.lineno, detail)
            if key not in seen:
                seen.add(key)
                issues.append(dict(rule="PH506", file=file_path, line=node.lineno, detail=detail))
    return sorted(issues, key=lambda item: (item["line"], item["rule"], item["detail"]))


def _locale_detail(node, function, resolver):
    if function == "locale.setlocale":
        return "locale.setlocale"
    if function in {"datetime.datetime.utcnow", "datetime.datetime.utcfromtimestamp"}:
        return function
    if function in {"datetime.datetime.now", "datetime.datetime.today", "datetime.date.today"}:
        if not node.args and not node.keywords:
            return function
        return None
    if function == "datetime.datetime.fromtimestamp" and len(node.args) == 1 and not node.keywords:
        return function
    directives = None
    label = function
    if function in {"time.strftime", "time.strptime"}:
        index = 0 if function == "time.strftime" else 1
        argument = node.args[index] if len(node.args) > index else _keyword(node, "format")
        directives = _resolved(argument, resolver) if argument is not None else None
        label = function
    elif isinstance(node.func, ast.Attribute) and node.func.attr in {"strftime", "strptime"}:
        index = 0 if node.func.attr == "strftime" else 1
        argument = node.args[index] if len(node.args) > index else _keyword(node, "format")
        directives = _resolved(argument, resolver) if argument is not None else None
        label = node.func.attr
    if directives and LOCALE_DIRECTIVES.search(directives):
        return f"{label}({directives})"
    return None
