"""Music theory fundamentals: Pitch, Key, Interval, Note, Chord, durations."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

# Tick durations at 480 ticks per quarter note
WHOLE = 1920
HALF = 960
QUARTER = 480
EIGHTH = 240
SIXTEENTH = 120
DOTTED_HALF = 1440
DOTTED_QUARTER = 720
DOTTED_EIGHTH = 360

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

_NAME_TO_PC: dict[str, int] = {
    "C": 0, "B#": 0,
    "C#": 1, "Db": 1,
    "D": 2,
    "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4,
    "F": 5, "E#": 5,
    "F#": 6, "Gb": 6,
    "G": 7,
    "G#": 8, "Ab": 8,
    "A": 9,
    "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11,
}

MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11]
MINOR_SCALE = [0, 2, 3, 5, 7, 8, 10]  # Natural minor

# Intervals mod 12 that are consonant in two-voice counterpoint
CONSONANCES = frozenset({0, 3, 4, 7, 8, 9})  # P1, m3, M3, P5, m6, M6
PERFECT_CONSONANCES = frozenset({0, 7})        # P1/P8, P5
IMPERFECT_CONSONANCES = frozenset({3, 4, 8, 9})  # m3, M3, m6, M6
# P4 is consonant between upper voices but dissonant against bass
CONSONANCES_UPPER = frozenset({0, 3, 4, 5, 7, 8, 9})  # + P4

# SATB voice ranges (MIDI)
VOICE_RANGES = [
    (60, 81),  # Voice 0 - Soprano: C4–A5
    (55, 74),  # Voice 1 - Alto: G3–D5
    (48, 67),  # Voice 2 - Tenor: C3–G4
    (36, 60),  # Voice 3 - Bass: C2–C4
]
VOICE_NAMES = ["Soprano", "Alto", "Tenor", "Bass"]


class Mode(Enum):
    MAJOR = auto()
    MINOR = auto()


class IntervalType(Enum):
    PERFECT_CONSONANCE = auto()
    IMPERFECT_CONSONANCE = auto()
    DISSONANCE = auto()


class ChordQuality(Enum):
    MAJOR = auto()
    MINOR = auto()
    DIMINISHED = auto()


def classify_interval(semitones: int) -> IntervalType:
    s = abs(semitones) % 12
    if s in PERFECT_CONSONANCES:
        return IntervalType.PERFECT_CONSONANCE
    if s in IMPERFECT_CONSONANCES:
        return IntervalType.IMPERFECT_CONSONANCE
    return IntervalType.DISSONANCE


def is_consonant(semitones: int) -> bool:
    return abs(semitones) % 12 in CONSONANCES


def nearest_pitch(pitch_class: int, target: int) -> int:
    """Find MIDI pitch with given pitch class nearest to target."""
    base = (target // 12) * 12 + pitch_class
    candidates = [base - 12, base, base + 12]
    return min(candidates, key=lambda p: abs(p - target))


@dataclass(frozen=True, slots=True)
class Chord:
    root_pc: int          # pitch class 0-11
    quality: ChordQuality

    def tone_pcs(self) -> list[int]:
        offsets = {
            ChordQuality.MAJOR: [0, 4, 7],
            ChordQuality.MINOR: [0, 3, 7],
            ChordQuality.DIMINISHED: [0, 3, 6],
        }
        return [(self.root_pc + o) % 12 for o in offsets[self.quality]]

    def contains_pc(self, pc: int) -> bool:
        return pc % 12 in self.tone_pcs()

    def tones_in_range(self, low: int, high: int) -> list[int]:
        pcs = set(self.tone_pcs())
        return [m for m in range(low, high + 1) if m % 12 in pcs]


@dataclass(frozen=True, slots=True)
class Pitch:
    midi: int

    @property
    def pitch_class(self) -> int:
        return self.midi % 12

    @property
    def octave(self) -> int:
        return self.midi // 12 - 1

    @property
    def name(self) -> str:
        return f"{NOTE_NAMES[self.pitch_class]}{self.octave}"

    def transpose(self, semitones: int) -> Pitch:
        new = self.midi + semitones
        if not 0 <= new <= 127:
            raise ValueError(f"Pitch {new} out of MIDI range")
        return Pitch(new)

    def __int__(self) -> int:
        return self.midi


@dataclass(frozen=True, slots=True)
class Key:
    root: int   # pitch class 0-11
    mode: Mode

    @property
    def scale_intervals(self) -> list[int]:
        return MAJOR_SCALE if self.mode == Mode.MAJOR else MINOR_SCALE

    def scale_pitches(self, octave: int) -> list[int]:
        base = (octave + 1) * 12 + self.root
        return [base + i for i in self.scale_intervals]

    def scale_pitches_in_range(self, low: int, high: int) -> list[int]:
        result = []
        for octave in range(-1, 10):
            for p in self.scale_pitches(octave):
                if low <= p <= high:
                    result.append(p)
        return sorted(set(result))

    def is_diatonic(self, midi_pitch: int) -> bool:
        pc = midi_pitch % 12
        return (pc - self.root) % 12 in self.scale_intervals

    def degree(self, midi_pitch: int) -> int | None:
        pc = (midi_pitch % 12 - self.root) % 12
        try:
            return self.scale_intervals.index(pc) + 1
        except ValueError:
            return None

    def pitch_on_degree(self, deg: int, octave: int) -> int:
        idx = (deg - 1) % 7
        base = (octave + 1) * 12 + self.root
        return base + self.scale_intervals[idx]

    def leading_tone(self) -> int:
        return (self.root + 11) % 12  # always a half step below tonic

    def dominant_pitch_class(self) -> int:
        return (self.root + 7) % 12

    def relative_key(self) -> Key:
        if self.mode == Mode.MAJOR:
            return Key((self.root + 9) % 12, Mode.MINOR)
        return Key((self.root + 3) % 12, Mode.MAJOR)

    def dominant_key(self) -> Key:
        return Key((self.root + 7) % 12, self.mode)

    def subdominant_key(self) -> Key:
        return Key((self.root + 5) % 12, self.mode)

    def mediant_key(self) -> Key:
        if self.mode == Mode.MINOR:
            return Key((self.root + 3) % 12, Mode.MAJOR)
        return Key((self.root + 4) % 12, Mode.MINOR)

    @staticmethod
    def parse(s: str) -> Key:
        s = s.strip()
        if s.endswith("m"):
            mode = Mode.MINOR
            note_str = s[:-1]
        else:
            mode = Mode.MAJOR
            note_str = s
        if note_str not in _NAME_TO_PC:
            raise ValueError(f"Unknown note: {note_str!r}")
        return Key(_NAME_TO_PC[note_str], mode)

    def __str__(self) -> str:
        name = NOTE_NAMES[self.root]
        return f"{name}m" if self.mode == Mode.MINOR else name


@dataclass(slots=True)
class Note:
    pitch: int
    start_tick: int
    duration_ticks: int
    velocity: int = 80
    voice: int = 0       # 0 = soprano, 1 = bass
