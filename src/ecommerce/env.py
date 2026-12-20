"""the `.env` file that `ecommerce.config` loads its variables from.

    from ecommerce import env

    env.set("SQLALCHEMY_POOL_SIZE", "50")
    env.set_many({"LOCUST_USER_IDS": "1,2", "LOCUST_VENDOR_IDS": "3"})

`set` adds a variable to the file and replaces its value when it is already there. the file is
created on the first write when it does not exist.

a change takes effect the next time the configuration is loaded: a running process keeps the
values it started with.
"""

import re
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values, find_dotenv, set_key

FILE_NAME = ".env"
ENCODING = "utf-8"
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def path(file: str | Path | None = None) -> Path:
    """the `.env` file: `file` when given, else the one the configuration loads.

    when there is none yet, the one in the working directory is meant; it is created by the
    first write.
    """
    if file is not None:
        return Path(file)
    return Path(find_dotenv() or Path.cwd() / FILE_NAME)


def read(file: str | Path | None = None) -> dict[str, str | None]:
    """every variable of the file with its value, in file order; nothing when there is no file."""
    target = path(file)
    if not target.is_file():
        return {}
    return dict(dotenv_values(target, encoding=ENCODING))


def get(name: str, file: str | Path | None = None) -> str | None:
    """the value of the variable in the file; none when the file does not hold it."""
    return read(file).get(name)


def set(name: str, value: str, file: str | Path | None = None) -> Path:
    """adds the variable to the file, or replaces its value when it is already there.

    the file is created when it does not exist and everything else in it is left as it is.
    returns the file that was written to.
    """
    target = path(file)
    _check(name, value)
    set_key(target, name, value, encoding=ENCODING)
    return target


def set_many(variables: Mapping[str, str], file: str | Path | None = None) -> Path:
    """`set` for several variables.

    they are written one after the other, so a bad one among them is refused before anything
    is written.
    """
    target = path(file)
    for name, value in variables.items():
        _check(name, value)
    for name, value in variables.items():
        set_key(target, name, value, encoding=ENCODING)
    return target


def _check(name: str, value: str) -> None:
    """a name the file and the environment can hold, and a value that stays on its own line."""
    if not NAME.fullmatch(name):
        raise ValueError(f"{name!r} is not a name a variable can have.")
    if "\n" in value or "\r" in value:
        raise ValueError(f"the value of {name} has to stay on one line.")
