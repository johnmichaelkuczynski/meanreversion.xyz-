"""Run the same fixed checks in the TQQQ workspace's import namespace."""
from tqqq_workspace import engine_module

if __name__ == "__main__":
    engine_module("diagnostics_test_runner").main()
