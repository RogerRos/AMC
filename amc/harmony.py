"""Advanced functional harmony: progressions, secondary dominants, pedal points.

Provides chord progressions based on circle-of-fifths motion, secondary
dominants for color, and pedal-point regions for climactic tension.
Supports variable harmonic rhythm (1, 2, or 4 chords per measure) and
both 4/4 and 3/4 time signatures.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .theory import (
    Key, Mode, Chord, ChordQuality, HALF, QUARTER,
)

# ---------------------------------------------------------------------------
# Diatonic chord construction
# ---------------------------------------------------------------------------

_MAJOR_QUALS = [
    ChordQuality.MAJOR,       # I
    ChordQuality.MINOR,       # ii
    ChordQuality.MINOR,       # iii
    ChordQuality.MAJOR,       # IV
    ChordQuality.MAJOR,       # V
    ChordQuality.MINOR,       # vi
    ChordQuality.DIMINISHED,  # vii°
]
_MINOR_QUALS = [
    ChordQuality.MINOR,       # i
    ChordQuality.DIMINISHED,  # ii°
    ChordQuality.MAJOR,       # III
    ChordQuality.MINOR,       # iv
    ChordQuality.MAJOR,       # V  (harmonic minor)
    ChordQuality.MAJOR,       # VI
    ChordQuality.DIMINISHED,  # vii° (harmonic minor)
]


def diatonic_chord(key: Key, degree: int) -> Chord:
    """Build the diatonic triad on *degree* (1-7)."""
    idx = (degree - 1) % 7
    root_pc = (key.root + key.scale_intervals[idx]) % 12

    if key.mode == Mode.MAJOR:
        quality = _MAJOR_QUALS[idx]
    else:
        quality = _MINOR_QUALS[idx]
        if idx == 4:  # V major in harmonic minor
            root_pc = (key.root + 7) % 12
            quality = ChordQuality.MAJOR
        elif idx == 6:  # vii° on raised 7th
            root_pc = (key.root + 11) % 12
            quality = ChordQuality.DIMINISHED

    return Chord(root_pc, quality)


def secondary_dominant(key: Key, target_degree: int) -> Chord:
    """V/target_degree - major chord a P5 above the target's root."""
    target_root = (key.root + key.scale_intervals[(target_degree - 1) % 7]) % 12
    dom_root = (target_root + 7) % 12  # P5 above
    return Chord(dom_root, ChordQuality.MAJOR)


# ---------------------------------------------------------------------------
# Harmonic event / plan
# ---------------------------------------------------------------------------

@dataclass
class HarmonicEvent:
    tick: int
    chord: Chord
    degree: int          # 1-7 (or 0 for secondary dominants)
    is_pedal: bool = False  # bass holds tonic regardless

    def __post_init__(self):
        if not isinstance(self.chord, Chord):
            raise TypeError(f"Expected Chord, got {type(self.chord)}")


@dataclass
class HarmonicPlan:
    events: list[HarmonicEvent]
    key: Key

    def chord_at_tick(self, tick: int) -> Chord:
        result = self.events[0].chord
        for ev in self.events:
            if ev.tick <= tick:
                result = ev.chord
            else:
                break
        return result

    def is_pedal_at_tick(self, tick: int) -> bool:
        result = self.events[0].is_pedal
        for ev in self.events:
            if ev.tick <= tick:
                result = ev.is_pedal
            else:
                break
        return result


# ---------------------------------------------------------------------------
# Progression templates (scale degrees)
# ---------------------------------------------------------------------------
# Each progression is a list of degrees for ONE PHRASE.
# Standard templates have 8 elements (for 2 chords/measure × 4 measures).
# All end V→I for authentic cadence.

PROG_MAJOR = [
    [1, 5, 6, 3, 4, 1, 5, 1],    # Classic
    [1, 4, 5, 1, 6, 2, 5, 1],    # With ii-V
    [1, 6, 4, 5, 1, 4, 5, 1],    # vi-IV-V
    [1, 5, 6, 4, 2, 5, 5, 1],    # With prolonged V
    [1, 3, 4, 2, 5, 1, 5, 1],    # iii-IV-ii-V
    [1, 2, 5, 1, 6, 4, 5, 1],    # ii-V opening
    [1, 6, 2, 5, 3, 6, 5, 1],    # Descending thirds
    [1, 4, 1, 5, 6, 4, 5, 1],    # Plagal motion
    [1, 6, 3, 4, 1, 2, 5, 1],    # Falling third sequence
]

PROG_MAJOR_CIRCLE = [
    [1, 4, 7, 3, 6, 2, 5, 1],    # Full circle
    [1, 5, 1, 4, 7, 3, 5, 1],    # Partial circle
    [1, 4, 2, 5, 3, 6, 5, 1],    # Alternating circle
    [1, 6, 2, 5, 1, 4, 5, 1],    # Circle with resolution
]

PROG_MINOR = [
    [1, 4, 5, 1, 6, 4, 5, 1],
    [1, 7, 3, 6, 4, 2, 5, 1],    # Circle of fifths
    [1, 6, 3, 7, 1, 4, 5, 1],
    [1, 4, 7, 3, 6, 4, 5, 1],
    [1, 3, 6, 4, 1, 4, 5, 1],
    [1, 5, 6, 3, 4, 2, 5, 1],    # Dramatic minor
    [1, 3, 7, 1, 6, 4, 5, 1],    # III-VII exploration
    [1, 4, 1, 7, 3, 6, 5, 1],    # Plagal minor
    [1, 6, 7, 1, 4, 2, 5, 1],    # Ascending sequence
]

PROG_MINOR_CIRCLE = [
    [1, 4, 7, 3, 6, 2, 5, 1],
    [1, 5, 1, 4, 7, 6, 5, 1],
    [1, 4, 2, 5, 3, 6, 5, 1],    # Alternating circle minor
    [1, 6, 2, 5, 1, 7, 5, 1],    # Circle with leading tone
]

# Slow progressions for harmonic_rhythm=1 (4 elements per phrase)
PROG_MAJOR_SLOW = [
    [1, 4, 5, 1],
    [1, 6, 5, 1],
    [1, 2, 5, 1],
    [1, 4, 2, 1],
]

PROG_MINOR_SLOW = [
    [1, 4, 5, 1],
    [1, 6, 5, 1],
    [1, 7, 5, 1],
    [1, 4, 7, 1],
]


def generate_harmonic_plan(
    key: Key,
    measures: int,
    rng: np.random.Generator,
    pedal_last: int = 0,
    use_secondary_dom: bool = True,
    chords_per_measure: int = 2,
    beats_per_measure: int = 4,
) -> HarmonicPlan:
    """Generate an advanced harmonic plan for *measures* measures."""
    total_chords = measures * chords_per_measure
    chord_duration = (QUARTER * beats_per_measure) // chords_per_measure

    # Pick progressions based on harmonic rhythm
    if key.mode == Mode.MAJOR:
        if chords_per_measure == 1:
            all_progs = PROG_MAJOR_SLOW
        else:
            all_progs = PROG_MAJOR + PROG_MAJOR_CIRCLE
    else:
        if chords_per_measure == 1:
            all_progs = PROG_MINOR_SLOW
        else:
            all_progs = PROG_MINOR + PROG_MINOR_CIRCLE

    prog = list(all_progs[int(rng.integers(0, len(all_progs)))])

    # Tile to fill
    degrees: list[int] = []
    while len(degrees) < total_chords:
        if len(degrees) > 0 and rng.random() < 0.3:
            prog = list(all_progs[int(rng.integers(0, len(all_progs)))])
        degrees.extend(prog)
    degrees = degrees[:total_chords]

    # Force authentic cadence
    if total_chords >= 2:
        degrees[-2] = 5
        degrees[-1] = 1

    # Build events
    events: list[HarmonicEvent] = []
    for i, deg in enumerate(degrees):
        tick = i * chord_duration

        if (use_secondary_dom and i + 1 < len(degrees)
                and rng.random() < 0.15 and deg not in (1, 5)):
            next_deg = degrees[i + 1]
            chord = secondary_dominant(key, next_deg)
            events.append(HarmonicEvent(tick=tick, chord=chord, degree=0))
        else:
            chord = diatonic_chord(key, deg)
            events.append(HarmonicEvent(tick=tick, chord=chord, degree=deg))

    # Apply pedal point to last N measures
    if pedal_last > 0:
        pedal_start_chord = max(0, total_chords - pedal_last * chords_per_measure)
        for i in range(pedal_start_chord, total_chords):
            events[i] = HarmonicEvent(
                tick=events[i].tick,
                chord=events[i].chord,
                degree=events[i].degree,
                is_pedal=True,
            )

    return HarmonicPlan(events=events, key=key)
