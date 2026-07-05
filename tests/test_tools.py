"""Tests for agent tools."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from go_contributor.tools.base import ToolRegistry, ToolSpec
from go_contributor.tools.fs import register_fs_tools


def make_registry(tmp_path: Path) -> ToolRegistry:
    r = ToolRegistry()
    register_fs_tools(r, tmp_path)
    return r


def test_read_file(tmp_path: Path):
    (tmp_path / "hello.go").write_text("package main\n\nfunc main() {}\n")
    r = make_registry(tmp_path)
    result = r.execute("read_file", {"path": str(tmp_path / "hello.go")})
    assert "package main" in result
    assert "1" in result  # line numbers


def test_read_file_missing(tmp_path: Path):
    r = make_registry(tmp_path)
    result = r.execute("read_file", {"path": str(tmp_path / "nonexistent.go")})
    assert "ERROR" in result


def test_edit_file(tmp_path: Path):
    f = tmp_path / "test.go"
    f.write_text("package main\n\nfunc Foo() {}\n")
    r = make_registry(tmp_path)
    result = r.execute("edit_file", {
        "path": str(f),
        "old_str": "func Foo() {}",
        "new_str": "func Foo() { return }",
    })
    assert "OK" in result
    assert "func Foo() { return }" in f.read_text()


def test_edit_file_no_match(tmp_path: Path):
    f = tmp_path / "test.go"
    f.write_text("package main\n")
    r = make_registry(tmp_path)
    result = r.execute("edit_file", {
        "path": str(f),
        "old_str": "THIS DOES NOT EXIST",
        "new_str": "replacement",
    })
    assert "ERROR" in result


def test_create_file(tmp_path: Path):
    r = make_registry(tmp_path)
    new_path = str(tmp_path / "new_dir" / "new_file.go")
    result = r.execute("create_file", {"path": new_path, "content": "package foo\n"})
    assert "OK" in result
    assert Path(new_path).exists()


def test_unknown_tool(tmp_path: Path):
    r = make_registry(tmp_path)
    result = r.execute("nonexistent_tool", {})
    assert "ERROR" in result


def test_tool_schemas(tmp_path: Path):
    r = make_registry(tmp_path)
    schemas = r.schemas()
    assert len(schemas) > 0
    for s in schemas:
        assert "type" in s
        assert "function" in s
        assert "name" in s["function"]
