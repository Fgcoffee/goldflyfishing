"""Two enum members with one number are one member to Python and to the engine: the second is silently an alias."""

import enum
import inspect

import pytest

from mtgfish.rules.kernel import enums, events, query


def _enums():
    for module in (enums, events, query):
        for cls in vars(module).values():
            if inspect.isclass(cls) and issubclass(cls, enum.Enum) and cls.__module__ == module.__name__:
                yield cls


@pytest.mark.parametrize("cls", list(_enums()), ids=lambda cls: cls.__name__)
def test_no_two_members_share_a_number(cls):
    assert [name for name, member in cls.__members__.items() if name != member.name] == []
