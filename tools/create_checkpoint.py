"""Seal a developer checkpoint without invoking the runtime."""
from __future__ import annotations

if __package__:
    from .verify_checkpoint import main
else:
    from verify_checkpoint import main

if __name__ == "__main__":
    raise SystemExit(main(create=True))
