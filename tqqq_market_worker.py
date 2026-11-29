"""Supervised TQQQ market worker with its own records and advisory lock."""
from tqqq_workspace import engine_module

if __name__ == "__main__":
    engine_module("market_state_worker").main()
