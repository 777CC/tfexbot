"""Custom strategy loading.

A user-supplied Python script becomes a strategy by defining either:

    1. A subclass of `Strategy` named `strategy` or decorated with `@register`,
       OR
    2. A function `on_bar(bar, history, ctx, params) -> Signal | None`, in
       which case it is wrapped in `CallableStrategy`.

Scripts may also define a `params` dict that seeds defaults.

Example script (see examples/custom_script.py):

    from tfexbot import Signal, Side
    from tfexbot.indicators import ema

    params = {"fast": 10, "slow": 30}

    def on_bar(bar, history, ctx, p):
        closes = [b.close for b in history]
        if len(closes) < p["slow"] + 2:
            return None
        f = ema(closes, p["fast"])
        s = ema(closes, p["slow"])
        if f[-1] is None or s[-1] is None:
            return None
        if f[-1] > s[-1] and f[-2] <= s[-2]:
            return Signal(Side.LONG, reason="custom long")
        if f[-1] < s[-1] and f[-2] >= s[-2]:
            return Signal(Side.SHORT, reason="custom short")
        return None
"""

from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path
from typing import Dict, Optional

from .strategy import CallableStrategy, Strategy


_registry: Dict[str, type] = {}


def register(cls: type) -> type:
    """Decorator to explicitly mark a strategy class inside a script."""
    if not issubclass(cls, Strategy):
        raise TypeError("register() only accepts Strategy subclasses")
    _registry[cls.__name__] = cls
    return cls


def load_strategy_script(path: str | Path, **overrides) -> Strategy:
    """Load a strategy from a Python file.

    `overrides` are merged over the script's `params` dict.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)

    spec = importlib.util.spec_from_file_location(f"tfexbot_script_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    module.register = register  # type: ignore[attr-defined]
    spec.loader.exec_module(module)

    params: Dict[str, object] = dict(getattr(module, "params", {}))
    params.update(overrides)

    # 1. Explicit subclass binding via `strategy = MyStrategy(...)` or `class strategy`.
    cand = getattr(module, "strategy", None)
    if isinstance(cand, Strategy):
        return cand
    if inspect.isclass(cand) and issubclass(cand, Strategy):
        return cand(**params)

    # 2. Any Strategy subclass defined in the script.
    for name, obj in vars(module).items():
        if (
            inspect.isclass(obj)
            and issubclass(obj, Strategy)
            and obj is not Strategy
            and obj.__module__ == module.__name__
        ):
            return obj(**params)

    # 3. Fallback: `on_bar` function.
    fn = getattr(module, "on_bar", None)
    if callable(fn):
        return CallableStrategy(fn, **params)

    raise ValueError(
        f"{path}: no strategy found. Define a Strategy subclass, "
        "set `strategy = ...`, or define `on_bar(bar, history, ctx, params)`."
    )
