"""Allow running as ``python3 -m uptriage``."""

if __name__ == "__main__":
    from uptriage import require_supported_python

    require_supported_python()
    from uptriage.cli import main

    raise SystemExit(main())
