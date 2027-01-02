import json
import tomllib
import unittest
from pathlib import Path

from app.version import VERSION
from tests.test_api import client

ROOT = Path(__file__).resolve().parents[2]


class TestVersion(unittest.TestCase):
    def test_is_one_everywhere(self):
        self.assertRegex(VERSION, r"^\d+\.\d+\.\d+$")
        project = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text("utf-8"))["project"]
        locked = next(p for p in tomllib.loads((ROOT / "backend" / "uv.lock").read_text("utf-8"))["package"] if p["name"] == project["name"])
        interface = json.loads((ROOT / "frontend" / "package.json").read_text("utf-8"))
        self.assertEqual({project["version"], locked["version"], interface["version"]}, {VERSION})

    def test_the_program_says_it(self):
        self.assertEqual(client().get("/api/program").json()["version"], VERSION)
