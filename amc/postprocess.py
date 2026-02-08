"""Post-production: multi-pass consonance verification and melodic correction.

Iterates until every audible moment is perfectly consonant:

Pass 1  - Beat correction:
    At every QUARTER boundary, ALL sounding notes must be chord tones.
    Non-chord tones snapped to nearest chord tone (preserving melodic direction).

Pass 2  - Off-beat correction:
    At every EIGHTH boundary, each note checked against sounding bass.
    If the interval with bass is dissonant, snap to nearest chord tone.

Pass 3  - Cross-voice consonance (ALL ticks, ALL sounding notes):
    At every tick where any note starts, check all sounding note pairs.
    If any pair is dissonant, snap the inner-voice note to chord tone.

Pass 4  - Voice crossing fix:
    At every tick with 2+ sounding notes, ensure voice ordering.

Pass 5  - Melodic smoothing:
    Within each voice, flag leaps > octave and nudge toward nearest chord tone.

Repeats up to max_iterations until zero corrections needed.
"""

from __future__ import annotations

from collections import defaultdict

from .theory import (
    Chord, Key, Note,
    CONSONANCES, CONSONANCES_UPPER, VOICE_RANGES,
    QUARTER, EIGHTH, SIXTEENTH,
)


# ---------------------------------------------------------------------------
# Chord timeline lookup
# ---------------------------------------------------------------------------

class ChordMap:
    """Efficient chord lookup by tick (sorted list + linear scan)."""

    def __init__(self, events: list[tuple[int, Chord]]) -> None:
        self.events = sorted(events, key=lambda x: x[0])

    def at(self, tick: int) -> Chord:
        from .theory import ChordQuality
        result = self.events[0][1] if self.events else Chord(0, ChordQuality.MAJOR)
        for t, ch in self.events:
            if t <= tick:
                result = ch
            else:
                break
        return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _snap_directional(pitch: int, chord: Chord, voice_range: tuple[int, int],
                      prev_pitch: int | None = None) -> int:
    """Snap to nearest chord tone, preferring melodic direction."""
    lo, hi = voice_range
    tones = chord.tones_in_range(lo, hi)
    if not tones:
        return pitch

    if prev_pitch is not None:
        direction = pitch - prev_pitch
        if direction > 0:
            above = [t for t in tones if t >= pitch]
            if above:
                return above[0]
        elif direction < 0:
            below = [t for t in tones if t <= pitch]
            if below:
                return below[-1]

    return min(tones, key=lambda t: abs(t - pitch))


def _snap_consonant(pitch: int, chord: Chord, voice_range: tuple[int, int],
                    other_pitches: list[int], voice: int,
                    other_voices: list[int],
                    prev_pitch: int | None = None) -> int:
    """Snap to nearest chord tone that is consonant with all other_pitches."""
    lo, hi = voice_range
    tones = chord.tones_in_range(lo, hi)
    if not tones:
        return pitch

    def is_consonant_with_all(candidate: int) -> bool:
        for op, ov in zip(other_pitches, other_voices):
            involves_bass = (voice == 3 or ov == 3)
            cons = CONSONANCES if involves_bass else CONSONANCES_UPPER
            iv = abs(candidate - op) % 12
            if iv not in cons:
                return False
        return True

    # Prefer chord tones consonant with all others
    good = [t for t in tones if is_consonant_with_all(t)]
    if good:
        if prev_pitch is not None:
            direction = pitch - prev_pitch
            if direction > 0:
                above = [t for t in good if t >= pitch]
                if above:
                    return above[0]
            elif direction < 0:
                below = [t for t in good if t <= pitch]
                if below:
                    return below[-1]
        return min(good, key=lambda t: abs(t - pitch))

    # Fallback: nearest chord tone regardless
    return min(tones, key=lambda t: abs(t - pitch))


def _group_by_voice(notes: list[Note]) -> dict[int, list[Note]]:
    by_voice: dict[int, list[Note]] = defaultdict(list)
    for n in notes:
        by_voice[n.voice].append(n)
    for v in by_voice:
        by_voice[v].sort(key=lambda n: n.start_tick)
    return by_voice


def _bass_pitch_at(tick: int, bass_notes: list[Note]) -> int | None:
    result = None
    for n in bass_notes:
        if n.start_tick <= tick:
            if n.start_tick + n.duration_ticks > tick:
                result = n.pitch
        elif n.start_tick > tick:
            break
    return result


def _notes_attacking_at(tick: int, notes: list[Note]) -> list[Note]:
    return [n for n in notes if n.start_tick == tick]


def _notes_sounding_at(tick: int, notes: list[Note]) -> list[Note]:
    """All notes sounding at a given tick (started before/at and not yet ended)."""
    return [n for n in notes
            if n.start_tick <= tick < n.start_tick + n.duration_ticks]


def _pick_snap_target(na: Note, nb: Note) -> Note:
    """Pick which note to snap: prefer inner voices (alto/tenor), avoid bass/soprano."""
    # Never snap bass if possible
    if na.voice == 3 and nb.voice != 3:
        return nb
    if nb.voice == 3 and na.voice != 3:
        return na
    # Never snap soprano if possible
    if na.voice == 0 and nb.voice != 0:
        return nb
    if nb.voice == 0 and na.voice != 0:
        return na
    # Snap the inner voice (higher voice number = lower pitch expected)
    return na if na.voice > nb.voice else nb


# ---------------------------------------------------------------------------
# Main verification engine
# ---------------------------------------------------------------------------

def verify_and_correct(
    notes: list[Note],
    chord_timeline: list[tuple[int, Chord]],
    key: Key,
    max_iterations: int = 8,
) -> list[Note]:
    """Multi-pass consonance correction. Returns corrected note list."""
    if not notes or not chord_timeline:
        return notes

    cmap = ChordMap(chord_timeline)
    by_voice = _group_by_voice(notes)
    bass_notes = by_voice.get(3, [])

    for iteration in range(max_iterations):
        corrections = 0

        # --- Pass 1: Beat-boundary chord-tone enforcement ---
        for v in range(4):
            prev_pitch = None
            for note in by_voice.get(v, []):
                on_beat = (note.start_tick % QUARTER) == 0
                if not on_beat:
                    prev_pitch = note.pitch
                    continue

                chord = cmap.at(note.start_tick)
                if chord.contains_pc(note.pitch % 12):
                    prev_pitch = note.pitch
                    continue

                old = note.pitch
                note.pitch = _snap_directional(
                    note.pitch, chord, VOICE_RANGES[v], prev_pitch)
                if note.pitch != old:
                    corrections += 1
                prev_pitch = note.pitch

        # --- Pass 2: Eighth-boundary vs bass ---
        for v in range(3):  # upper voices only
            prev_pitch = None
            for note in by_voice.get(v, []):
                on_eighth = (note.start_tick % EIGHTH) == 0
                if not on_eighth:
                    prev_pitch = note.pitch
                    continue

                chord = cmap.at(note.start_tick)
                if chord.contains_pc(note.pitch % 12):
                    prev_pitch = note.pitch
                    continue

                bass_p = _bass_pitch_at(note.start_tick, bass_notes)
                if bass_p is not None:
                    iv = abs(note.pitch - bass_p) % 12
                    if iv not in CONSONANCES:
                        old = note.pitch
                        note.pitch = _snap_directional(
                            note.pitch, chord, VOICE_RANGES[v], prev_pitch)
                        if note.pitch != old:
                            corrections += 1
                prev_pitch = note.pitch

        # --- Pass 3: Cross-voice consonance at ALL attack ticks ---
        # Check all sounding notes (not just attacking) at every tick
        all_notes_flat = []
        for v_notes in by_voice.values():
            all_notes_flat.extend(v_notes)
        all_notes_flat.sort(key=lambda n: n.start_tick)

        # Collect ALL ticks where any note starts
        all_ticks = sorted(set(n.start_tick for n in all_notes_flat))

        for tick in all_ticks:
            # Get all notes sounding at this tick (sustained + attacking)
            sounding = _notes_sounding_at(tick, all_notes_flat)
            if len(sounding) < 2:
                continue

            chord = cmap.at(tick)

            # Check all pairs
            for i, na in enumerate(sounding):
                for nb in sounding[i + 1:]:
                    involves_bass = (na.voice == 3 or nb.voice == 3)
                    cons = CONSONANCES if involves_bass else CONSONANCES_UPPER
                    iv = abs(na.pitch - nb.pitch) % 12
                    if iv not in cons:
                        target_note = _pick_snap_target(na, nb)
                        # Collect other pitches for consonant snap
                        others_p = [n.pitch for n in sounding if n is not target_note]
                        others_v = [n.voice for n in sounding if n is not target_note]
                        old = target_note.pitch
                        target_note.pitch = _snap_consonant(
                            target_note.pitch, chord,
                            VOICE_RANGES[target_note.voice],
                            others_p, target_note.voice, others_v)
                        if target_note.pitch != old:
                            corrections += 1

        # --- Pass 4: Voice crossing fix ---
        for tick in all_ticks:
            sounding = _notes_sounding_at(tick, all_notes_flat)
            # Group by voice, take the note with latest start (most current)
            voice_pitch: dict[int, Note] = {}
            for n in sounding:
                if n.voice not in voice_pitch or n.start_tick > voice_pitch[n.voice].start_tick:
                    voice_pitch[n.voice] = n
            voices = sorted(voice_pitch.values(), key=lambda n: n.voice)
            for i in range(len(voices) - 1):
                higher_v = voices[i]      # lower voice number = higher pitch expected
                lower_v = voices[i + 1]   # higher voice number = lower pitch expected
                if higher_v.pitch < lower_v.pitch:
                    higher_v.pitch, lower_v.pitch = lower_v.pitch, higher_v.pitch
                    corrections += 1

        # --- Pass 5: Smooth large leaps within each voice ---
        for v in range(4):
            v_notes = by_voice.get(v, [])
            for i in range(1, len(v_notes)):
                leap = abs(v_notes[i].pitch - v_notes[i - 1].pitch)
                if leap > 12:  # larger than octave
                    chord = cmap.at(v_notes[i].start_tick)
                    old = v_notes[i].pitch
                    v_notes[i].pitch = _snap_directional(
                        v_notes[i].pitch, chord,
                        VOICE_RANGES[v], v_notes[i - 1].pitch)
                    if v_notes[i].pitch != old:
                        corrections += 1

        if corrections == 0:
            break

        # Refresh bass_notes after corrections
        bass_notes = by_voice.get(3, [])

    # Reassemble
    result = []
    for v_notes in by_voice.values():
        result.extend(v_notes)
    result.sort(key=lambda n: (n.start_tick, n.voice))
    return result
