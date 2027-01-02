"""Opt-in JSON cache of static findings. Never deserialize executable objects."""

from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from ..config import VERSION


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    if isinstance(value, Path):
        return {"$path": value.as_posix()}
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(type(value).__name__)


def decode(value):
    if list(value) == ["$path"]:
        return Path(value["$path"])
    return value


class ScanCache:
    def __init__(self, root, files, target, local_modules):
        directory = Path(os.getenv("LOCALAPPDATA") or os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
        key = digest(str(root).encode("utf8", "surrogatepass"))
        self.path = directory / "PyHandoff" / (key + ".json")
        self.stats = {"reused": 0, "analyzed": len(files), "saved": False}
        self.hashes = {}
        self.entries = {}
        self.dependencies = {}
        self.signature = [VERSION, 5, sys.implementation.cache_tag, target, sorted(local_modules)]
        for path in files:
            try:
                self.hashes[path.relative_to(root).as_posix()] = digest(path.read_bytes())
            except OSError:
                continue
        if len(self.hashes) != len(files):
            return
        try:
            old = json.loads(self.path.read_text(encoding="utf8"), object_hook=decode)
            if old["signature"] != self.signature or old["hashes"].keys() != self.hashes.keys():
                return
            # Follow the reverse graph, including re-exports and cycles.
            reverse = {}
            for source, targets in old["dependencies"].items():
                for target in targets:
                    reverse.setdefault(target, set()).add(source)
            stale = {key for key in self.hashes if self.hashes[key] != old["hashes"][key]}
            stack = list(stale)
            while stack:
                for consumer in reverse.get(stack.pop(), ()):
                    if consumer not in stale:
                        stale.add(consumer)
                        stack.append(consumer)
            self.entries = {name: result for name, result in old["entries"].items()
                            if name in self.hashes and name not in stale and len(result) == 9}
            self.dependencies = {name: set(deps) for name, deps in old["dependencies"].items()
                                 if name in self.hashes and name not in stale}
        except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
            self.entries = {}

    def save(self, index):
        if len(self.hashes) != self.stats["analyzed"] + self.stats["reused"]:
            return
        for source, targets in index.dependencies.items():
            self.dependencies.setdefault(source, set()).update(targets)
        data = dict(signature=self.signature, hashes=self.hashes, dependencies=self.dependencies,
                    entries=self.entries)
        tmp = None
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", encoding="utf8", dir=self.path.parent, delete=False) as stream:
                tmp = Path(stream.name)
                json.dump(data, stream, default=encode)
            tmp.replace(self.path)
            self.stats["saved"] = True
        except (OSError, ValueError, TypeError):
            if tmp:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
