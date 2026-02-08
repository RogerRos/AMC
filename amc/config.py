"""Composition configuration and CLI argument parsing."""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from .theory import Key

VALID_CHARACTERS = ["contemplative", "lyrical", "playful", "dramatic", "virtuosic"]


@dataclass
class CompositionConfig:
    seed: str
    key: Key
    duration_seconds: int
    output_name: str
    output_format: str  # "wav", "mp3", "both"
    time_sig: tuple[int, int] | None = None       # None = seed decides
    character: str | None = None                    # None = seed decides
    tempo: int | None = None                        # None = seed decides

    @staticmethod
    def from_cli(args: list[str] | None = None) -> CompositionConfig:
        parser = argparse.ArgumentParser(
            description="AMC - Automatic Music Composer (Bach-style SATB counterpoint)"
        )
        parser.add_argument("seed", help="Seed string (determines the composition)")
        parser.add_argument(
            "-k", "--key", default="C",
            help="Key signature: C, Am, Eb, F#m, etc. (default: C)"
        )
        parser.add_argument(
            "-d", "--duration", type=int, default=60,
            help="Approximate duration in seconds (default: 60)"
        )
        parser.add_argument(
            "-o", "--output", default="output",
            help="Output filename base (default: output)"
        )
        parser.add_argument(
            "-f", "--format", default="wav", choices=["wav", "mp3", "both"],
            help="Output format (default: wav)"
        )
        parser.add_argument(
            "-t", "--time-sig", default=None, choices=["3/4", "4/4"],
            help="Time signature (default: seed decides)"
        )
        parser.add_argument(
            "-c", "--character", default=None, choices=VALID_CHARACTERS,
            help="Character/mood (default: seed decides)"
        )
        parser.add_argument(
            "--tempo", type=int, default=None,
            help="Tempo in BPM, 56-144 (default: seed decides)"
        )
        parsed = parser.parse_args(args)

        # Parse time signature
        time_sig = None
        if parsed.time_sig:
            num = int(parsed.time_sig.split("/")[0])
            time_sig = (num, 4)

        # Validate tempo
        tempo = parsed.tempo
        if tempo is not None and not (56 <= tempo <= 144):
            parser.error(f"Tempo must be between 56 and 144, got {tempo}")

        return CompositionConfig(
            seed=parsed.seed,
            key=Key.parse(parsed.key),
            duration_seconds=parsed.duration,
            output_name=parsed.output,
            output_format=parsed.format,
            time_sig=time_sig,
            character=parsed.character,
            tempo=tempo,
        )
