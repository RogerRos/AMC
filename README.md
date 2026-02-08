# AMC - Automatic Music Composer

Algorithmic 4-voice Bach-style counterpoint composer (SATB: Soprano, Alto, Tenor, Bass). Generates complete pieces as MIDI and WAV/MP3 audio from a deterministic seed.

## Requirements

- Python 3.12+
- FluidSynth 2.x
- SoundFont: [SalamanderC5.sf2](https://freepats.zenvoid.org/Piano/SalamanderGrandPiano/) (recommended) or FluidR3_GM.sf2
- FFmpeg (optional, for MP3 export)

### Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install numpy mido
```

FluidSynth and FFmpeg are system-level dependencies:
```bash
# Arch Linux
sudo pacman -S fluidsynth soundfont-fluid ffmpeg

# Ubuntu/Debian
sudo apt install fluidsynth fluid-soundfont-gm ffmpeg
```

For realistic piano sound, place `SalamanderC5.sf2` in the project root. Falls back to FluidR3_GM if not found.

## Usage

```bash
python main.py <seed> [options]
```

### Arguments

| Argument | Description | Default |
|----------|-------------|---------|
| `seed` | String that determines the entire composition. Same seed = same piece always | (required) |
| `-k`, `--key` | Key signature: `C`, `Am`, `Eb`, `F#m`, etc. | `C` |
| `-d`, `--duration` | Approximate duration in seconds | `60` |
| `-o`, `--output` | Output filename base | `output` |
| `-f`, `--format` | Audio format: `wav`, `mp3`, `both` | `wav` |
| `-t`, `--time-sig` | Time signature: `3/4` or `4/4` (if omitted, seed decides) | seed |
| `-c`, `--character` | Character: `contemplative`, `lyrical`, `playful`, `dramatic`, `virtuosic` | seed |
| `--tempo` | Tempo in BPM (56-144) | seed |

### Examples

```bash
# Basic: seed "aurora", 60 seconds, C major
python main.py aurora

# Slow waltz in A minor
python main.py nocturne -k Am -t 3/4 -c contemplative --tempo 72 -d 90

# Fast virtuosic piece in Eb, export MP3
python main.py fury -k Eb -c virtuosic --tempo 140 -f mp3

# Seed only, everything random, 2 minutes
python main.py cathedral -d 120

# Same seed always produces the same piece
python main.py river -d 60   # always identical
```

### Optional overrides

The `-t`, `-c`, and `--tempo` parameters are optional. When provided, they override the seed's choice. When omitted, the seed decides everything. This allows:

- **Exploration mode**: just pass a seed and see what comes out
- **Directed mode**: force the time signature, character, or tempo you need

All other musical parameters (form type, harmonic progressions, elaboration patterns, texture strategy) are always determined by the seed for internal coherence.

## Codec (encode / decode)

Every composition generates a compact code in the format `{seed}.{5 base36 chars}` that encapsulates all its parameters. This code is permanent: it will always decode to the exact same parameters, guaranteeing reproducibility.

When you run `main.py`, the code is printed automatically:

```bash
python main.py aurora -k C -d 60 -t 4/4 -c lyrical --tempo 88
# Output includes:  Code: aurora.01l8x
```

### Encoding (parameters to code)

Pack any set of parameters into a code:

```bash
python codec.py encode <seed> [key] [duration] [time_sig] [character] [tempo]
```

```bash
# All parameters specified
python codec.py encode deity Am 75 3/4 dramatic 88
# -> deity.bxe7x

# Only seed + key + duration (time_sig, character, tempo = seed decides)
python codec.py encode void Am 75
# -> void.bxdi0

# Use "none" to explicitly leave a parameter to the seed
python codec.py encode river C 60 none virtuosic 128
# -> river.01lhj
```

### Decoding (code to parameters)

Recover the full parameters from any code:

```bash
python codec.py decode <code>
```

```bash
python codec.py decode deity.bxe7x
#   seed:      deity
#   key:       Am
#   duration:  75s
#   time_sig:  3/4
#   character: dramatic
#   tempo:     88

python codec.py decode void.bxdi0
#   seed:      void
#   key:       Am
#   duration:  75s
#   time_sig:  (seed decides)
#   character: (seed decides)
#   tempo:     (seed decides)
```

### Code format

| Field | Range | Values |
|-------|-------|--------|
| key | C, C#, D...B, Cm...Bm | 24 |
| duration | 15-600 seconds | 586 |
| time_sig | none, 3/4, 4/4 | 3 |
| character | none, contemplative...virtuosic | 6 |
| tempo | none, 56-144 BPM | 90 |

All 6 parameters are packed into a single integer and encoded as 5 base36 characters (space: 60,466,176 values). The codec is **permanent** and will never change to guarantee compatibility with all published compositions.

## Architecture

### Composition pipeline

```
Seed
 |
 v
[1. Form]  -->  Form type, time sig, tempo, character, texture
 |
 v
[2. Motif]  -->  Melodic subject with contour and rhythm
 |
 v
[3. Per section:]
 |-- [3a. Harmony]      -->  Chord progression (circle of fifths, secondary dominants, pedal)
 |-- [3b. Evolution]    -->  Fractal motif evolution per phrase
 |-- [3c. Development]  -->  Inversion / retrograde / sequence for B/C sections
 |-- [3d. Counterpoint]  -->  Skeleton (constraint satisfaction) + Elaboration (patterns)
 |
 v
[4. Postprocess]  -->  Multi-pass consonance correction (5 passes)
 |
 v
[5. Dynamics]  -->  Dynamic arc (velocity) with human variation
 |
 v
[6. MIDI]  -->  .mid file with 4 SATB tracks
 |
 v
[7. Audio]  -->  WAV via FluidSynth, optionally MP3 via FFmpeg
```

### Modules

| File | Purpose |
|------|---------|
| `main.py` | CLI entry point |
| `codec.py` | CLI tool for encoding/decoding parameters |
| `amc/codec.py` | Permanent parameter codec (base36) |
| `amc/config.py` | Argument parsing and configuration |
| `amc/seed.py` | Deterministic PRNG: SHA256(seed+namespace) -> numpy PCG64 |
| `amc/theory.py` | Fundamentals: Pitch, Key, Chord, intervals, SATB ranges, durations |
| `amc/form.py` | Form planning: 4 types, 2 meters, 5 textures, 5 characters |
| `amc/motif.py` | Motif generation: 14 contours, 14 rhythms, classical development |
| `amc/harmony.py` | Functional harmony: 34 progressions, secondary dominants, pedal |
| `amc/counterpoint.py` | Contrapuntal engine: skeleton + elaboration with 52 patterns |
| `amc/postprocess.py` | Multi-pass consonance correction (97.8-98.3% consonance) |
| `amc/composer.py` | Pipeline orchestrator |
| `amc/midi_render.py` | MIDI rendering via mido |
| `amc/audio_render.py` | WAV/MP3 rendering via FluidSynth + FFmpeg |

## Musical features

### Form
- **4 types**: ABA (ternary), ABCA (rondo), ABA+Coda, ABAB (double binary)
- Each type distributes sections with natural proportions
- Modulation to related keys (dominant, mediant, subdominant)

### Meter and tempo
- **3/4** (waltz) and **4/4** (common time)
- Tempo range: 56-144 BPM
- Dynamic accentuation by meter (strong downbeat, secondary accent on beat 3 in 4/4)

### Character and density
| Character | Density | Effect |
|-----------|---------|--------|
| contemplative | 0.20 | Lead in eighths, few extended runs, slow harmonic rhythm |
| lyrical | 0.45 | Balance between motion and rest |
| playful | 0.55 | Moderate movement, pattern variety |
| dramatic | 0.70 | Frequent runs, active harmonic changes |
| virtuosic | 0.90 | Constant sixteenths, up to 35% extended 8-note runs |

### Counterpoint (4 SATB voices)

**Skeleton** (beat-by-beat note selection):
- Forced consonance on strong beats (-100 penalty for dissonance)
- Soft penalty on weak beats (-6)
- Anti-repetition: -8 for repeated note, -15 for triple repetition
- Contrary motion rewarded (+3.5), parallel motion penalized (-1.0)
- Protection against parallel fifths/octaves
- Chord completeness (third prioritized)

**Elaboration** (rhythmic subdivision):
- **Lead** (rotating voice, shuffled): 20 sixteenth-note patterns (scale run, arpeggio, mordent, gruppetto, cambiata, turn, double neighbor, pedal oscillation, thirds...)
- **Active**: 14 eighth-note patterns (chord step, neighbor, anticipation, wide leap...)
- **Support**: 8 mixed patterns (dotted, 16th+8th, opposite direction, held quarter...)
- **Extended runs**: 10 virtuosic 8-sixteenth patterns (scale, arpeggio sweep, zigzag, peak-valley, double arpeggio, motif repeat...)

**Pattern memory**: no pattern repeats consecutively in the same voice.

### Harmonic rhythm
- **1 chord/measure**: slow, contemplative (4-chord progressions)
- **2 chords/measure**: standard (8-chord progressions)
- **4 chords/measure**: fast, agitated

### Harmonic progressions
- 9 standard major progressions + 4 circle of fifths
- 9 standard minor progressions + 4 circle of fifths
- 4 slow major progressions + 4 slow minor (for hr=1)
- Secondary dominants (15% probability)
- Forced authentic cadence (V-I) at end of each phrase
- Pedal point in final sections

### Texture
5 voice entry strategies:
1. **SAB -> SATB**: Soprano+Alto+Bass, Tenor enters later
2. **STB -> SATB**: Soprano+Tenor+Bass, Alto enters later
3. **Duet -> build**: Soprano+Bass duet, then +Tenor, then +Alto
4. **Full**: All 4 voices from the start
5. **Bass solo -> build**: Bass solo, +Tenor, +Alto, +Soprano

### Variable phrases
Phrases can be 2, 3, or 4 measures long (chosen randomly), breaking the regularity of fixed-length phrases.

### Suspensions
Generated on strong beats with 22% probability when the held note creates dissonance against the bass and resolves by descending stepwise motion to a consonance.

### Post-production
5-pass correction engine that checks ALL sounding notes at EVERY tick position:
1. Strong beats: fix dissonances against bass
2. Eighth boundaries: verify bass consonance
3. Cross-voice consonance: all voices against each other
4. Voice crossing: fix inversions
5. Melodic smoothing: eliminate extreme leaps

Result: 97.8-98.3% consonance across all seeds.

### Dynamics
- Global arc: pp -> mf -> ff -> mp -> pp (peak at 65% of the piece)
- Beat accentuation (downbeat +6, beat 3 in 4/4 +4)
- Outer voices (soprano/bass) +4 velocity
- Random human variation (+/-5)

## Determinism

Same seed + same parameters = bit-identical piece. The seed is hashed with SHA256 and combined with per-module namespaces to create independent PRNG generators (numpy PCG64). This guarantees that changes in one module do not affect randomness in others.

```bash
# Verification
python main.py "test" -d 30 -o t1
python main.py "test" -d 30 -o t2
md5sum t1.mid t2.mid  # identical hashes
```

## Generated compositions

Compositions produced by AMC are algorithmic outputs, not human-authored works. No person or entity can claim authorship over them. See [LICENSE](LICENSE) for full terms regarding both the source code and generated outputs.

## Project structure

```
AMC/
├── main.py              # CLI entry point
├── codec.py             # CLI encode/decode tool
├── LICENSE              # GPL-3.0 + generated works policy
├── README.md
├── SalamanderC5.sf2     # Piano soundfont (not in git, download separately)
├── amc/
│   ├── __init__.py
│   ├── codec.py         # Parameter encoder/decoder (PERMANENT)
│   ├── config.py        # CLI parsing
│   ├── seed.py          # Deterministic PRNG
│   ├── theory.py        # Music theory fundamentals
│   ├── form.py          # Form planning (4 types, time sig, character)
│   ├── motif.py         # Motif generation & development
│   ├── harmony.py       # Chord progressions & harmonic plans
│   ├── counterpoint.py  # 4-voice engine (skeleton + elaboration)
│   ├── postprocess.py   # Multi-pass consonance correction
│   ├── composer.py      # Pipeline orchestrator
│   ├── midi_render.py   # MIDI output
│   └── audio_render.py  # WAV/MP3 output
└── .venv/               # Virtual environment (not in git)
```
