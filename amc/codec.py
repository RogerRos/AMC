"""Parameter encoder/decoder for AMC compositions.

Encodes all musical parameters into a compact base36 string.
Format: {seed}.{5-char base36 code}

This codec is PERMANENT and must NEVER change to maintain
backwards compatibility with all published compositions.
Any encoded string must always decode to the same parameters.

Encoding space (5 base36 chars = 60,466,176 values):
  key:       24 values  (12 notes × 2 modes)
  duration: 586 values  (15-600 seconds)
  time_sig:   3 values  (none, 3/4, 4/4)
  character:  6 values  (none + 5 types)
  tempo:     90 values  (none + 56-144 BPM)
  Total: 24 × 586 × 3 × 6 × 90 = 22,783,680 ≤ 60,466,176 ✓
"""

from __future__ import annotations

# ──────────────────────────────────────────────────────────
# PERMANENT CONSTANTS - DO NOT MODIFY
# ──────────────────────────────────────────────────────────

ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"
CODE_LENGTH = 5

# Key mapping: index → canonical name (sharps notation)
# 0-11 = major, 12-23 = minor
_KEY_NAMES = [
    "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B",
    "Cm", "C#m", "Dm", "D#m", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "A#m", "Bm",
]

# Accept enharmonic equivalents for encoding
_KEY_TO_IDX: dict[str, int] = {}
for _i, _name in enumerate(_KEY_NAMES):
    _KEY_TO_IDX[_name] = _i

# Add flat equivalents
_ENHARMONIC = {
    "Db": "C#", "Eb": "D#", "Fb": "E", "Gb": "F#",
    "Ab": "G#", "Bb": "A#", "Cb": "B",
    "B#": "C", "E#": "F",
}
for _flat, _sharp in _ENHARMONIC.items():
    if _sharp in _KEY_TO_IDX:
        _KEY_TO_IDX[_flat] = _KEY_TO_IDX[_sharp]
        _KEY_TO_IDX[f"{_flat}m"] = _KEY_TO_IDX[f"{_sharp}m"]

# Character mapping
_CHARACTERS = [None, "contemplative", "lyrical", "playful", "dramatic", "virtuosic"]
_CHAR_TO_IDX = {v: i for i, v in enumerate(_CHARACTERS)}

# Time signature mapping
_TIME_SIGS = [None, "3/4", "4/4"]
_TS_TO_IDX: dict[str | None, int] = {v: i for i, v in enumerate(_TIME_SIGS)}

# Ranges
DUR_MIN, DUR_MAX = 15, 600
TEMPO_MIN, TEMPO_MAX = 56, 144

# Encoding space sizes
_N_TEMPO = (TEMPO_MAX - TEMPO_MIN + 1) + 1  # 90 (0=none, 1-89=56-144)
_N_CHAR = len(_CHARACTERS)                    # 6
_N_TS = len(_TIME_SIGS)                       # 3
_N_DUR = DUR_MAX - DUR_MIN + 1               # 586
_N_KEY = 24                                   # 24


# ──────────────────────────────────────────────────────────
# Base36 conversion
# ──────────────────────────────────────────────────────────

def _to_base36(n: int) -> str:
    """Convert integer to base36 string of CODE_LENGTH chars."""
    result = []
    for _ in range(CODE_LENGTH):
        result.append(ALPHABET[n % 36])
        n //= 36
    return "".join(reversed(result))


def _from_base36(s: str) -> int:
    """Convert base36 string to integer."""
    n = 0
    for c in s:
        n = n * 36 + ALPHABET.index(c.lower())
    return n


# ──────────────────────────────────────────────────────────
# Encode / Decode
# ──────────────────────────────────────────────────────────

def encode(
    seed: str,
    key: str = "C",
    duration: int = 60,
    time_sig: str | None = None,
    character: str | None = None,
    tempo: int | None = None,
) -> str:
    """Encode musical parameters into compact string: {seed}.{code}

    Args:
        seed: Seed string (any non-empty string)
        key: Key signature ("C", "Am", "Eb", "F#m", etc.)
        duration: Duration in seconds (15-600)
        time_sig: "3/4", "4/4", or None (seed decides)
        character: Character name or None (seed decides)
        tempo: BPM (56-144) or None (seed decides)

    Returns:
        Encoded string in format "{seed}.{5-char base36}"
    """
    if not seed:
        raise ValueError("Seed cannot be empty")
    if key not in _KEY_TO_IDX:
        raise ValueError(f"Unknown key: {key!r}")
    if not (DUR_MIN <= duration <= DUR_MAX):
        raise ValueError(f"Duration must be {DUR_MIN}-{DUR_MAX}, got {duration}")
    if time_sig not in _TS_TO_IDX:
        raise ValueError(f"Invalid time_sig: {time_sig!r}, use None, '3/4', or '4/4'")
    if character not in _CHAR_TO_IDX:
        raise ValueError(f"Invalid character: {character!r}")
    if tempo is not None and not (TEMPO_MIN <= tempo <= TEMPO_MAX):
        raise ValueError(f"Tempo must be {TEMPO_MIN}-{TEMPO_MAX}, got {tempo}")

    key_idx = _KEY_TO_IDX[key]
    dur_idx = duration - DUR_MIN
    ts_idx = _TS_TO_IDX[time_sig]
    char_idx = _CHAR_TO_IDX[character]
    tempo_idx = 0 if tempo is None else (tempo - TEMPO_MIN + 1)

    # Pack into single integer
    value = tempo_idx
    value += _N_TEMPO * char_idx
    value += _N_TEMPO * _N_CHAR * ts_idx
    value += _N_TEMPO * _N_CHAR * _N_TS * dur_idx
    value += _N_TEMPO * _N_CHAR * _N_TS * _N_DUR * key_idx

    return f"{seed}.{_to_base36(value)}"


def decode(code: str) -> dict:
    """Decode compact string back to parameters.

    Args:
        code: Encoded string in format "{seed}.{5-char base36}"

    Returns:
        Dict with keys: seed, key, duration, time_sig, character, tempo
    """
    last_dot = code.rfind(".")
    if last_dot < 0 or len(code) - last_dot - 1 != CODE_LENGTH:
        raise ValueError(
            f"Invalid code format. Expected '{{seed}}.{{5 base36 chars}}', got: {code!r}")

    seed = code[:last_dot]
    b36 = code[last_dot + 1:]

    if not seed:
        raise ValueError("Seed part is empty")
    if not all(c.lower() in ALPHABET for c in b36):
        raise ValueError(f"Invalid base36 characters in code: {b36!r}")

    value = _from_base36(b36)

    tempo_idx = value % _N_TEMPO
    value //= _N_TEMPO
    char_idx = value % _N_CHAR
    value //= _N_CHAR
    ts_idx = value % _N_TS
    value //= _N_TS
    dur_idx = value % _N_DUR
    value //= _N_DUR
    key_idx = value % _N_KEY

    return {
        "seed": seed,
        "key": _KEY_NAMES[key_idx],
        "duration": dur_idx + DUR_MIN,
        "time_sig": _TIME_SIGS[ts_idx],
        "character": _CHARACTERS[char_idx],
        "tempo": None if tempo_idx == 0 else (tempo_idx + TEMPO_MIN - 1),
    }


def is_encoded(s: str) -> bool:
    """Check if a string looks like an encoded composition code."""
    last_dot = s.rfind(".")
    if last_dot < 1:
        return False
    suffix = s[last_dot + 1:]
    if len(suffix) != CODE_LENGTH:
        return False
    return all(c.lower() in ALPHABET for c in suffix)
