import ast
import re
from urllib.parse import urlsplit, parse_qs
from ipaddress import IPv6Address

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


def _host(text):
    if not text:
        return None
    if re.fullmatch(r"[\w.-]+", text):
        return text
    if ":" in text and "%" not in text:
        try:
            return f"[{IPv6Address(text)}]"
        except ValueError:
            pass
    return None


def _url_detail(text):
    if "://" not in text:
        return None
    try:
        parts = urlsplit(text)
        host = _host(parts.hostname)
        if not parts.scheme or not host:
            return None
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.split("+", 1)[0].lower()
    if not scheme:
        return None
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


def _network_detail(node, function, resolver):
    socket_call = (isinstance(node.func, ast.Attribute) and node.func.attr in {"connect", "connect_ex"}
                   and isinstance(node.func.value, ast.Call)
                   and resolver.function_name(node.func.value) == "socket.socket")
    if not (function.startswith(NETWORK_PREFIXES) or function in NETWORK_EXACT or socket_call):
        return None
    # Never scan arbitrary kwargs such as passwords or request bodies for addresses.
    index = 1 if function.endswith(".request") else 0
    arg = _keyword(node, "url", "base_url", "host", "address", "uri", "fullurl")
    if arg is None and len(node.args) > index:
        arg = node.args[index]
    if isinstance(arg, ast.Tuple) and arg.elts:
        host = _host(_resolved(arg.elts[0], resolver))
        port = _resolved_scalar(arg.elts[1], resolver) if len(arg.elts) > 1 else None
        if host:
            return f"{host}:{port}" if port and port.isdecimal() else host
    text = _resolved(arg, resolver)
    if not text:
        return None
    if "://" in text:
        return _url_detail(text)
    if function in NETWORK_EXACT and not function.startswith("urllib."):
        return text if re.fullmatch(r"[\w.-]+(?::\d{1,5})?", text) else None
    return None


def _database_detail(node, function, resolver):
    if function not in DB_FUNCTIONS:
        return None
    arg = node.args[0] if node.args else _keyword(node, "dsn", "url", "conninfo", "database")
    text = _resolved(arg, resolver) or ""
    target = None
    if function.startswith(("sqlite3.", "aiosqlite.", "duckdb.")):
        path, _, query = text.partition("?")
        if path in {":memory:", "file::memory:"} or (path.startswith("file:") and
                "memory" in parse_qs(query).get("mode", [])):
            return None
        if path and not any(marker in path for marker in ("=", ";", "@", "://", "#")):
            target = path
    elif "://" in text:
        target = _url_detail(text)
    elif match := SECRET_DSN_HOST.search(text):
        target = _host(match.group(1))
    host = _host(_resolved(_keyword(node, "host", "hostname", "server"), resolver))
    if host:
        port = _resolved_scalar(_keyword(node, "port"), resolver)
        target = f"{host}:{port}" if port and port.isdecimal() else host
    return f"{function} ({target})" if target else function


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
    if name in {"torch.device", "tensorflow.device", "tf.device"}:
        for arg in node.args:
            text = _resolved(arg, resolver)
            if text and any(token in text.lower() for token in ("cuda", "mps", "xpu", "gpu")):
                return f"{name}({text})"
    if name in {"torch.cuda.is_available", "torch.backends.mps.is_available", "torch.xpu.is_available",
                "tensorflow.test.is_gpu_available", "tensorflow.config.list_physical_devices",
                "tensorflow.config.experimental.list_physical_devices", "onnxruntime.get_available_providers"}:
        return None
    if name.startswith(HARDWARE_PREFIXES):
        return name
    device = _resolved(_keyword(node, "device"), resolver)
    if device and name.startswith("torch.") and re.fullmatch(r"(cuda|mps|xpu)(:\d+)?", device):
        return f"{name}(device={device})"
    return None


def inspect_runtime(tree, file_path, resolver, reach=None):
    issues = []
    seen = set()
    nodes = reach.nodes if reach else ast.walk(tree)
    for node in nodes:
        if reach and not reach.reachable(node):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if (reach and reach.nodes[node].optional) or (isinstance(node, ast.ImportFrom) and node.level):
                continue
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                modules = [node.module] if node.module else []
            for module in modules:
                root = module.partition(".")[0]
                if root in HARDWARE_MODULES and not (reach and root in reach.local_modules):
                    key = ("PH505", node.lineno)
                    if key not in seen:
                        seen.add(key)
                        issues.append(dict(rule="PH505", file=file_path, line=node.lineno, detail=root))
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            name = resolver.names.get(node.value, "")
            if name == "torch.version.cuda" and ("PH505", node.lineno) not in seen:
                seen.add(("PH505", node.lineno))
                issues.append(dict(rule="PH505", file=file_path, line=node.lineno, detail=name))
            continue
        if not isinstance(node, ast.Call):
            continue
        function = resolver.function_name(node)
        if reach and function.partition(".")[0] in reach.local_modules:
            continue
        detail = None
        if function in HOME_FUNCTIONS or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "expanduser"
        ):
            detail = function or "expanduser()"
        elif function in PATH_CALLS or (
            isinstance(node.func, ast.Attribute) and node.func.attr in {"read_text", "read_bytes", "open", "iterdir"}
        ):
            values = node.args[:1] + [kw.value for kw in node.keywords if kw.arg in {"path", "file", "filename", "fp"}]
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
