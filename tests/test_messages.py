import pytest

from app.messages import build_message, valid_room


def test_builds_a_message():
    m = build_message("  Ada   Lovelace ", " hello ", "general", "server-1")
    assert m["name"] == "Ada Lovelace"
    assert m["text"] == "hello"
    assert m["room"] == "general" and m["server"] == "server-1"


def test_long_names_are_cut():
    assert len(build_message("x" * 50, "hi", "general", "s")["name"]) == 20


@pytest.mark.parametrize("name, text", [("", "hi"), ("ada", "   "), ("ada", "x" * 501)])
def test_rejects_bad_messages(name, text):
    with pytest.raises(ValueError):
        build_message(name, text, "general", "s")


@pytest.mark.parametrize("room, ok", [("general", True), ("team-42", True), ("Has Space", False), ("", False), ("a" * 31, False), ("../etc", False)])
def test_room_names(room, ok):
    assert valid_room(room) is ok
