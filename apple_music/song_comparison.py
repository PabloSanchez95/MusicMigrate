"""Interactive helper for comparing exported song-title lists."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable


class SongListComparator:
    """Compare two sorted song lists without provider-specific configuration."""

    def __init__(self, left: Iterable[str], right: Iterable[str]) -> None:
        self.left = sorted(title.strip().casefold() for title in left if title.strip())
        self.right = sorted(
            title.strip().casefold() for title in right if title.strip()
        )

    @classmethod
    def from_files(cls, left: Path, right: Path) -> "SongListComparator":
        return cls(
            left.read_text(encoding="utf-8").splitlines(),
            right.read_text(encoding="utf-8").splitlines(),
        )

    def compare_interactively(self, read_command: Callable[[str], str] = input) -> None:
        left_index = right_index = 0
        while left_index < len(self.left) and right_index < len(self.right):
            print(f"{self.left[left_index]} | {self.right[right_index]}")
            command = read_command(
                "[l] advance left, [r] advance right, [Enter] both: "
            )
            if command.casefold() == "l":
                left_index += 1
            elif command.casefold() == "r":
                right_index += 1
            else:
                left_index += 1
                right_index += 1


def compare_songs(left_file: str, right_file: str) -> None:
    """Compatibility helper for the former utility function."""
    SongListComparator.from_files(
        Path(left_file), Path(right_file)
    ).compare_interactively()
