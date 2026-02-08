"""AMC - Automatic Music Composer: CLI entry point."""

import sys

from amc.codec import encode
from amc.config import CompositionConfig
from amc.composer import compose
from amc.midi_render import render_midi
from amc.audio_render import render_audio


def main() -> None:
    config = CompositionConfig.from_cli()

    print(f"Composing with seed={config.seed!r}, key={config.key}, "
          f"~{config.duration_seconds}s")

    notes, form = compose(config)

    ts = f"{form.time_sig[0]}/{form.time_sig[1]}"
    char = form.sections[0].character if form.sections else "lyrical"
    dens = form.sections[0].density if form.sections else 0.5

    print(f"  Form: {form.form_type} | {ts} | {form.tempo_bpm} BPM | "
          f"{char} (density={dens:.2f})")
    for s in form.sections:
        print(f"  Section {s.name}: {s.key}, {s.measures}m, "
              f"{s.develop_type}, hr={s.harmonic_rhythm}")
    voices_used = sorted(set(n.voice for n in notes))
    print(f"  Voices: {len(voices_used)} (SATB)")
    print(f"  Generated {len(notes)} notes, "
          f"~{form.total_seconds():.1f}s")

    # Encode parameters for reproducibility
    code = encode(
        seed=config.seed,
        key=str(config.key),
        duration=config.duration_seconds,
        time_sig=f"{config.time_sig[0]}/{config.time_sig[1]}" if config.time_sig else None,
        character=config.character,
        tempo=config.tempo,
    )
    print(f"  Code: {code}")

    # Render MIDI
    midi_path = render_midi(notes, form, config.output_name)
    print(f"  MIDI: {midi_path}")

    # Render audio
    try:
        audio_files = render_audio(midi_path, config.output_name, config.output_format)
        for f in audio_files:
            print(f"  Audio: {f}")
    except RuntimeError as e:
        print(f"  Audio rendering failed: {e}", file=sys.stderr)
        print("  MIDI file is still available.", file=sys.stderr)
        sys.exit(1)

    print("Done.")


if __name__ == "__main__":
    main()
