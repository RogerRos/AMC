"""Four-voice contrapuntal engine.

Architecture
────────────
1. **Skeleton**: beat-by-beat constraint satisfaction.
   - Consonance on ALL beats (hard on strong, -6 soft on weak).
   - Anti-repetition: -8 penalty + forced non-repeat fallback.
   - Direction-driven stepwise motion with range-bounce.
   - Strong contrary motion bonus (+3.5 per voice pair).

2. **Elaboration**: ALL voices get melodic motion.
   - Lead (rotating, shuffled): 20 patterns, density-aware.
   - Extended runs: up to 35% chance of 2-beat virtuosic runs (10 patterns).
   - Active: 14 eighth-note patterns.
   - Support: 8 patterns (never static quarters).
   - Pattern memory: no consecutive repeats.

3. **Post-production** (in composer.py): multi-pass consonance correction.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .harmony import HarmonicPlan
from .motif import Motif
from .theory import (
    Key, Note, Chord, ChordQuality, Mode,
    CONSONANCES, CONSONANCES_UPPER,
    PERFECT_CONSONANCES, IMPERFECT_CONSONANCES,
    VOICE_RANGES, nearest_pitch,
    QUARTER, EIGHTH, SIXTEENTH, HALF, DOTTED_QUARTER,
)

NUM_VOICES = 4


# ---------------------------------------------------------------------------
# Skeleton
# ---------------------------------------------------------------------------

@dataclass
class _Skel:
    tick: int
    beat: int
    pitch: int
    is_suspension: bool = False
    resolution: int | None = None


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

def _scale_step(pitch: int, direction: int, scale: list[int]) -> int:
    """Step to next scale pitch. Reverses at edges to never get stuck."""
    if direction > 0:
        above = [s for s in scale if s > pitch]
        if above:
            return above[0]
        below = [s for s in scale if s < pitch]
        return below[-1] if below else pitch
    below = [s for s in scale if s < pitch]
    if below:
        return below[-1]
    above = [s for s in scale if s > pitch]
    return above[0] if above else pitch


def _nearest_in(lst: list[int], target: int) -> int:
    if not lst:
        return target
    return min(lst, key=lambda x: abs(x - target))


def _scale_path(start: int, target: int, scale: list[int], n: int) -> list[int]:
    path = [start]
    cur = start
    for _ in range(n - 1):
        if cur < target:
            cur = _scale_step(cur, 1, scale)
        elif cur > target:
            cur = _scale_step(cur, -1, scale)
        else:
            nxt = _scale_step(cur, 1, scale)
            cur = nxt if nxt != cur else _scale_step(cur, -1, scale)
        path.append(cur)
    return path


def _parallel_perfect(p1a: int, p1b: int, p2a: int, p2b: int) -> bool:
    if p1a == p1b and p2a == p2b:
        return False
    iv1 = abs(p1a - p2a) % 12
    iv2 = abs(p1b - p2b) % 12
    return iv1 == iv2 and iv2 in PERFECT_CONSONANCES


def _arpeggio(start: int, tones: list[int], n: int) -> list[int]:
    st = sorted(set(tones)) or [start]
    idx = min(range(len(st)), key=lambda i: abs(st[i] - start))
    path, d = [], 1
    for _ in range(n):
        path.append(st[idx])
        ni = idx + d
        if ni >= len(st) or ni < 0:
            d *= -1
            ni = idx + d
        idx = max(0, min(len(st) - 1, ni))
    return path


def _chord_step(start: int, direction: int, chord: Chord,
                scale: list[int]) -> int:
    """Next chord tone in direction, falling back to scale step."""
    ct = chord.tones_in_range(start - 8, start + 8)
    if direction > 0:
        above = sorted(t for t in ct if t > start)
        if above:
            return above[0]
    else:
        below = sorted((t for t in ct if t < start), reverse=True)
        if below:
            return below[0]
    return _scale_step(start, direction, scale)


# ---------------------------------------------------------------------------
# Skeleton: bass
# ---------------------------------------------------------------------------

def _pick_bass(
    key: Key, chord: Chord, prev: int | None, prev_prev: int | None,
    is_pedal: bool, direction: int, is_strong: bool, rng: np.random.Generator,
) -> int:
    lo, hi = VOICE_RANGES[3]
    if is_pedal:
        return nearest_pitch(key.root, prev or 48)

    ct = chord.tones_in_range(lo, hi)
    sc = key.scale_pitches_in_range(lo, hi)
    candidates = ct if is_strong else sorted(set(ct + sc))
    if not candidates:
        candidates = list(range(lo, hi + 1))

    root_pc = chord.root_pc
    fifth_pc = (chord.root_pc + 7) % 12

    best, best_s = candidates[len(candidates) // 2], -1e9
    for c in candidates:
        s = 0.0
        if c % 12 == root_pc:
            s += 4.0 if is_strong else 2.0
        elif c % 12 == fifth_pc:
            s += 1.5

        if prev is not None and c == prev:
            s -= 8.0
        if prev_prev is not None and prev is not None and c == prev == prev_prev:
            s -= 15.0

        if prev is not None:
            dist = abs(c - prev)
            if dist == 1:
                s += 3.5
            elif dist == 2:
                s += 3.0
            elif dist == 3:
                s += 1.0
            elif dist > 7:
                s -= dist * 0.5

        if prev is not None:
            if (direction > 0 and c > prev) or (direction < 0 and c < prev):
                s += 1.5

        s -= abs(c - (lo + hi) // 2) * 0.05

        if s > best_s:
            best_s = s
            best = c

    if prev is not None and best == prev:
        alts = [c for c in candidates if c != prev]
        if alts:
            best = min(alts, key=lambda c: abs(c - prev))

    return max(lo, min(hi, best))


# ---------------------------------------------------------------------------
# Skeleton: upper voice
# ---------------------------------------------------------------------------

def _pick_upper(
    voice: int, target: int | None, chord: Chord, key: Key,
    prev: int | None, prev_prev: int | None,
    assigned: dict[int, int], prev_all: dict[int, int],
    is_strong: bool, rng: np.random.Generator,
) -> int:
    lo, hi = VOICE_RANGES[voice]
    ct = chord.tones_in_range(lo, hi)
    sc = key.scale_pitches_in_range(lo, hi)
    candidates = ct if is_strong else sorted(set(ct + sc))
    if not candidates:
        candidates = list(range(lo, hi + 1))

    used_pcs = {p % 12 for p in assigned.values()}
    chord_pcs = set(chord.tone_pcs())
    missing_pcs = chord_pcs - used_pcs
    third_pc = chord.tone_pcs()[1]

    scored: list[tuple[int, float]] = []

    for c in candidates:
        ok = True
        for ov, op in assigned.items():
            if voice < ov and c < op:
                ok = False; break
            if voice > ov and c > op:
                ok = False; break
        if not ok:
            continue

        par_ok = True
        for ov, op in assigned.items():
            pv, po = prev_all.get(voice), prev_all.get(ov)
            if pv is not None and po is not None:
                if _parallel_perfect(pv, c, po, op):
                    par_ok = False; break
        if not par_ok:
            continue

        s = 0.0

        # Consonance (ALL beats)
        for ov, op in assigned.items():
            involves_bass = (voice == 3 or ov == 3)
            iv = abs(c - op) % 12
            cons = CONSONANCES if involves_bass else CONSONANCES_UPPER
            if iv not in cons:
                s -= 100.0 if is_strong else 6.0

        # Anti-repetition
        if prev is not None and c == prev:
            s -= 8.0
        if prev_prev is not None and prev is not None and c == prev == prev_prev:
            s -= 15.0

        # Stepwise motion
        if prev is not None:
            dist = abs(c - prev)
            if dist == 1:
                s += 4.0
            elif dist == 2:
                s += 3.5
            elif dist == 3:
                s += 1.5
            elif dist == 4:
                s += 0.8
            elif dist > 7:
                s -= dist * 0.5

        # Target
        if target is not None:
            s -= abs(c - target) * 0.7

        # Chord completion
        if c % 12 in missing_pcs:
            s += 2.0
        if c % 12 == third_pc and third_pc not in used_pcs:
            s += 2.5

        # Imperfect consonance
        for ov, op in assigned.items():
            iv = abs(c - op) % 12
            if iv in IMPERFECT_CONSONANCES:
                s += 1.5

        # Spacing
        for ov, op in assigned.items():
            if abs(voice - ov) == 1 and abs(c - op) > 12:
                s -= 2.5

        # Contrary motion
        if prev is not None:
            for ov, op in assigned.items():
                if ov in prev_all:
                    my_d = c - prev
                    their_d = op - prev_all[ov]
                    if my_d != 0 and their_d != 0:
                        if my_d * their_d < 0:
                            s += 3.5
                        elif my_d * their_d > 0:
                            s -= 1.0

        scored.append((c, s))

    if not scored:
        return target if target and lo <= target <= hi else (lo + hi) // 2

    scored.sort(key=lambda x: x[1], reverse=True)
    best_pitch = scored[0][0]

    if prev is not None and best_pitch == prev and len(scored) > 1:
        for c, sc in scored[1:]:
            if c != prev:
                best_pitch = c
                break

    return best_pitch


# ---------------------------------------------------------------------------
# Skeleton generation
# ---------------------------------------------------------------------------

def _generate_skeleton(
    key: Key, plan: HarmonicPlan, motif: Motif,
    num_beats: int, texture: list[list[int]],
    beats_per_measure: int,
    rng: np.random.Generator,
) -> dict[int, list[_Skel]]:
    skeletons: dict[int, list[_Skel]] = {v: [] for v in range(NUM_VOICES)}
    prev: dict[int, int] = {}
    prev_prev: dict[int, int] = {}
    directions: dict[int, int] = {}
    dir_timers: dict[int, int] = {}
    entered: set[int] = set()
    entry_remaining: dict[int, int] = {}
    entry_motif_idx: dict[int, int] = {}
    entry_transpose: dict[int, int] = {}
    motif_idx = 0

    for beat in range(num_beats):
        tick = beat * QUARTER
        # Fix is_strong for different time signatures
        if beats_per_measure == 3:
            is_strong = (beat % beats_per_measure) == 0
        else:  # 4/4
            is_strong = (beat % beats_per_measure) in (0, 2)
        chord = plan.chord_at_tick(tick)
        is_pedal = plan.is_pedal_at_tick(tick)
        active = texture[beat] if beat < len(texture) else list(range(NUM_VOICES))

        for v in active:
            if v not in directions:
                directions[v] = 1 if v % 2 == 0 else -1
                dir_timers[v] = int(rng.integers(3, 6))
            if v not in entered:
                entered.add(v)
                entry_remaining[v] = min(motif.length, 6)
                entry_motif_idx[v] = 0
                entry_transpose[v] = -7 if v in (1, 3) else 0

        # Range-bounce
        for v in active:
            if v in prev:
                lo, hi = VOICE_RANGES[v]
                if prev[v] >= hi - 3:
                    directions[v] = -1
                elif prev[v] <= lo + 3:
                    directions[v] = 1

        for v in active:
            dir_timers[v] -= 1
            if dir_timers[v] <= 0:
                directions[v] *= -1
                dir_timers[v] = int(rng.integers(2, 5))

        pitches: dict[int, int] = {}

        if 3 in active:
            pitches[3] = _pick_bass(
                key, chord, prev.get(3), prev_prev.get(3),
                is_pedal, directions.get(3, -1), is_strong, rng)

        for v in [0, 2, 1]:
            if v not in active:
                continue
            if entry_remaining.get(v, 0) > 0:
                mi = entry_motif_idx[v]
                oct = {0: 5, 1: 4, 2: 3}[v]
                target = key.pitch_on_degree(
                    motif.degrees[mi % motif.length], oct,
                ) + entry_transpose[v]
                entry_motif_idx[v] += 1
                entry_remaining[v] -= 1
            elif v == 0:
                target = key.pitch_on_degree(
                    motif.degrees[motif_idx % motif.length], 5)
                motif_idx += 1
            else:
                if v in prev:
                    target = prev[v] + directions[v] * 2
                else:
                    lo, hi = VOICE_RANGES[v]
                    target = (lo + hi) // 2

            pitches[v] = _pick_upper(
                v, target, chord, key,
                prev.get(v), prev_prev.get(v),
                pitches, prev, is_strong, rng)

        for v in active:
            skeletons[v].append(_Skel(
                tick=tick, beat=beat, pitch=pitches.get(v, 60)))

        prev_prev = dict(prev)
        prev = dict(pitches)

    return skeletons


# ---------------------------------------------------------------------------
# Cadence + Suspensions
# ---------------------------------------------------------------------------

def _force_cadence(skeletons, key, active_voices):
    for v in active_voices:
        sk = skeletons[v]
        if len(sk) < 2:
            continue
        lo, hi = VOICE_RANGES[v]
        if v == 3:
            dom_p = nearest_pitch(key.dominant_pitch_class(),
                                  sk[-3].pitch if len(sk) >= 3 else 48)
            dom_p = max(lo, min(hi, dom_p))
            ton_p = nearest_pitch(key.root, dom_p - 5)
            sk[-2].pitch = max(lo, min(hi, dom_p))
            sk[-1].pitch = max(lo, min(hi, ton_p))
        elif v == 0:
            prev_p = sk[-3].pitch if len(sk) >= 3 else 72
            lt = max(lo, min(hi, nearest_pitch(key.leading_tone(), prev_p)))
            ton = lt + 1
            if ton > hi:
                ton = lt - 11
            sk[-2].pitch = lt
            sk[-1].pitch = max(lo, min(hi, ton))
        else:
            dom_ch = Chord(key.dominant_pitch_class(), ChordQuality.MAJOR)
            ton_q = ChordQuality.MINOR if key.mode == Mode.MINOR else ChordQuality.MAJOR
            ton_ch = Chord(key.root, ton_q)
            for idx, ch in [(-2, dom_ch), (-1, ton_ch)]:
                tones = ch.tones_in_range(lo, hi)
                pv = sk[idx - 1].pitch if abs(idx) < len(sk) else (lo + hi) // 2
                if tones:
                    sk[idx].pitch = min(tones, key=lambda t: abs(t - pv))


def _add_suspensions(skeletons, key, plan, active_voices,
                     beats_per_measure, rng):
    scale = key.scale_pitches_in_range(30, 90)
    bass_by_beat = {sk.beat: sk for sk in skeletons.get(3, [])}
    for v in active_voices:
        if v == 3:
            continue
        sk = skeletons[v]
        for i in range(1, len(sk) - 1):
            # Strong beat check using beats_per_measure
            beat_in_measure = sk[i].beat % beats_per_measure
            if beats_per_measure == 3:
                is_strong_beat = beat_in_measure == 0
            else:
                is_strong_beat = beat_in_measure in (0, 2)
            if not is_strong_beat:
                continue
            prev_p = sk[i - 1].pitch
            bsk = bass_by_beat.get(sk[i].beat)
            if bsk is None:
                continue
            held_iv = abs(prev_p - bsk.pitch) % 12
            if held_iv in CONSONANCES:
                continue
            resolve = _scale_step(prev_p, -1, scale)
            if abs(resolve - bsk.pitch) % 12 not in CONSONANCES:
                continue
            if rng.random() < 0.22:
                sk[i] = _Skel(tick=sk[i].tick, beat=sk[i].beat,
                              pitch=prev_p, is_suspension=True,
                              resolution=resolve)


# ---------------------------------------------------------------------------
# Elaboration patterns  - LEAD (20 patterns, approach-target)
# ---------------------------------------------------------------------------

def _elaborate_lead(
    start: int, target: int, chord: Chord, key: Key,
    scale: list[int], rng: np.random.Generator, last_pat: int,
    density: float,
) -> tuple[list[tuple[int, int]], int]:
    """Lead: 4 sixteenths (or 2 eighths for low density).
    Returns (notes, pattern_id) for pattern memory."""
    approach = _nearest_in(scale, target) if scale else target

    # Low density → lead uses eighths (simpler)
    if density < 0.3:
        d = 1 if target >= start else -1
        step = _scale_step(start, d, scale)
        if step == start:
            step = _scale_step(start, -d, scale)
        return [(start, EIGHTH), (step, EIGHTH)], -1

    # Pick pattern avoiding last_pat
    pat = int(rng.integers(0, 20))
    if pat == last_pat:
        pat = (pat + 1) % 20

    if pat == 0:
        # Scale run toward target
        p = _scale_path(start, approach, scale, 4)
        return [(x, SIXTEENTH) for x in p], 0
    elif pat == 1:
        # Chord arpeggio ending near target
        tones = chord.tones_in_range(
            min(start, approach) - 3, max(start, approach) + 7)
        p = _arpeggio(start, tones, 3) + [approach]
        return [(x, SIXTEENTH) for x in p], 1
    elif pat == 2:
        # Two eighths: chord step toward target
        step = _chord_step(start, 1 if target > start else -1, chord, scale)
        return [(start, EIGHTH), (step, EIGHTH)], 2
    elif pat == 3:
        # Neighbor resolving toward target
        up = _scale_step(start, 1, scale)
        dn = _scale_step(start, -1, scale)
        return [(start, SIXTEENTH), (up, SIXTEENTH),
                (dn, SIXTEENTH), (approach, SIXTEENTH)], 3
    elif pat == 4:
        # Dotted eighth + sixteenth approach
        return [(start, EIGHTH + SIXTEENTH), (approach, SIXTEENTH)], 4
    elif pat == 5:
        # Ascending scale ending at approach
        s1 = _scale_step(start, 1, scale)
        s2 = _scale_step(s1, 1, scale)
        return [(start, SIXTEENTH), (s1, SIXTEENTH),
                (s2, SIXTEENTH), (approach, SIXTEENTH)], 5
    elif pat == 6:
        # Descending scale ending at approach
        s1 = _scale_step(start, -1, scale)
        s2 = _scale_step(s1, -1, scale)
        return [(start, SIXTEENTH), (s1, SIXTEENTH),
                (s2, SIXTEENTH), (approach, SIXTEENTH)], 6
    elif pat == 7:
        # Chord arpeggio up then approach
        ct = sorted(chord.tones_in_range(start - 2, start + 12))
        if len(ct) >= 2:
            idx = min(range(len(ct)), key=lambda i: abs(ct[i] - start))
            a = ct[min(idx + 1, len(ct) - 1)]
            b = ct[min(idx + 2, len(ct) - 1)] if len(ct) > idx + 2 else a
            return [(start, SIXTEENTH), (a, SIXTEENTH),
                    (b, SIXTEENTH), (approach, SIXTEENTH)], 7
        return [(x, SIXTEENTH) for x in _scale_path(start, approach, scale, 4)], 7
    elif pat == 8:
        # Cambiata: step down, skip down, resolve up to approach
        dn1 = _scale_step(start, -1, scale)
        dn2 = _scale_step(dn1, -1, scale)
        return [(start, SIXTEENTH), (dn1, SIXTEENTH),
                (dn2, SIXTEENTH), (approach, SIXTEENTH)], 8
    elif pat == 9:
        # Turn figure ending at approach
        up = _scale_step(start, 1, scale)
        dn = _scale_step(start, -1, scale)
        return [(up, SIXTEENTH), (start, SIXTEENTH),
                (dn, SIXTEENTH), (approach, SIXTEENTH)], 9
    elif pat == 10:
        # Double neighbor: chromatic approach
        above = _scale_step(start, 1, scale)
        below = _scale_step(start, -1, scale)
        return [(above, SIXTEENTH), (below, SIXTEENTH),
                (start, SIXTEENTH), (approach, SIXTEENTH)], 10
    elif pat == 11:
        # Skip-step: leap then stepwise fill to approach
        leap = _chord_step(start, 1 if approach > start else -1, chord, scale)
        fill = _scale_step(leap, -1 if leap > approach else 1, scale)
        return [(start, SIXTEENTH), (leap, SIXTEENTH),
                (fill, SIXTEENTH), (approach, SIXTEENTH)], 11
    elif pat == 12:
        # Mordent: main-upper-main-approach
        up = _scale_step(start, 1, scale)
        return [(start, SIXTEENTH), (up, SIXTEENTH),
                (start, SIXTEENTH), (approach, SIXTEENTH)], 12
    elif pat == 13:
        # Inverted mordent: main-lower-main-approach
        dn = _scale_step(start, -1, scale)
        return [(start, SIXTEENTH), (dn, SIXTEENTH),
                (start, SIXTEENTH), (approach, SIXTEENTH)], 13
    elif pat == 14:
        # Escape tone: step up, leap down to approach
        up = _scale_step(start, 1, scale)
        return [(start, SIXTEENTH), (up, SIXTEENTH),
                (approach, SIXTEENTH), (approach, SIXTEENTH)], 14
    elif pat == 15:
        # Gruppetto: upper-main-lower-approach
        up = _scale_step(start, 1, scale)
        dn = _scale_step(start, -1, scale)
        return [(up, SIXTEENTH), (start, SIXTEENTH),
                (dn, SIXTEENTH), (approach, SIXTEENTH)], 15
    elif pat == 16:
        # Pedal oscillation: main-approach-main-approach
        return [(start, SIXTEENTH), (approach, SIXTEENTH),
                (start, SIXTEENTH), (approach, SIXTEENTH)], 16
    elif pat == 17:
        # Thirds ascending: start, +3rd, +3rd, approach
        s1 = _chord_step(start, 1, chord, scale)
        s2 = _chord_step(s1, 1, chord, scale)
        return [(start, SIXTEENTH), (s1, SIXTEENTH),
                (s2, SIXTEENTH), (approach, SIXTEENTH)], 17
    elif pat == 18:
        # Thirds descending: start, -3rd, -3rd, approach
        s1 = _chord_step(start, -1, chord, scale)
        s2 = _chord_step(s1, -1, chord, scale)
        return [(start, SIXTEENTH), (s1, SIXTEENTH),
                (s2, SIXTEENTH), (approach, SIXTEENTH)], 18
    else:
        # Leap-fill: leap then stepwise fill back to approach
        d = 1 if approach > start else -1
        leap = _chord_step(start, d, chord, scale)
        leap2 = _chord_step(leap, d, chord, scale)
        fill = _scale_step(leap2, -d, scale)
        return [(start, SIXTEENTH), (leap, SIXTEENTH),
                (leap2, SIXTEENTH), (approach, SIXTEENTH)], 19


# ---------------------------------------------------------------------------
# Extended run (2-beat virtuosic passage = 8 sixteenths)  - 10 patterns
# ---------------------------------------------------------------------------

def _elaborate_extended_run(
    start: int, target: int, chord: Chord, key: Key,
    scale: list[int], rng: np.random.Generator,
) -> list[tuple[int, int]]:
    """8 sixteenths spanning 2 beats  - virtuosic run."""
    pat = int(rng.integers(0, 10))

    if pat == 0:
        # Pure scale run
        return [(p, SIXTEENTH) for p in _scale_path(start, target, scale, 8)]
    elif pat == 1:
        # Arpeggio sweep
        tones = chord.tones_in_range(
            min(start, target) - 5, max(start, target) + 7)
        return [(p, SIXTEENTH) for p in _arpeggio(start, tones, 8)]
    elif pat == 2:
        # Scale up 4, arpeggio down 4
        mid = start + (target - start) // 2
        up = _scale_path(start, mid, scale, 4)
        tones = chord.tones_in_range(mid - 7, target + 3)
        dn = _arpeggio(mid, tones, 4)
        combined = up + dn
        return [(p, SIXTEENTH) for p in combined[:8]]
    elif pat == 3:
        # Zigzag: scale up, skip down, scale up, approach
        path = [start]
        cur = start
        for i in range(7):
            if i % 3 == 2:
                cur = _chord_step(cur, -1, chord, scale)
            else:
                d = 1 if target > cur else -1
                cur = _scale_step(cur, d, scale)
            path.append(cur)
        return [(p, SIXTEENTH) for p in path[:8]]
    elif pat == 4:
        # Neighbor oscillation: alternating neighbor tones
        path = [start]
        cur = start
        for i in range(7):
            if i % 2 == 0:
                cur = _scale_step(cur, 1, scale)
            else:
                cur = _scale_step(cur, -1, scale)
                cur = _scale_step(cur, 1 if target > cur else -1, scale)
            path.append(cur)
        return [(p, SIXTEENTH) for p in path[:8]]
    elif pat == 5:
        # Thirds: ascending/descending in thirds
        path = [start]
        cur = start
        d = 1 if target > start else -1
        for _ in range(7):
            cur = _chord_step(cur, d, chord, scale)
            path.append(cur)
        return [(p, SIXTEENTH) for p in path[:8]]
    elif pat == 6:
        # Motif repeat: 4-note pattern repeated with transposition
        s1 = _scale_step(start, 1, scale)
        s2 = _scale_step(s1, 1, scale)
        s3 = _scale_step(s2, -1, scale)
        offset = s2 - start
        return [(start, SIXTEENTH), (s1, SIXTEENTH),
                (s2, SIXTEENTH), (s3, SIXTEENTH),
                (start + offset, SIXTEENTH), (s1 + offset, SIXTEENTH),
                (s2 + offset, SIXTEENTH), (_nearest_in(scale, target), SIXTEENTH)]
    elif pat == 7:
        # Peak-valley: ascend to peak, descend to valley, end at target
        path = _scale_path(start, start + 7, scale, 4)
        path += _scale_path(path[-1], target, scale, 4)
        return [(p, SIXTEENTH) for p in path[:8]]
    elif pat == 8:
        # Double arpeggio: two different chord arpeggios
        tones = chord.tones_in_range(start - 5, start + 12)
        first = _arpeggio(start, tones, 4)
        tones2 = chord.tones_in_range(first[-1] - 5, target + 5)
        second = _arpeggio(first[-1], tones2, 4)
        combined = first + second
        return [(p, SIXTEENTH) for p in combined[:8]]
    else:
        # Direction change: ascend 4, descend 4 toward target
        up = _scale_path(start, start + 5, scale, 4)
        dn = _scale_path(up[-1], target, scale, 4)
        combined = up + dn
        return [(p, SIXTEENTH) for p in combined[:8]]


# ---------------------------------------------------------------------------
# Elaboration  - ACTIVE (14 patterns, eighths)
# ---------------------------------------------------------------------------

def _elaborate_active(
    start: int, target: int, chord: Chord, key: Key,
    scale: list[int], rng: np.random.Generator, last_pat: int,
) -> tuple[list[tuple[int, int]], int]:
    """Active: two eighths. Off-beat prefers chord tones."""
    ct_diff = sorted(set(
        t for t in chord.tones_in_range(start - 7, start + 7) if t != start))
    d = 1 if target >= start else -1

    pat = int(rng.integers(0, 14))
    if pat == last_pat:
        pat = (pat + 1) % 14

    if pat == 0 and ct_diff:
        directed = [t for t in ct_diff if (t - start) * d > 0]
        pool = directed or ct_diff
        second = min(pool, key=lambda t: abs(t - start))
    elif pat == 1:
        above = [t for t in ct_diff if t > start]
        second = above[0] if above else _chord_step(start, 1, chord, scale)
    elif pat == 2:
        below = [t for t in ct_diff if t < start]
        second = below[-1] if below else _chord_step(start, -1, chord, scale)
    elif pat == 3:
        second = _scale_step(start, d, scale)
    elif pat == 4:
        if target != start and chord.contains_pc(target % 12) and abs(target - start) <= 7:
            second = target
        else:
            second = _chord_step(start, d, chord, scale)
    elif pat == 5 and ct_diff:
        second = max(ct_diff, key=lambda t: abs(t - start))
        if abs(second - start) > 9:
            second = min(ct_diff, key=lambda t: abs(t - start))
    elif pat == 6:
        # Scale step away from target (creates tension)
        second = _scale_step(start, -d, scale)
    elif pat == 7:
        second = _chord_step(start, d, chord, scale)
    elif pat == 8:
        # Third up
        s1 = _chord_step(start, 1, chord, scale)
        second = s1
    elif pat == 9:
        # Third down
        s1 = _chord_step(start, -1, chord, scale)
        second = s1
    elif pat == 10:
        # Neighbor return up: up then back
        up = _scale_step(start, 1, scale)
        second = up
    elif pat == 11:
        # Neighbor return down
        dn = _scale_step(start, -1, scale)
        second = dn
    elif pat == 12:
        # Anticipation: jump to target early
        second = _nearest_in(scale, target) if abs(target - start) <= 7 else _scale_step(start, d, scale)
    else:
        # Wide chord leap (up to an octave)
        ct_wide = sorted(set(
            t for t in chord.tones_in_range(start - 12, start + 12) if t != start))
        if ct_wide:
            second = ct_wide[int(rng.integers(0, len(ct_wide)))]
        else:
            second = _chord_step(start, d, chord, scale)

    # Guarantee different note
    if second == start:
        second = _scale_step(start, d, scale)
    if second == start:
        second = _scale_step(start, -d, scale)

    return [(start, EIGHTH), (second, EIGHTH)], pat


# ---------------------------------------------------------------------------
# Elaboration  - SUPPORT (8 patterns, always moves)
# ---------------------------------------------------------------------------

def _elaborate_support(
    start: int, target: int, chord: Chord, scale: list[int],
    rng: np.random.Generator,
) -> list[tuple[int, int]]:
    """Support: always 2+ notes per beat."""
    d = 1 if target > start else -1
    second = _chord_step(start, d, chord, scale)
    if second == start:
        second = _scale_step(start, -d, scale)

    pat = int(rng.integers(0, 8))
    if pat == 0:
        return [(start, EIGHTH + SIXTEENTH), (second, SIXTEENTH)]
    elif pat == 1:
        return [(start, EIGHTH), (second, EIGHTH)]
    elif pat == 2:
        s1 = _scale_step(start, d, scale)
        return [(start, EIGHTH), (s1, SIXTEENTH), (second, SIXTEENTH)]
    elif pat == 3:
        # Chord tone + passing tone approaching next
        ct = _chord_step(start, -d, chord, scale)
        if ct == start:
            ct = second
        return [(start, EIGHTH), (ct, EIGHTH)]
    elif pat == 4:
        # Held quarter (for variety / breathing room)
        return [(start, QUARTER)]
    elif pat == 5:
        # 2 sixteenths + eighth
        s1 = _scale_step(start, d, scale)
        return [(start, SIXTEENTH), (s1, SIXTEENTH), (second, EIGHTH)]
    elif pat == 6:
        # Opposite direction: step away then back
        opp = _scale_step(start, -d, scale)
        return [(start, EIGHTH), (opp, EIGHTH)]
    else:
        # Anticipation: short note then held target
        return [(start, SIXTEENTH), (second, EIGHTH + SIXTEENTH)]


# ---------------------------------------------------------------------------
# Master elaboration with extended runs + pattern memory + density
# ---------------------------------------------------------------------------

def _elaborate_all(
    skeletons: dict[int, list[_Skel]],
    key: Key, plan: HarmonicPlan,
    texture: list[list[int]],
    beats_per_measure: int,
    density: float,
    rng: np.random.Generator,
) -> list[Note]:
    notes: list[Note] = []

    skel_by_beat: dict[int, dict[int, _Skel]] = {}
    for v, sks in skeletons.items():
        skel_by_beat[v] = {sk.beat: sk for sk in sks}

    if not any(skel_by_beat.values()):
        return notes

    max_beat = max(
        (sk.beat for sks in skeletons.values() for sk in sks), default=0) + 1

    # Shuffled lead cycle (not fixed [0,2,1,3])
    lead_cycle = [0, 1, 2, 3]
    rng.shuffle(lead_cycle)
    cycle_idx = 0
    lead_voice = lead_cycle[0]
    lead_timer = int(rng.integers(2, 4))

    # Pattern memory per voice
    last_lead_pat: dict[int, int] = {v: -1 for v in range(NUM_VOICES)}
    last_active_pat: dict[int, int] = {v: -1 for v in range(NUM_VOICES)}

    # Extended run tracking
    skip_lead: dict[int, bool] = {v: False for v in range(NUM_VOICES)}

    # Extended run chance based on density
    extended_chance = 0.10 + density * 0.25  # 0.10 at density=0, 0.35 at density=1

    for beat in range(max_beat):
        active = texture[beat] if beat < len(texture) else list(range(NUM_VOICES))
        tick = beat * QUARTER
        chord = plan.chord_at_tick(tick)

        # Ensure lead is active
        if lead_voice not in active and active:
            for ci in range(len(lead_cycle)):
                c = lead_cycle[(cycle_idx + ci) % len(lead_cycle)]
                if c in active:
                    lead_voice = c
                    break

        # Support rotates
        support_cands = [v for v in active if v != lead_voice]
        support_voice = support_cands[beat % len(support_cands)] if support_cands else -1

        for v in active:
            if v not in skel_by_beat or beat not in skel_by_beat[v]:
                continue

            # Skip if this voice had an extended run last beat
            if skip_lead.get(v, False):
                skip_lead[v] = False
                continue

            sk = skel_by_beat[v][beat]
            nxt = skel_by_beat[v].get(beat + 1)
            nxt2 = skel_by_beat[v].get(beat + 2)
            nxt_pitch = nxt.pitch if nxt else sk.pitch
            lo, hi = VOICE_RANGES[v]
            scale = key.scale_pitches_in_range(lo - 3, hi + 3)

            if sk.is_suspension:
                notes.append(Note(sk.pitch, tick, EIGHTH, 82, v))
                res = sk.resolution or sk.pitch
                notes.append(Note(res, tick + EIGHTH, EIGHTH, 72, v))

            elif v == lead_voice:
                # Try extended run (2-beat, 8 sixteenths)
                if (nxt and nxt2 and not nxt.is_suspension
                        and rng.random() < extended_chance):
                    far_target = nxt2.pitch if nxt2 else nxt_pitch
                    elab = _elaborate_extended_run(
                        sk.pitch, far_target, chord, key, scale, rng)
                    t = tick
                    for p, d in elab:
                        notes.append(Note(max(lo, min(hi, p)), t, d, 80, v))
                        t += d
                    skip_lead[v] = True
                    last_lead_pat[v] = -1
                else:
                    elab, pid = _elaborate_lead(
                        sk.pitch, nxt_pitch, chord, key, scale, rng,
                        last_lead_pat.get(v, -1), density)
                    t = tick
                    for p, d in elab:
                        notes.append(Note(max(lo, min(hi, p)), t, d, 78, v))
                        t += d
                    last_lead_pat[v] = pid

            elif v == support_voice:
                elab = _elaborate_support(
                    sk.pitch, nxt_pitch, chord, scale, rng)
                t = tick
                for p, d in elab:
                    notes.append(Note(max(lo, min(hi, p)), t, d, 74, v))
                    t += d

            else:
                elab, pid = _elaborate_active(
                    sk.pitch, nxt_pitch, chord, key, scale, rng,
                    last_active_pat.get(v, -1))
                t = tick
                for p, d in elab:
                    notes.append(Note(max(lo, min(hi, p)), t, d, 76, v))
                    t += d
                last_active_pat[v] = pid

        # Rotate lead
        lead_timer -= 1
        if lead_timer <= 0:
            cycle_idx += 1
            for ci in range(NUM_VOICES):
                cand = lead_cycle[(cycle_idx + ci) % len(lead_cycle)]
                if cand in active:
                    lead_voice = cand
                    cycle_idx += ci
                    break
            lead_timer = int(rng.integers(2, 4))

    return notes


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_four_voices(
    key: Key, plan: HarmonicPlan, motif: Motif,
    measures: int, texture: list[list[int]],
    beats_per_measure: int,
    density: float,
    rng: np.random.Generator,
) -> list[Note]:
    num_beats = measures * beats_per_measure
    while len(texture) < num_beats:
        texture.append(texture[-1] if texture else [0])

    all_active = sorted(set(v for t in texture for v in t))
    skeletons = _generate_skeleton(
        key, plan, motif, num_beats, texture, beats_per_measure, rng)
    _force_cadence(skeletons, key, all_active)
    _add_suspensions(skeletons, key, plan, all_active, beats_per_measure, rng)
    return _elaborate_all(
        skeletons, key, plan, texture, beats_per_measure, density, rng)
