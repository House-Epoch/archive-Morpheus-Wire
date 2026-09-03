"""The Story Atom-native runtime surface must remain importable in isolation."""

from __future__ import annotations

import importlib
import pkgutil

import pytest


ROOT_PACKAGES = (
    "pipeline.storyatom",
    "pipeline.media",
    "pipeline.llm",
    "web.routes",
)


def _runtime_modules() -> list[str]:
    modules: list[str] = []
    for package_name in ROOT_PACKAGES:
        package = importlib.import_module(package_name)
        modules.append(package_name)
        modules.extend(
            info.name
            for info in pkgutil.walk_packages(package.__path__, package.__name__ + ".")
        )
    return sorted(set(modules))


@pytest.mark.parametrize("module_name", _runtime_modules())
def test_storyatom_native_runtime_module_imports(module_name: str) -> None:
    assert importlib.import_module(module_name).__name__ == module_name
