"""Behaviour of recent OpenSCAD snapshots, replayed so any installed version can run it."""

import json
from pathlib import Path

import pytest

from conftest import make_tools
from openscad_mcp import client as client_module
from openscad_mcp import diagnostics
from openscad_mcp.client import Features, OpenSCADClient


@pytest.fixture()
def fake(tmp_path):
    c = OpenSCADClient(workspace=tmp_path / "ws", libraries=tmp_path / "libs", cache_dir=tmp_path / "cache")
    c.workspace.mkdir()
    c.binary, c._probed = "openscad", True
    return c


def _stl(size: float) -> str:
    """A tetrahedron, enough for the mesh tools to have bounding boxes that overlap."""
    p = [(0, 0, 0), (size, 0, 0), (0, size, 0), (0, 0, size)]
    faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    body = "".join("facet normal 0 0 0\nouter loop\n" + "".join("vertex %g %g %g\n" % p[i] for i in f)
                   + "endloop\nendfacet\n" for f in faces)
    return f"solid t\n{body}endsolid t\n"


@pytest.mark.parametrize("message", [
    "WARNING: Can't open include file 'nope.scad'.",
    "WARNING: Can't find include file 'nope.scad'. in file a.scad, line 1",
])
async def test_missing_include_is_not_cached(fake, monkeypatch, message):
    src = fake.workspace / "a.scad"
    src.write_text("include <nope.scad>\ncube(1);\n")

    async def run(args, timeout=None, src=None):
        with open(args[args.index("-o") + 1], "w") as f:
            f.write(_stl(1))
        return 0, "", message

    monkeypatch.setattr(fake, "run", run)
    assert (await fake.render_mesh(src)).ok
    assert (await fake.render_mesh(src)).cached is False


@pytest.mark.parametrize("prefix", ["", "ERROR: "])
async def test_empty_intersection_means_no_interference(fake, monkeypatch, prefix):
    for name in ("a.scad", "b.scad"):
        (fake.workspace / name).write_text("cube(1);")

    async def run(args, timeout=None, src=None):
        if "intersection()" in Path(src).read_text():
            return 1, "", prefix + "Current top level object is empty."
        with open(args[args.index("-o") + 1], "w") as f:
            f.write(_stl(1))
        return 0, "", ""

    monkeypatch.setattr(fake, "run", run)
    res = await make_tools(fake)("openscad_interference")(file_a="a.scad", file_b="b.scad")
    assert res["status"] == "touching_or_near"


def test_other_errors_stay_errors():
    d = diagnostics.parse_output("ERROR: Assertion 'false' failed in file a.scad, line 1")
    assert len(d["errors"]) == 1


async def test_summary_content_is_requested(fake, monkeypatch):
    src = fake.workspace / "a.scad"
    src.write_text("cube(1);")
    fake.features = Features(summary_file=True)

    async def run(args, timeout=None, src=None):
        with open(args[args.index("-o") + 1], "w") as f:
            f.write(_stl(1))
        with open(args[args.index("--summary-file") + 1], "w") as f:  # null unless --summary is given
            json.dump({"geometry": {"facets": 4}} if "--summary" in args else None, f)
        return 0, "", ""

    monkeypatch.setattr(fake, "run", run)
    assert (await fake.render_mesh(src)).summary == {"geometry": {"facets": 4}}


@pytest.mark.parametrize("help_text, setting, args, backend", [
    ("--backend arg  'CGAL' or 'Manifold' [default]", "", ["--backend=manifold"], "manifold"),
    ("--backend arg  'CGAL' or 'Manifold' [default]", "cgal", ["--backend=cgal"], "cgal"),
    ("--enable arg  experimental: manifold", "cgal", [], "cgal"),
    ("--render arg", "", [], "cgal"),
])
def test_backend_choice(fake, monkeypatch, help_text, setting, args, backend):
    monkeypatch.setenv("OPENSCAD_MCP_BACKEND", setting)
    monkeypatch.setattr(client_module, "_probe_version", lambda binary, flag="--version": help_text)
    features = fake.probe_features()
    assert features.manifold_args == args and features.backend == backend
