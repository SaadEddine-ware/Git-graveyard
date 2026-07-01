"""Git Graveyard — find abandoned branches, dead code, and forgotten work."""

__version__ = "1.0.0"
__author__ = "AKUMA-creator-ng"

from git_graveyard.analyzer import Graveyard
from git_graveyard.git import GitClient

__all__ = ["Graveyard", "GitClient"]
