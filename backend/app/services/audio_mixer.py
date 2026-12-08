import logging
import math
from pathlib import Path
import shutil
import subprocess
import wave

logger = logging.getLogger(__name__)


class AudioMixingError(Exception):
    pass


# TODO(laptop): Install FFmpeg on the presentation laptop and validate MP3 mixing there.
def find_ffmpeg(executable: str) -> str | None:
    candidate = Path(executable)
    if candidate.is_file():
        return str(candidate.resolve())
    return shutil.which(executable)


def wav_duration_seconds(audio_path: Path) -> float:
    try:
        with wave.open(str(audio_path), "rb") as audio_file:
            frame_rate = audio_file.getframerate()
            frame_count = audio_file.getnframes()
            if frame_rate <= 0 or frame_count <= 0:
                raise AudioMixingError("Le fichier voix WAV est vide ou invalide.")
            return frame_count / frame_rate
    except (OSError, wave.Error) as exc:
        raise AudioMixingError("Le fichier voix WAV est illisible.") from exc


def mix_voice_and_music(
    voice_path: Path,
    music_path: Path,
    output_path: Path,
    ffmpeg_executable: str,
    duration_seconds: int,
) -> None:
    if duration_seconds < 3:
        raise AudioMixingError("La durée du mixage doit être d'au moins trois secondes.")
    if not voice_path.is_file() or not music_path.is_file():
        raise AudioMixingError("Un fichier audio nécessaire au mixage est introuvable.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fade_out_start = duration_seconds - 1
    filter_graph = (
        "[0:a]adelay=1000:all=1,apad=pad_dur=1,"
        f"atrim=duration={duration_seconds},asetpts=PTS-STARTPTS[voice];"
        "[1:a]volume=0.20,"
        "afade=t=in:st=0:d=1,"
        f"afade=t=out:st={fade_out_start}:d=1,"
        f"atrim=duration={duration_seconds},asetpts=PTS-STARTPTS[music];"
        "[music][voice]sidechaincompress=threshold=0.03:ratio=8:"
        "attack=10:release=250[ducked];"
        "[voice][ducked]amix=inputs=2:duration=first:dropout_transition=0,"
        "alimiter=limit=0.95[out]"
    )
    command = [
        ffmpeg_executable,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(voice_path),
        "-stream_loop",
        "-1",
        "-i",
        str(music_path),
        "-filter_complex",
        filter_graph,
        "-map",
        "[out]",
        "-vn",
        "-t",
        str(duration_seconds),
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        str(output_path),
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=max(60, math.ceil(duration_seconds * 2)),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.exception("FFmpeg could not complete the audio mix")
        raise AudioMixingError("FFmpeg n'a pas pu terminer le mixage audio.") from exc

    if result.returncode != 0:
        logger.error("FFmpeg mix failed with exit code %s", result.returncode)
        raise AudioMixingError(
            "Le mixage audio a échoué. Vérifie l'installation de FFmpeg."
        )
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise AudioMixingError("FFmpeg n'a pas créé le fichier MP3 attendu.")
