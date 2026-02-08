"""Form planner.

Supports 4 form types (ABA, ABCA, ABA+coda, ABAB), two time signatures
(4/4 and 3/4), 5 texture strategies, 5 character types with density,
and variable harmonic rhythm per section.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .theory import Key, Mode, QUARTER


@dataclass
class SectionPlan:
    name: str
    key: Key
    measures: int
    develop_type: str            # "original" | "invert" | "retrograde" | "sequence"
    evolution_strength: float    # motif mutation rate
    pedal_last: int = 0          # measures of pedal point at section end
    texture: list[list[int]] = field(default_factory=list)  # per-beat active voices
    density: float = 0.5         # 0.0 (sparse) → 1.0 (virtuosic)
    character: str = "lyrical"   # contemplative|lyrical|playful|dramatic|virtuosic
    harmonic_rhythm: int = 2     # chords per measure: 1, 2, or 4


@dataclass
class FormPlan:
    tempo_bpm: int
    time_sig: tuple[int, int]
    sections: list[SectionPlan]
    form_type: str = "ABA"       # ABA | ABCA | ABA_coda | ABAB

    @property
    def beats_per_measure(self) -> int:
        return self.time_sig[0]

    @property
    def ticks_per_measure(self) -> int:
        return QUARTER * self.time_sig[0]

    def total_ticks(self) -> int:
        return sum(s.measures * self.ticks_per_measure for s in self.sections)

    def total_seconds(self) -> float:
        ticks = self.total_ticks()
        ticks_per_sec = (self.tempo_bpm * QUARTER) / 60.0
        return ticks / ticks_per_sec


# ---------------------------------------------------------------------------
# Character / density mapping
# ---------------------------------------------------------------------------

_CHARACTERS = [
    ("contemplative", 0.20),
    ("lyrical",       0.45),
    ("playful",       0.55),
    ("dramatic",      0.70),
    ("virtuosic",     0.90),
]


def _pick_character(rng: np.random.Generator) -> tuple[str, float]:
    idx = int(rng.integers(0, len(_CHARACTERS)))
    return _CHARACTERS[idx]


# ---------------------------------------------------------------------------
# Texture planning (supports both 4/4 and 3/4)
# ---------------------------------------------------------------------------

_TEXTURE_STRATEGIES = [
    "SAB_to_SATB",      # S+A+B → add T
    "STB_to_SATB",      # S+T+B → add A
    "duet_to_build",    # 2 voices → 3 → 4
    "full",             # all 4 from start
    "bass_solo_to_build",  # B solo → B+T → B+T+A → full
]


def _plan_texture(
    measures: int, section_name: str, beats_per_measure: int,
    strategy: str,
) -> list[list[int]]:
    """Build per-beat voice activation map using the given strategy."""
    total_beats = measures * beats_per_measure
    texture: list[list[int]] = []

    if section_name in ("A'", "A''"):
        # Recapitulation: always full
        return [[0, 1, 2, 3]] * total_beats

    if strategy == "SAB_to_SATB":
        entry = min(6, max(2, total_beats // 4))
        for beat in range(total_beats):
            if beat < entry:
                texture.append([0, 1, 3])
            else:
                texture.append([0, 1, 2, 3])

    elif strategy == "STB_to_SATB":
        entry = min(6, max(2, total_beats // 4))
        for beat in range(total_beats):
            if beat < entry:
                texture.append([0, 2, 3])
            else:
                texture.append([0, 1, 2, 3])

    elif strategy == "duet_to_build":
        phase1 = max(2, total_beats // 4)
        phase2 = max(phase1 + 2, total_beats // 2)
        for beat in range(total_beats):
            if beat < phase1:
                texture.append([0, 3])         # S + B duet
            elif beat < phase2:
                texture.append([0, 2, 3])      # add T
            else:
                texture.append([0, 1, 2, 3])

    elif strategy == "full":
        texture = [[0, 1, 2, 3]] * total_beats

    elif strategy == "bass_solo_to_build":
        p1 = max(2, total_beats // 5)
        p2 = max(p1 + 2, total_beats * 2 // 5)
        p3 = max(p2 + 2, total_beats * 3 // 5)
        for beat in range(total_beats):
            if beat < p1:
                texture.append([3])            # bass solo
            elif beat < p2:
                texture.append([2, 3])         # + tenor
            elif beat < p3:
                texture.append([1, 2, 3])      # + alto
            else:
                texture.append([0, 1, 2, 3])

    else:
        texture = [[0, 1, 2, 3]] * total_beats

    # Development sections: brief contrast (drop to 3 voices mid-section)
    if section_name == "B" and total_beats > 16:
        contrast_start = total_beats // 3
        contrast_end = min(contrast_start + 4, total_beats - 4)
        for beat in range(contrast_start, contrast_end):
            if beat < len(texture):
                texture[beat] = [0, 2, 3]  # drop alto briefly

    return texture


# ---------------------------------------------------------------------------
# Form planning - 4 types
# ---------------------------------------------------------------------------

def plan_form(
    key: Key, duration_seconds: int, rng: np.random.Generator,
    override_time_sig: tuple[int, int] | None = None,
    override_character: str | None = None,
    override_tempo: int | None = None,
) -> FormPlan:
    """Plan a multi-section form with variety in every dimension.

    Override parameters take precedence over seed-based random choices.
    Pass None to let the seed decide.
    """

    # --- Tempo (expanded range 56–144) ---
    if override_tempo is not None:
        tempo = override_tempo
        rng.integers(56, 145)  # consume RNG to keep determinism for other params
    else:
        tempo = int(rng.integers(56, 145))

    # --- Time signature ---
    if override_time_sig is not None:
        time_sig = override_time_sig
        rng.random()  # consume RNG
    else:
        time_sig = (3, 4) if rng.random() < 0.40 else (4, 4)
    beats_per_measure = time_sig[0]

    # --- Character ---
    if override_character is not None:
        char_map = {name: dens for name, dens in _CHARACTERS}
        character = override_character
        density = char_map[character]
        rng.integers(0, len(_CHARACTERS))  # consume RNG
    else:
        character, density = _pick_character(rng)

    # --- Harmonic rhythm (varies per section, base chosen here) ---
    base_hr = int(rng.choice([1, 2, 2, 2, 4]))  # 2 is most common

    # --- Calculate total measures ---
    ticks_per_measure = QUARTER * beats_per_measure
    ticks_per_sec = (tempo * QUARTER) / 60.0
    target_ticks = duration_seconds * ticks_per_sec
    total_measures = max(16, int(target_ticks / ticks_per_measure))

    # --- Form type ---
    r = rng.random()
    if r < 0.35:
        form_type = "ABA"
    elif r < 0.60:
        form_type = "ABCA"
    elif r < 0.80:
        form_type = "ABA_coda"
    else:
        form_type = "ABAB"

    # --- Texture strategy ---
    strat_idx = int(rng.integers(0, len(_TEXTURE_STRATEGIES)))
    strategy = _TEXTURE_STRATEGIES[strat_idx]

    # --- B section key ---
    b_key = key.dominant_key() if key.mode == Mode.MAJOR else key.mediant_key()
    b_develop = str(rng.choice(["invert", "sequence", "retrograde"]))

    # --- Section harmonic rhythms (vary from base) ---
    _VALID_HR = [1, 2, 4]

    def _section_hr(section_char: str) -> int:
        if section_char == "contemplative" and rng.random() < 0.5:
            # Step down in valid values: 4→2, 2→1, 1→1
            idx = _VALID_HR.index(base_hr) if base_hr in _VALID_HR else 1
            return _VALID_HR[max(0, idx - 1)]
        if section_char == "virtuosic" and rng.random() < 0.5:
            # Step up: 1→2, 2→4, 4→4
            idx = _VALID_HR.index(base_hr) if base_hr in _VALID_HR else 1
            return _VALID_HR[min(len(_VALID_HR) - 1, idx + 1)]
        return base_hr

    # --- Build sections based on form type ---
    if form_type == "ABA":
        a_measures = max(6, round(total_measures * 0.40))
        b_measures = max(4, round(total_measures * 0.30))
        a_prime = max(4, total_measures - a_measures - b_measures)

        sections = [
            SectionPlan(
                name="A", key=key, measures=a_measures,
                develop_type="original", evolution_strength=0.10,
                texture=_plan_texture(a_measures, "A", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="B", key=b_key, measures=b_measures,
                develop_type=b_develop, evolution_strength=0.35,
                texture=_plan_texture(b_measures, "B", beats_per_measure, strategy),
                density=min(1.0, density + 0.15),
                character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="A'", key=key, measures=a_prime,
                develop_type="original", evolution_strength=0.08,
                pedal_last=min(2, a_prime // 2),
                texture=_plan_texture(a_prime, "A'", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
        ]

    elif form_type == "ABCA":
        a_measures = max(4, round(total_measures * 0.30))
        b_measures = max(4, round(total_measures * 0.25))
        c_measures = max(4, round(total_measures * 0.20))
        a_prime = max(4, total_measures - a_measures - b_measures - c_measures)

        c_key = key.subdominant_key()
        c_develop = str(rng.choice(["sequence", "invert"]))

        sections = [
            SectionPlan(
                name="A", key=key, measures=a_measures,
                develop_type="original", evolution_strength=0.10,
                texture=_plan_texture(a_measures, "A", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="B", key=b_key, measures=b_measures,
                develop_type=b_develop, evolution_strength=0.35,
                texture=_plan_texture(b_measures, "B", beats_per_measure, strategy),
                density=min(1.0, density + 0.15),
                character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="C", key=c_key, measures=c_measures,
                develop_type=c_develop, evolution_strength=0.25,
                texture=_plan_texture(c_measures, "C", beats_per_measure, strategy),
                density=max(0.0, density - 0.10),
                character=character,
                harmonic_rhythm=_VALID_HR[max(0, _VALID_HR.index(base_hr) - 1)] if base_hr in _VALID_HR else 1,
            ),
            SectionPlan(
                name="A'", key=key, measures=a_prime,
                develop_type="original", evolution_strength=0.08,
                pedal_last=min(2, a_prime // 2),
                texture=_plan_texture(a_prime, "A'", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
        ]

    elif form_type == "ABA_coda":
        a_measures = max(6, round(total_measures * 0.35))
        b_measures = max(4, round(total_measures * 0.30))
        a_prime = max(4, round(total_measures * 0.20))
        coda = max(2, total_measures - a_measures - b_measures - a_prime)

        sections = [
            SectionPlan(
                name="A", key=key, measures=a_measures,
                develop_type="original", evolution_strength=0.10,
                texture=_plan_texture(a_measures, "A", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="B", key=b_key, measures=b_measures,
                develop_type=b_develop, evolution_strength=0.35,
                texture=_plan_texture(b_measures, "B", beats_per_measure, strategy),
                density=min(1.0, density + 0.15),
                character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="A'", key=key, measures=a_prime,
                develop_type="original", evolution_strength=0.08,
                texture=_plan_texture(a_prime, "A'", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="Coda", key=key, measures=coda,
                develop_type="original", evolution_strength=0.05,
                pedal_last=min(2, coda),
                texture=_plan_texture(coda, "A'", beats_per_measure, "full"),
                density=max(0.0, density - 0.20),
                character=character,
                harmonic_rhythm=1,
            ),
        ]

    else:  # ABAB
        a_measures = max(4, round(total_measures * 0.30))
        b_measures = max(4, round(total_measures * 0.20))
        a2_measures = max(4, round(total_measures * 0.25))
        b2_measures = max(4, total_measures - a_measures - b_measures - a2_measures)

        b2_develop = str(rng.choice(["invert", "sequence", "retrograde"]))

        sections = [
            SectionPlan(
                name="A", key=key, measures=a_measures,
                develop_type="original", evolution_strength=0.10,
                texture=_plan_texture(a_measures, "A", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="B", key=b_key, measures=b_measures,
                develop_type=b_develop, evolution_strength=0.35,
                texture=_plan_texture(b_measures, "B", beats_per_measure, strategy),
                density=min(1.0, density + 0.15),
                character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="A''", key=key, measures=a2_measures,
                develop_type="original", evolution_strength=0.15,
                texture=_plan_texture(a2_measures, "A'", beats_per_measure, strategy),
                density=density, character=character,
                harmonic_rhythm=_section_hr(character),
            ),
            SectionPlan(
                name="B'", key=b_key, measures=b2_measures,
                develop_type=b2_develop, evolution_strength=0.40,
                pedal_last=min(2, b2_measures // 2),
                texture=_plan_texture(b2_measures, "B", beats_per_measure, strategy),
                density=min(1.0, density + 0.20),
                character=character,
                harmonic_rhythm=_section_hr(character),
            ),
        ]

    return FormPlan(
        tempo_bpm=tempo, time_sig=time_sig,
        sections=sections, form_type=form_type,
    )
