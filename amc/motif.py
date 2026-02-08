"""Motif generation, fractal evolution, and development techniques."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .theory import Key, QUARTER, EIGHTH, DOTTED_QUARTER, HALF, SIXTEENTH, WHOLE


@dataclass
class Motif:
    degrees: list[int]       # 1-based scale degrees
    durations: list[int]     # tick durations
    start_octave: int = 4

    @property
    def total_ticks(self) -> int:
        return sum(self.durations)

    @property
    def length(self) -> int:
        return len(self.degrees)


# --- Contour templates (relative scale-degree motion) ---
CONTOUR_TEMPLATES = [
    [0, 1, 1, 1, -1, -1, -1],        # arch
    [0, 1, 1, 1, 1, -1],              # ascent
    [0, -1, -1, 1, 1, 1],             # descent-rise
    [0, -1, -1, -1, 1, 1, 1],         # valley
    [0, 1, -1, 1, -1, 1],             # zigzag
    [0, 1, 1, -1],                    # gentle arch
    [0, -1, -1, -1],                  # step descent
    [0, 1, -1, 1, 1, -1, -1],         # wave
    [0, 1, 2, 1, -1, -2, -1],         # wide arch
    [0, -1, 1, 2, 1, -1, -2],         # dip and soar
    [0, 1, -1, -1, 1, 1, -1, 1],      # complex wave
    [0, 2, -1, 1, -2, 1],             # dramatic leaps
    [0, 1, 1, 1, 1, 1],               # persistent ascent
    [0, -1, -1, -1, -1, -1],          # persistent descent
]

RHYTHM_TEMPLATES = [
    [QUARTER, QUARTER, QUARTER, QUARTER],
    [QUARTER, EIGHTH, EIGHTH, QUARTER, QUARTER],
    [EIGHTH, EIGHTH, QUARTER, QUARTER, QUARTER],
    [DOTTED_QUARTER, EIGHTH, QUARTER, QUARTER],
    [HALF, QUARTER, QUARTER],
    [QUARTER, QUARTER, HALF],
    [EIGHTH, EIGHTH, EIGHTH, EIGHTH, QUARTER, QUARTER],
    [QUARTER, DOTTED_QUARTER, EIGHTH, QUARTER],
    [SIXTEENTH, SIXTEENTH, EIGHTH, QUARTER, QUARTER, QUARTER],
    [EIGHTH, SIXTEENTH, SIXTEENTH, EIGHTH, EIGHTH, QUARTER],
    [QUARTER, SIXTEENTH, SIXTEENTH, SIXTEENTH, SIXTEENTH, QUARTER],
    [DOTTED_QUARTER, EIGHTH, EIGHTH, EIGHTH, QUARTER],
    [SIXTEENTH, SIXTEENTH, SIXTEENTH, SIXTEENTH, QUARTER, HALF],
    [EIGHTH, DOTTED_QUARTER, QUARTER, EIGHTH, EIGHTH],
]

_START_DEGREES = [1, 3, 5, 1, 5]


def generate_motif(key: Key, rng: np.random.Generator) -> Motif:
    """Generate a motif using contour + rhythm templates."""
    rhythm = list(RHYTHM_TEMPLATES[int(rng.integers(0, len(RHYTHM_TEMPLATES)))])
    num_notes = len(rhythm)

    contour = list(CONTOUR_TEMPLATES[int(rng.integers(0, len(CONTOUR_TEMPLATES)))])
    while len(contour) < num_notes:
        contour.append(int(rng.choice([-1, 0, 1])))
    contour = contour[:num_notes]

    start_deg = int(rng.choice(_START_DEGREES))
    degrees = [start_deg]
    for i in range(1, num_notes):
        direction = contour[i]
        if direction == 0:
            degrees.append(degrees[-1])
        else:
            step = direction if rng.random() < 0.8 else direction * int(rng.choice([2, 3]))
            new_deg = max(1, min(8, degrees[-1] + step))
            degrees.append(new_deg)

    return Motif(degrees=degrees, durations=rhythm)


# --- Fractal evolution ---

def evolve_motif(
    motif: Motif, rng: np.random.Generator, strength: float = 0.2,
) -> Motif:
    """Gradually mutate the motif. Higher strength = more mutation.

    This creates fractal evolution: small changes accumulate over time,
    transforming the motif while maintaining recognizability.
    """
    new_degrees = list(motif.degrees)
    new_durations = list(motif.durations)

    # Pitch mutations
    for i in range(len(new_degrees)):
        if rng.random() < strength:
            delta = int(rng.choice([-1, 1]))
            new_degrees[i] = max(1, min(8, new_degrees[i] + delta))

    # Rhythmic mutations (less frequent)
    dur_options = [SIXTEENTH, EIGHTH, DOTTED_QUARTER, QUARTER, HALF]
    for i in range(len(new_durations)):
        if rng.random() < strength * 0.3:
            # Shift to adjacent duration value
            closest = min(range(len(dur_options)),
                          key=lambda j: abs(dur_options[j] - new_durations[i]))
            new_idx = max(0, min(len(dur_options) - 1,
                                 closest + int(rng.choice([-1, 1]))))
            new_durations[i] = dur_options[new_idx]

    # Structural mutation: insert or remove a note (rare)
    if rng.random() < strength * 0.15:
        if len(new_degrees) < 10 and rng.random() < 0.5:
            idx = int(rng.integers(0, len(new_degrees)))
            mid_deg = max(1, min(8, new_degrees[idx] + int(rng.choice([-1, 1]))))
            new_degrees.insert(idx, mid_deg)
            dur = new_durations[idx]
            half_dur = max(SIXTEENTH, dur // 2)
            new_durations[idx] = half_dur
            new_durations.insert(idx, half_dur)
        elif len(new_degrees) > 3:
            idx = int(rng.integers(0, len(new_degrees)))
            removed_dur = new_durations.pop(idx)
            new_degrees.pop(idx)
            if new_durations:
                new_durations[-1] += removed_dur

    return Motif(degrees=new_degrees, durations=new_durations,
                 start_octave=motif.start_octave)


# --- Classical development techniques ---

def invert(motif: Motif) -> Motif:
    """Mirror intervals around the first note."""
    if not motif.degrees:
        return motif
    anchor = motif.degrees[0]
    inverted = [max(1, min(8, anchor - (d - anchor))) for d in motif.degrees]
    return Motif(degrees=inverted, durations=list(motif.durations),
                 start_octave=motif.start_octave)


def retrograde(motif: Motif) -> Motif:
    return Motif(degrees=list(reversed(motif.degrees)),
                 durations=list(reversed(motif.durations)),
                 start_octave=motif.start_octave)


def sequence(motif: Motif, step: int) -> Motif:
    shifted = [max(1, min(8, d + step)) for d in motif.degrees]
    return Motif(degrees=shifted, durations=list(motif.durations),
                 start_octave=motif.start_octave)


def fragment(motif: Motif, head: bool = True, length: int | None = None) -> Motif:
    n = length or max(2, len(motif.degrees) // 2)
    n = min(n, len(motif.degrees))
    if head:
        return Motif(degrees=motif.degrees[:n], durations=motif.durations[:n],
                     start_octave=motif.start_octave)
    return Motif(degrees=motif.degrees[-n:], durations=motif.durations[-n:],
                 start_octave=motif.start_octave)


def augmentation(motif: Motif) -> Motif:
    return Motif(degrees=list(motif.degrees),
                 durations=[min(d * 2, WHOLE) for d in motif.durations],
                 start_octave=motif.start_octave)


def diminution(motif: Motif) -> Motif:
    return Motif(degrees=list(motif.degrees),
                 durations=[max(d // 2, SIXTEENTH) for d in motif.durations],
                 start_octave=motif.start_octave)
