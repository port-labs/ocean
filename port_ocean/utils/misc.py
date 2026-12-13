from __future__ import annotations

import inspect
import json
from enum import Enum
from importlib.util import module_from_spec, spec_from_file_location
import multiprocessing
from pathlib import Path
import sys
from time import time
from types import ModuleType
from typing import Annotated, Any, TYPE_CHECKING, TypeVar
from collections.abc import Callable, Mapping
from uuid import uuid4

import tomli
from pydantic import AfterValidator

from port_ocean.exceptions.spec import (
    SpecFileError,
    SpecNotFoundError,
    MalformedSpecError,
)

if TYPE_CHECKING:
    from port_ocean.core.integrations.base import BaseIntegration


class IntegrationStateStatus(Enum):
    Running = "running"
    Failed = "failed"
    Completed = "completed"
    Aborted = "aborted"


def get_time(seconds_precision: bool = True) -> float:
    """Return current time as Unix/Epoch timestamp, in seconds.
    :param seconds_precision: if True, return with seconds precision as integer (default).
                              If False, return with milliseconds precision as floating point number of seconds.
    """
    return time() if not seconds_precision else int(time())


def generate_uuid() -> str:
    """Return a UUID4 as string"""
    return str(uuid4())


def get_function_location(func: Callable[..., Any]) -> str:
    file_path = inspect.getsourcefile(func)
    line_number = inspect.getsourcelines(func)[1]
    return f"{file_path}:{line_number}"


def get_pyproject_data() -> dict[str, Any] | None:
    try:
        with open("./pyproject.toml", "rb") as toml_file:
            pyproject_data = tomli.load(toml_file)
            return pyproject_data.get("project") or pyproject_data.get("tool", {}).get(
                "poetry"
            )
    except FileNotFoundError:
        return None


def get_integration_version() -> str:
    if data := get_pyproject_data():
        return data["version"]
    return ""


def get_integration_name() -> str:
    if data := get_pyproject_data():
        return data["name"]
    return ""


SPEC_FILE_NAME = "spec.json"


def get_spec_file(path: Path = Path(".")) -> dict[str, Any] | None:
    spec_path = path / ".port" / SPEC_FILE_NAME
    if not spec_path.is_file():
        return None

    content = spec_path.read_text(encoding="utf-8")
    try:
        result = json.loads(content)
    except json.JSONDecodeError as exc:
        raise SpecFileError(f"Failed to parse {spec_path}: invalid JSON") from exc

    if not isinstance(result, dict):
        raise SpecFileError(
            f"Failed to load {spec_path}: spec file must contain a JSON object"
        )

    return result


def get_spec_kinds(path: Path = Path(".")) -> list[str]:
    """Return the unique resource kinds declared by an integration spec."""
    spec = get_spec_file(path)
    if spec is None:
        raise SpecNotFoundError(
            f"Failed to load spec from {path / '.port'}: expected {SPEC_FILE_NAME}"
        )

    kinds: set[str] = set()
    try:
        for feature in spec["features"]:
            if feature.get("type") != "exporter":
                continue

            for resource in feature["resources"]:
                kinds.add(resource["kind"])
    except KeyError as e:
        raise MalformedSpecError(
            f"Missing expected key {e} when trying to extract kinds from spec"
        ) from e
    return list(kinds)


def load_module(file_path: str) -> ModuleType:
    spec = spec_from_file_location("module.name", file_path)
    if spec is None or spec.loader is None:
        raise Exception(f"Failed to load integration from path: {file_path}")

    module = module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


GenericClass = TypeVar("GenericClass", bound=Any)


def get_subclass_class_from_module(
    module: ModuleType,
    base_class: type[GenericClass],
) -> type[GenericClass] | None:

    for name, obj in inspect.getmembers(module):
        if (
            inspect.isclass(obj)
            and type(obj) is type
            and issubclass(obj, base_class)
            and obj != base_class
        ):
            return obj

    return None


# Cache loaded integration classes per resolved path. Executing integration.py
# more than once in the same process re-registers its Pydantic validators and
# raises a "duplicate validator" error. Production calls this once per process,
# so the cache is a safe no-op there; it matters for the integration test
# harness, which boots integrations repeatedly in one process.
_integration_class_cache: dict[str, type[BaseIntegration] | None] = {}


def get_integration_class(
    path: str,
) -> type[BaseIntegration] | None:
    from port_ocean.core.integrations.base import BaseIntegration

    sys.path.append(".")
    integration_path = f"{path}/integration.py" if path else "integration.py"
    cache_key = str(Path(integration_path).resolve())
    if cache_key in _integration_class_cache:
        return _integration_class_cache[cache_key]

    module = load_module(integration_path)
    integration_class = get_subclass_class_from_module(module, BaseIntegration)
    _integration_class_cache[cache_key] = integration_class
    return integration_class


def get_cgroup_cpu_limit() -> int:
    try:
        with open("/sys/fs/cgroup/cpu.max") as f:
            content = f.read().strip().split()
            # content will be like ['200000', '100000'] (quota, period) or ['max', '100000']
            if content[0] == "max":
                return (
                    multiprocessing.cpu_count()
                )  # No limit imposed, return host count

            quota_us = int(content[0])
            period_us = int(content[1])
            # Calculate the number of full CPUs: quota / period
            limit = int(quota_us // period_us)
            return limit if limit > 0 else 1
    except FileNotFoundError:
        # Fallback for cgroups v1 or other issues, might need to implement v1 logic
        # or use a reliable environment variable as a safeguard
        return multiprocessing.cpu_count()
    except Exception as e:
        print(f"Error reading cgroup limit: {e}")
        return multiprocessing.cpu_count()


def run_async_in_new_event_loop(coro: Any) -> None:
    """Run an async coroutine in a new event loop, ensuring proper cleanup.

    This utility function creates a new event loop, runs the coroutine, and ensures
    the loop is properly closed even if an exception occurs. This prevents issues
    with unclosed event loops causing errors during interpreter shutdown (e.g.,
    "I/O operation on closed kqueue object" on macOS).

    Exceptions raised by the coroutine will propagate up to the caller after cleanup.

    Args:
        coro: A coroutine to execute (result of calling an async function)

    Raises:
        Any exception raised by the coroutine will be propagated.

    Example:
        ```python
        async def my_async_function():
            await some_async_operation()

        run_async_in_new_event_loop(my_async_function())
        ```
    """
    import asyncio

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(coro)
    finally:
        loop.close()


def decode_redis_hash(raw: Mapping[Any, Any]) -> dict[str, str]:
    """Turn a Redis hash into ``str`` keys and values.

    redis-py returns ``bytes`` when ``decode_responses`` is off. Tests and a
    client with decoding on may already pass ``str``.
    """
    decoded: dict[str, str] = {}
    for key, value in raw.items():
        k = key.decode() if isinstance(key, bytes) else str(key)
        v = value.decode() if isinstance(value, bytes) else str(value)
        decoded[k] = v
    return decoded


_UniqueT = TypeVar("_UniqueT")


def _dedupe(values: list[_UniqueT]) -> list[_UniqueT]:
    return list(dict.fromkeys(values))


UniqueList = Annotated[list[_UniqueT], AfterValidator(_dedupe)]
"""A pydantic list field with duplicates removed, order preserved. Items must be hashable."""
