"""Single source of truth for the NEXUS TOOLX application version and build identity."""

from __future__ import annotations

import os

__version__ = "1.0.0-rc.1"


def build_info() -> dict[str, str]:
    """Return version plus optional release provenance injected at build/deploy time."""
    return {
        "version": __version__,
        "build_id": os.getenv("NEXUS_BUILD_ID", "dev-local"),
        "git_commit": os.getenv("NEXUS_GIT_COMMIT", "unknown"),
    }
