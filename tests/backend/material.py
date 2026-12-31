"""Texts for the rule generator. tests/qgen/kiem_tra is left out of the published source (CC BY-NC-SA), so a test that needs it is skipped there."""

from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[1] / "qgen/kiem_tra/tai_lieu"


def material(name: str = "en_bio_components_of_the_blood") -> Path:
    """Skips only when the whole folder is absent; a single missing file still fails the test."""
    if not FOLDER.is_dir():
        pytest.skip("tests/qgen/kiem_tra is not part of the published source")
    return FOLDER / f"{name}.txt"


def materials(pattern: str) -> list[Path]:
    return sorted(material().parent.glob(pattern))
