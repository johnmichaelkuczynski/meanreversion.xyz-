"""Loading either page first must not overwrite the other's native components."""
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("private_first", [False, True])
def test_component_registration_names_are_independent_of_page_import_order(private_first):
    script = f"""
from importlib import import_module
from pathlib import Path
import inspect
from tqqq_workspace import engine_module, prepare_components

private_first = {private_first!r}
for name, attribute in [
    ("price_probability_slider", "_slider"),
    ("benchmark_controls", "_controls"),
    ("app_diagnostics", "_component"),
]:
    if private_first:
        private = engine_module(name)
        original = import_module(name)
    else:
        original = import_module(name)
        private = engine_module(name)
    assert original.__file__ != private.__file__
    original_component = getattr(original, attribute)
    private_component = getattr(private, attribute)
    assert original_component.name.startswith(name + "."), original_component.name
    assert private_component.name.startswith("tqqq_workspace.engine." + name + "."), private_component.name
    assert original_component.name != private_component.name
    assert private_component.path != original_component.path
    # Importing once more must not rename either declaration.
    assert engine_module(name) is private
    assert import_module(name) is original
"""
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr[-5000:]
