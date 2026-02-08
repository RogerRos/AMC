"""Render Notes to MIDI file using mido."""

from __future__ import annotations

import mido

from .form import FormPlan
from .theory import Note, Mode

TICKS_PER_BEAT = 480


def render_midi(
    notes: list[Note],
    form: FormPlan,
    output_path: str,
) -> str:
    """Write notes to a type-1 MIDI file. Returns the output path."""
    mid = mido.MidiFile(type=1, ticks_per_beat=TICKS_PER_BEAT)

    # Track 0: tempo + time signature + key signature
    meta_track = mido.MidiTrack()
    mid.tracks.append(meta_track)

    # Tempo
    tempo_us = mido.bpm2tempo(form.tempo_bpm)
    meta_track.append(mido.MetaMessage("set_tempo", tempo=tempo_us, time=0))

    # Time signature
    num, denom = form.time_sig
    meta_track.append(mido.MetaMessage(
        "time_signature",
        numerator=num,
        denominator=denom,
        time=0,
    ))

    # Key signature from first section
    first_key = form.sections[0].key
    key_name = _midi_key_name(first_key.root, first_key.mode)
    meta_track.append(mido.MetaMessage(
        "key_signature", key=key_name, time=0,
    ))

    meta_track.append(mido.MetaMessage("end_of_track", time=0))

    # Separate notes by voice
    voices: dict[int, list[Note]] = {}
    for note in notes:
        voices.setdefault(note.voice, []).append(note)

    # One track per voice
    for voice_id in sorted(voices):
        track = mido.MidiTrack()
        mid.tracks.append(track)

        # Program change: piano (program 0)
        track.append(mido.Message("program_change", program=0, channel=voice_id, time=0))

        # Build events sorted by time
        events: list[tuple[int, str, int, int]] = []
        for n in voices[voice_id]:
            events.append((n.start_tick, "note_on", n.pitch, n.velocity))
            events.append((n.start_tick + n.duration_ticks, "note_off", n.pitch, 0))

        events.sort(key=lambda e: (e[0], 0 if e[1] == "note_off" else 1))

        prev_tick = 0
        for tick, msg_type, pitch, vel in events:
            delta = tick - prev_tick
            if delta < 0:
                delta = 0
            track.append(mido.Message(
                msg_type, note=pitch, velocity=vel,
                channel=voice_id, time=delta,
            ))
            prev_tick = tick

        track.append(mido.MetaMessage("end_of_track", time=0))

    if not output_path.endswith(".mid"):
        output_path += ".mid"

    mid.save(output_path)
    return output_path


# mido key_signature names
_SHARP_KEYS_MAJOR = ["C", "G", "D", "A", "E", "B", "F#"]
_FLAT_KEYS_MAJOR = ["C", "F", "Bb", "Eb", "Ab"]
_KEY_PC_TO_NAME_MAJOR = {
    0: "C", 1: "Db", 2: "D", 3: "Eb", 4: "E", 5: "F",
    6: "F#", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B",
}
_KEY_PC_TO_NAME_MINOR = {
    0: "Cm", 1: "C#m", 2: "Dm", 3: "Ebm", 4: "Em", 5: "Fm",
    6: "F#m", 7: "Gm", 8: "G#m", 9: "Am", 10: "Bbm", 11: "Bm",
}


def _midi_key_name(root_pc: int, mode: Mode) -> str:
    if mode == Mode.MINOR:
        return _KEY_PC_TO_NAME_MINOR.get(root_pc, "Am")
    return _KEY_PC_TO_NAME_MAJOR.get(root_pc, "C")
