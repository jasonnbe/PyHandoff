import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from unittest import TestCase

from pyhandoff.analyzer import analyze_project
from pyhandoff.core.resolver import Resolver
from pyhandoff.rules.git import collect_git_resources


class ResolverTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "src" / "game.py"
        self.source.parent.mkdir()

    def scan(self, source):
        self.source.write_text(dedent(source).strip(), encoding="utf-8")
        _, errors, paths, resources, _, _ = analyze_project(self.root, [self.source])
        self.assertEqual(errors, [])
        self.paths = paths
        return resources

    def test_game_resource(self):
        result, = self.scan("""
            import os
            image_path = os.path.join(
                "Assets", "images", "player.png"
            )
            pygame.image.load(image_path)
        """)
        self.assertEqual(result["resource"], "Assets/images/player.png")
        self.assertEqual(result["rule"], "PH004")
        self.assertEqual(result["line"], 5)
        self.assertEqual(result["origins"], (("image_path", 2),))

    def test_aliases_constants_and_f_string(self):
        result, = self.scan("""
            from os.path import join as build
            import pygame as pg
            DIR: str = "Assets"
            N = 2
            name = "player" + f"{N}.png"
            ref = build(DIR, name)
            pg.image.load(ref)
        """)
        self.assertEqual(result["resource"], "Assets/player2.png")
        self.assertEqual(result["origins"], (("DIR", 3), ("N", 4), ("name", 5), ("ref", 6)))

    def test_source_base_and_git(self):
        (self.source.parent / "local.png").touch()
        (self.root / "wrong.png").touch()
        found, missing, cwd = self.scan("""
            from pathlib import Path as P
            BASE = P(__file__).resolve().parent
            (BASE / "local.png").read_bytes()
            BASE.joinpath("wrong.png").read_text()
            open("local.png")
        """)
        self.assertEqual(found["status"], "FOUND")
        self.assertEqual(missing["rule"], "PH004")
        self.assertEqual(missing["resource"], "src/wrong.png")
        self.assertEqual(cwd["rule"], "PH003")
        self.assertFalse(self.paths)
        self.assertEqual(list(collect_git_resources(self.root, [found])), ["src/local.png"])

    def test_os_file_base(self):
        (self.source.parent / "data.txt").touch()
        result, = self.scan("""
            import os as system
            from io import open as read
            base = system.path.dirname(system.path.abspath(__file__))
            read(file=system.path.join(base, "data.txt"))
        """)
        self.assertTrue(result["anchored"])
        self.assertEqual(result["status"], "FOUND")
        self.assertFalse(self.paths)

    def test_absolute_paths(self):
        self.assertFalse(self.scan("""
            import pathlib as pl
            BASE = "C:" + "/Game"
            open(f"{BASE}/a.png")
            pl.Path("/opt/app").read_text()
        """))
        self.assertEqual([p["path"] for p in self.paths], ["C:/Game/a.png", "/opt/app"])
        self.assertEqual(self.paths[0]["origins"], (("BASE", 2),))

    def test_unknowns_and_shadowing(self):
        resources = self.scan("""
            import os as sysos
            part = "outer"
            def f(part):
                open(part)
            def g():
                part = "inner"
                open(part)
            open(part)
            if flag:
                part = "branch"
            open(part)
            sysos = unknown()
            open(sysos.path.join("a", "b"))
            open(f"{dynamic}/a")
            part = unknown()
            open(part)
        """)
        self.assertEqual([r["resource"] for r in resources], ["inner", "outer"])

    def test_modes_and_outside(self):
        unknown, outside = self.scan("""
            from pathlib import Path
            mode = "w"
            Path("a").open(mode)
            open("b", mode=mode)
            open("c", mode=dynamic)
            (Path(__file__).parent / "../../outside").read_bytes()
        """)
        self.assertEqual([unknown["status"], outside["status"]], ["UNVERIFIED"] * 2)

    def test_scoped_names(self):
        result, = self.scan("""
            name = "global.txt"
            fn = lambda name: open(name)
            files = [open(name) for name in names]
            open(name)
            match choice:
                case 1:
                    name = "alternative.txt"
            open(name)
        """)
        self.assertEqual(result["resource"], "global.txt")

    def test_project_parent(self):
        (self.root / "config.ini").touch()
        local, outside = self.scan("""
            from pathlib import Path
            p = Path(__file__).resolve()
            (p.parents[1] / "config.ini").read_text()
            (p.parents[3] / "config.ini").read_text()
        """)
        self.assertEqual(local["status"], "FOUND")
        self.assertEqual(outside["status"], "UNVERIFIED")

    def test_no_execution_or_dynamic_formatting(self):
        marker = self.root / "should_not_exist"
        self.assertFalse(self.scan(f"""
            from pathlib import Path
            x = Path({str(marker)!r}).touch()
            open(x)
            open(f"{{1:100000000}}")
            open(custom("file"))
        """))
        self.assertFalse(marker.exists())

    def test_doubling_is_bounded(self):
        tree = ast.parse("v = 'x'\n" + "v = v + v\n" * 60 + "open(v)")
        resolver = Resolver(tree, "app.py")
        self.assertIsNone(resolver.resolve(tree.body[-1].value.args[0]))
