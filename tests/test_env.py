from pathlib import Path

import pytest

from ecommerce import env


@pytest.fixture()
def file(tmp_path: Path) -> Path:
    return tmp_path / ".env"


def test_path_is_the_file_given(file):
    assert env.path(file) == file


def test_path_is_the_file_the_configuration_loads(monkeypatch):
    monkeypatch.setattr(env, "find_dotenv", lambda: "somewhere/.env")

    assert env.path() == Path("somewhere/.env")


def test_path_falls_back_to_the_working_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(env, "find_dotenv", lambda: "")
    monkeypatch.chdir(tmp_path)

    assert env.path() == tmp_path / ".env"
    assert not env.path().exists()


def test_set_creates_the_file(file):
    assert not file.exists()

    assert env.set("A", "1", file) == file

    assert file.exists()
    assert env.get("A", file) == "1"


def test_set_adds_a_variable(file):
    file.write_text("A=1\n", encoding="utf-8")

    env.set("B", "2", file)

    assert env.read(file) == {"A": "1", "B": "2"}


def test_set_edits_a_variable(file):
    file.write_text("A=1\nB='old'\n", encoding="utf-8")

    env.set("B", "new", file)

    assert env.read(file) == {"A": "1", "B": "new"}


def test_set_leaves_the_rest_of_the_file_as_it_is(file):
    file.write_bytes(
        b"# a comment\r\nJWT_SECRET=bare-value\r\n\r\nexport Y=2\r\nLAST=no-newline"
    )

    env.set("JWT_SECRET", "other", file)

    assert file.read_text(encoding="utf-8").splitlines() == [
        "# a comment",
        "JWT_SECRET='other'",
        "",
        "export Y=2",
        "LAST=no-newline",
    ]


def test_set_adds_after_a_last_line_without_a_newline(file):
    file.write_text("A=1", encoding="utf-8")

    env.set("B", "2", file)

    assert file.read_text(encoding="utf-8").splitlines() == ["A=1", "B='2'"]


def test_set_keeps_an_awkward_value_intact(file):
    value = "it's a \\ new #value with spaces and $HOME"

    env.set("A", value, file)

    assert env.get("A", file) == value


def test_set_keeps_an_empty_value(file):
    env.set("A", "", file)

    assert env.get("A", file) == ""


@pytest.mark.parametrize("name", ["A=B", "A B", "1A", "", "A.B"])
def test_set_refuses_a_name_a_variable_cannot_have(file, name):
    with pytest.raises(ValueError):
        env.set(name, "1", file)

    assert not file.exists()


def test_set_refuses_a_value_with_a_line_break(file):
    file.write_text("A=1\n", encoding="utf-8")

    with pytest.raises(ValueError):
        env.set("A", "one\ntwo", file)

    assert env.read(file) == {"A": "1"}


def test_set_many_writes_all_of_them_or_none(file):
    env.set_many({"A": "1", "B": "2"}, file)
    assert env.read(file) == {"A": "1", "B": "2"}

    with pytest.raises(ValueError):
        env.set_many({"C": "3", "A B": "4"}, file)

    assert env.read(file) == {"A": "1", "B": "2"}


def test_read_and_get_of_a_file_that_is_not_there(file):
    assert env.read(file) == {}
    assert env.get("A", file) is None
