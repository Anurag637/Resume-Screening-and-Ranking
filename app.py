"""Backward-compatible entrypoint delegating to TalentRank Pro (FastAPI v2)."""

from app.main import app  # noqa: F401

if __name__ == "__main__":
    from run import main

    main()
