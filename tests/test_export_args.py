"""OPENSCAD_MCP_EXPORT_ARGS: which options are accepted and which commands get them."""

import pytest

from conftest import make_tools
from openscad_mcp.client import OpenSCADClient, export_args

VAR = "OPENSCAD_MCP_EXPORT_ARGS"


@pytest.fixture()
def recorded(tmp_path, monkeypatch):
    """A client whose run() records the arguments and writes a dummy output file."""
    c = OpenSCADClient(workspace=tmp_path / "ws", libraries=tmp_path / "libs", cache_dir=tmp_path / "cache")
    c.workspace.mkdir()
    (c.workspace / "a.scad").write_text("cube(1);")
    c.binary, c._probed = "openscad", True
    calls = []

    async def run(args, timeout=None, src=None):
        calls.append(args)
        with open(args[args.index("-o") + 1], "w") as f:
            f.write("x")
        return 0, "", ""

    monkeypatch.setattr(c, "run", run)
    return c, calls


def test_default_is_empty(monkeypatch):
    monkeypatch.delenv(VAR, raising=False)
    assert export_args() == []


def test_accepted_options_are_split_like_a_shell(monkeypatch):
    monkeypatch.setenv(VAR, "--enable=lazy-union -O export-3mf/color-mode=model -O 'export-pdf/title=My part'")
    assert export_args() == ["--enable=lazy-union", "-O", "export-3mf/color-mode=model",
                             "-O", "export-pdf/title=My part"]


@pytest.mark.parametrize("value", [
    "-o /tmp/x.stl", "-o/tmp/x.stl", "--o=/tmp/x.stl", "-m make", "-mmake", "-d deps", "-D x=1",
    "--enable", "--enable lazy-union", "--enable=", "-O", "-O -m", "-O -o --enable=x", "other.scad",
    "--enable=lazy-union -m make", "-O a/b=c -o x", "--enable='unclosed",
])
async def test_other_options_are_refused_before_openscad_runs(monkeypatch, recorded, tool_error, value):
    client, calls = recorded
    monkeypatch.setenv(VAR, value)
    err = await tool_error(make_tools(client)("openscad_export")(filename="a.scad", output_format="3mf"))
    assert VAR in err["error"]
    assert calls == []


async def test_export_gets_the_options(monkeypatch, recorded):
    client, calls = recorded
    monkeypatch.setenv(VAR, "--enable=lazy-union")
    await make_tools(client)("openscad_export")(filename="a.scad", output_format="3mf")
    assert "--enable=lazy-union" in calls[0]


async def test_stl_and_analysis_renders_do_not(monkeypatch, recorded):
    client, calls = recorded
    monkeypatch.setenv(VAR, "--enable=lazy-union")
    await client.export("a.scad", "a.stl")
    await client.render_mesh(client.workspace / "a.scad", use_cache=False)
    assert len(calls) == 2
    assert not any("--enable=lazy-union" in args for args in calls)
