"""Render MIDI to WAV (FluidSynth) and optionally MP3 (FFmpeg).

Uses Salamander Grand Piano SF2 for realistic piano sound,
with concert hall reverb via FluidSynth built-in reverb engine.
Falls back to FluidR3_GM if Salamander is not found.
"""

from __future__ import annotations

import os
import subprocess
import sys

# Preferred: Salamander Grand Piano (realistic, 25MB)
# Fallback: FluidR3_GM (General MIDI, less realistic)
_SOUNDFONT_CANDIDATES = [
    # Salamander - look relative to project first, then system
    os.path.join(os.path.dirname(os.path.dirname(__file__)), "SalamanderC5.sf2"),
    "/usr/share/soundfonts/SalamanderC5.sf2",
    # FluidR3 fallback
    "/usr/share/soundfonts/FluidR3_GM.sf2",
    "/usr/share/sounds/sf2/FluidR3_GM.sf2",
    "/usr/local/share/soundfonts/FluidR3_GM.sf2",
]


def _find_soundfont() -> str:
    """Locate the best available soundfont."""
    for path in _SOUNDFONT_CANDIDATES:
        if os.path.isfile(path):
            return path
    return _SOUNDFONT_CANDIDATES[-1]


def midi_to_wav(midi_path: str, wav_path: str) -> str:
    """Convert MIDI to WAV using FluidSynth with reverb."""
    sf = _find_soundfont()
    is_salamander = "Salamander" in sf or "SalC5" in sf

    cmd = [
        "fluidsynth", "-ni",
        "-F", wav_path,
        "-T", "wav",
        "-O", "s16",
        "-r", "44100",
        # Reverb: room-size, damping, width, level
        "-R",                         # enable reverb
        "-o", "synth.reverb.active=1",
        "-o", "synth.reverb.room-size=0.6",
        "-o", "synth.reverb.damp=0.3",
        "-o", "synth.reverb.width=10.0",
        "-o", "synth.reverb.level=0.35",
        # Chorus off (piano doesn't need it)
        "-o", "synth.chorus.active=0",
        # Gain: Salamander is quieter, boost it
        "-g", "1.2" if is_salamander else "0.8",
        sf,
        midi_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"FluidSynth error: {result.stderr}", file=sys.stderr)
        raise RuntimeError(f"FluidSynth failed: {result.stderr}")

    sf_name = os.path.basename(sf)
    print(f"  SoundFont: {sf_name}" + (" (piano)" if is_salamander else " (GM)"))

    return wav_path


def wav_to_mp3(wav_path: str, mp3_path: str) -> str:
    """Convert WAV to MP3 using FFmpeg."""
    cmd = [
        "ffmpeg", "-y",
        "-i", wav_path,
        "-codec:a", "libmp3lame",
        "-qscale:a", "2",
        mp3_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"FFmpeg error: {result.stderr}", file=sys.stderr)
        raise RuntimeError(f"FFmpeg failed: {result.stderr}")
    return mp3_path


def render_audio(midi_path: str, output_base: str, fmt: str) -> list[str]:
    """Render MIDI to audio file(s). Returns list of output paths."""
    outputs = []

    wav_path = f"{output_base}.wav"
    if fmt in ("wav", "both"):
        midi_to_wav(midi_path, wav_path)
        outputs.append(wav_path)

    if fmt in ("mp3", "both"):
        if fmt == "mp3":
            midi_to_wav(midi_path, wav_path)
        mp3_path = f"{output_base}.mp3"
        wav_to_mp3(wav_path, mp3_path)
        outputs.append(mp3_path)
        if fmt == "mp3":
            os.remove(wav_path)

    return outputs
