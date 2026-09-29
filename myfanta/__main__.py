"""Allow running the application with ``python -m myfanta``."""

from .app import main

if __name__ == "__main__":
    raise SystemExit(main())
