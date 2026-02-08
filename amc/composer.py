"""Orchestrator: config → list of Notes (4-voice SATB).

Pipeline
────────
1. Plan form (multi-type, variable time sig) with texture arcs
2. Generate motif (subject)
3. Per section:
   a. Generate harmonic plan (variable harmonic rhythm)
   b. Evolve motif fractally per phrase (variable phrase length)
   c. Apply development technique for B/C sections
   d. Generate 4 voices via counterpoint engine (density-aware)
4. Apply dynamic arc (velocity shaping, time-sig aware)
"""

from __future__ import annotations

import numpy as np

from .config import CompositionConfig
from .counterpoint import generate_four_voices
from .form import plan_form, FormPlan
from .harmony import generate_harmonic_plan, HarmonicPlan, HarmonicEvent
from .motif import (
    Motif, generate_motif, evolve_motif,
    invert, retrograde, sequence,
)
from .postprocess import verify_and_correct
from .seed import SeedManager
from .theory import Key, Note, Chord, QUARTER


# ---------------------------------------------------------------------------
# Development helper
# ---------------------------------------------------------------------------

def _apply_development(motif: Motif, dtype: str, rng: np.random.Generator) -> Motif:
    if dtype == "invert":
        return invert(motif)
    elif dtype == "retrograde":
        return retrograde(motif)
    elif dtype == "sequence":
        return sequence(motif, int(rng.choice([-2, -1, 1, 2])))
    return motif


# ---------------------------------------------------------------------------
# Dynamic arc (time-sig aware)
# ---------------------------------------------------------------------------

def _apply_dynamics(notes: list[Note], form: FormPlan,
                    rng: np.random.Generator) -> None:
    """Shape velocity across the piece: pp → mf → ff → mp → pp."""
    total = form.total_ticks()
    if total == 0:
        return

    tpm = form.ticks_per_measure
    bpm = form.beats_per_measure

    for note in notes:
        # Global position [0, 1]
        pos = note.start_tick / total

        # Arch: peaks around 65% of the piece
        intensity = 1.0 - 2.0 * abs(pos - 0.65)
        intensity = max(0.0, min(1.0, intensity))

        base_vel = 55 + int(intensity * 35)  # 55–90

        # Beat accent (time-sig aware)
        beat_in_measure = (note.start_tick % tpm) // QUARTER
        if beat_in_measure == 0:
            base_vel += 6  # downbeat always strongest
        elif bpm == 4 and beat_in_measure == 2:
            base_vel += 4  # secondary accent in 4/4
        elif (note.start_tick % QUARTER) == 0:
            base_vel += 2

        # Outer voices slightly louder
        if note.voice in (0, 3):
            base_vel += 4

        # Human variation
        variation = int(rng.integers(-5, 6))
        note.velocity = max(40, min(120, base_vel + variation))


# ---------------------------------------------------------------------------
# Phrase length selection
# ---------------------------------------------------------------------------

def _pick_phrase_length(
    remaining_measures: int, rng: np.random.Generator,
) -> int:
    """Pick a phrase length of 2, 3, or 4 measures."""
    if remaining_measures <= 2:
        return remaining_measures
    if remaining_measures <= 4:
        return min(remaining_measures, int(rng.choice([2, 3])))
    return int(rng.choice([2, 2, 3, 4]))


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def compose(config: CompositionConfig) -> tuple[list[Note], FormPlan]:
    sm = SeedManager(config.seed)

    # 1. Form (with optional overrides from CLI)
    form = plan_form(
        config.key, config.duration_seconds, sm.rng("form"),
        override_time_sig=config.time_sig,
        override_character=config.character,
        override_tempo=config.tempo,
    )

    # 2. Motif
    original_motif = generate_motif(config.key, sm.rng("motif"))

    all_notes: list[Note] = []
    global_chord_timeline: list[tuple[int, Chord]] = []
    tick_offset = 0

    cp_rng = sm.rng("counterpoint")
    harm_rng = sm.rng("harmony")
    dyn_rng = sm.rng("dynamics")
    ev_rng = sm.rng("evolution")
    phrase_rng = sm.rng("phrase")

    beats_per_measure = form.beats_per_measure

    for section in form.sections:
        section_ticks = section.measures * form.ticks_per_measure

        # 3a. Harmonic plan (with variable harmonic rhythm)
        harm_plan = generate_harmonic_plan(
            section.key, section.measures, harm_rng,
            pedal_last=section.pedal_last,
            use_secondary_dom=True,
            chords_per_measure=section.harmonic_rhythm,
            beats_per_measure=beats_per_measure,
        )

        # Collect global chord timeline for postprocessor
        for ev in harm_plan.events:
            global_chord_timeline.append((tick_offset + ev.tick, ev.chord))

        # 3b. Fractal motif evolution per phrase (variable length)
        base_motif = original_motif

        # Build phrase boundaries with variable lengths
        phrase_boundaries: list[int] = []  # start measures of each phrase
        m = 0
        while m < section.measures:
            phrase_boundaries.append(m)
            plen = _pick_phrase_length(section.measures - m, phrase_rng)
            m += plen

        num_phrases = len(phrase_boundaries)
        phrase_motifs: list[Motif] = []
        mot = base_motif
        for _ in range(num_phrases):
            phrase_motifs.append(mot)
            mot = evolve_motif(mot, ev_rng, strength=section.evolution_strength)

        # 3c. Apply section development type
        if section.develop_type != "original":
            phrase_motifs = [
                _apply_development(pm, section.develop_type, cp_rng)
                for pm in phrase_motifs
            ]

        # 3d. Generate voices phrase-by-phrase
        for p_idx in range(num_phrases):
            p_start_measure = phrase_boundaries[p_idx]
            if p_idx + 1 < num_phrases:
                p_measures = phrase_boundaries[p_idx + 1] - p_start_measure
            else:
                p_measures = section.measures - p_start_measure

            motif_p = phrase_motifs[min(p_idx, len(phrase_motifs) - 1)]

            # Sub-harmonic plan for this phrase
            p_start_tick = p_start_measure * form.ticks_per_measure
            p_end_tick = p_start_tick + p_measures * form.ticks_per_measure
            sub_events = [
                HarmonicEvent(
                    tick=ev.tick - p_start_tick,
                    chord=ev.chord,
                    degree=ev.degree,
                    is_pedal=ev.is_pedal,
                )
                for ev in harm_plan.events
                if p_start_tick <= ev.tick < p_end_tick
            ]
            if not sub_events:
                sub_events = [
                    HarmonicEvent(tick=0, chord=harm_plan.events[0].chord,
                                  degree=harm_plan.events[0].degree)
                ]
            sub_plan = HarmonicPlan(events=sub_events, key=section.key)

            # Texture for this phrase (using beats_per_measure, not hardcoded 4)
            beat_start = p_start_measure * beats_per_measure
            beat_end = beat_start + p_measures * beats_per_measure
            phrase_texture = section.texture[beat_start:beat_end]
            if not phrase_texture:
                phrase_texture = [[0, 1, 2, 3]]

            notes = generate_four_voices(
                section.key, sub_plan, motif_p,
                p_measures, list(phrase_texture),
                beats_per_measure, section.density, cp_rng,
            )

            # Offset to absolute ticks
            abs_start = tick_offset + p_start_tick
            for n in notes:
                n.start_tick += abs_start

            all_notes.extend(notes)

        tick_offset += section_ticks

    # 4. Post-production: multi-pass consonance correction
    all_notes = verify_and_correct(
        all_notes, global_chord_timeline, config.key, max_iterations=5)

    # 5. Dynamic arc
    _apply_dynamics(all_notes, form, dyn_rng)

    return all_notes, form
