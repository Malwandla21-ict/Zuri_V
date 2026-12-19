"""
Video and image helpers built on ffmpeg, the standard command-line video tool.

The imageio-ffmpeg package ships its own ffmpeg program, so there's nothing
extra to install, locally or in the Docker Space. Everything here runs on the
CPU of our own server: it's free and uses no GPU quota.
"""

import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg

from .providers import ProviderError

log = logging.getLogger(__name__)

MAX_SMOOTH_FPS = 60  # smoothing doubles the frame rate, up to this


@dataclass(frozen=True)
class VideoInfo:
    width: int
    height: int
    fps: float
    duration: float  # seconds
    has_audio: bool

    @property
    def frames(self) -> int:
        return round(self.fps * self.duration)


def _ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def _run(*args: object, timeout: float = 900) -> None:
    command = [_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *map(str, args)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ProviderError("Processing the video took too long. Please try a shorter one.") from exc
    if result.returncode != 0:
        log.warning("ffmpeg failed: %s", result.stderr[-2000:])
        raise ProviderError("Couldn't process this file. Please try again.")


def probe(path: Path) -> VideoInfo:
    """Read a video's size, frame rate, length and whether it has sound."""
    # With no output file, `ffmpeg -i` just prints the file's details (and exits with an error, which is expected).
    result = subprocess.run(
        [_ffmpeg_exe(), "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    text = result.stderr
    size = re.search(r"Video: .*?, (\d{2,5})x(\d{2,5})", text)
    fps = re.search(r"([\d.]+) fps", text)
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    if not (size and duration):
        log.warning("Couldn't read video %s: %s", path, text[-1000:])
        raise ProviderError("Couldn't read this video.")
    hours, minutes, seconds = duration.groups()
    return VideoInfo(
        width=int(size.group(1)),
        height=int(size.group(2)),
        fps=float(fps.group(1)) if fps else 24.0,
        duration=int(hours) * 3600 + int(minutes) * 60 + float(seconds),
        has_audio=bool(re.search(r"Stream #.*Audio:", text)),
    )


def to_png(source: Path, destination: Path) -> None:
    """Convert an image (WebP, JPEG...) to PNG, which every service accepts."""
    _run("-i", source, "-frames:v", 1, destination)


def clean_photo(source: Path, destination: Path, max_side: int = 2048) -> tuple[int, int]:
    """
    Re-save a photo upright, at most `max_side` pixels, and without its metadata
    (phones store the place and time in there). Returns its (width, height).
    """
    fit = f"scale='min({max_side},iw)':'min({max_side},ih)':force_original_aspect_ratio=decrease"
    quality = [] if destination.suffix == ".png" else ["-q:v", 2, "-pix_fmt", "yuvj444p"]
    _run("-i", source, "-map_metadata", -1, "-vf", fit, "-frames:v", 1, *quality, destination)
    return image_size(destination)


def image_size(path: Path) -> tuple[int, int]:
    """An image's (width, height) in pixels."""
    details = subprocess.run(
        [_ffmpeg_exe(), "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    ).stderr
    size = re.search(r"Video: .*?, (\d{1,5})x(\d{1,5})", details)
    if not size:
        raise ProviderError("Couldn't read this image.")
    return int(size.group(1)), int(size.group(2))


def first_frame(video: Path, destination: Path) -> None:
    """Save the video's first frame as an image (an uploaded video's picture in History)."""
    _run("-i", video, "-frames:v", 1, destination)


def last_frame(video: Path, destination: Path) -> None:
    """Save the video's last frame as an image: the starting photo for the next clip."""
    # Start 1 s before the end and keep overwriting the same file: what's left is the final frame.
    _run("-sseof", -1, "-i", video, "-update", 1, destination)


def smooth(source: Path, destination: Path, info: VideoInfo) -> float:
    """
    Make motion smoother by inventing in-between frames (motion interpolation).
    Doubles the frame rate, up to 60 fps. Returns the new frame rate.
    """
    target = min(MAX_SMOOTH_FPS, round(info.fps * 2))
    interpolate = f"minterpolate=fps={target}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    _run(
        "-i", source,
        "-map", "0:v", "-map", "0:a?",
        "-vf", interpolate,
        *_H264,
        "-c:a", "copy",
        destination,
    )
    return target


def join(first: Path, second: Path, destination: Path) -> None:
    """
    Play `second` straight after `first`, in one video.

    The second clip starts on the first clip's last frame, so that repeated frame
    is dropped. The second clip is fitted to the first one's size and frame rate.
    If only one clip has sound, the other gets silence, so the sound stays in sync.
    """
    a, b = probe(first), probe(second)
    fps = a.fps
    fit = (
        f"fps={fps},scale={a.width}:{a.height}:force_original_aspect_ratio=decrease,"
        f"pad={a.width}:{a.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
    )
    parts = [
        f"[0:v]{fit}[v0]",
        f"[1:v]trim=start_frame=1,setpts=PTS-STARTPTS,{fit}[v1]",
    ]
    with_audio = a.has_audio or b.has_audio
    if with_audio:
        audio = "aresample=44100,aformat=channel_layouts=stereo"
        skip = 1 / fps  # the dropped frame's length
        parts.append(f"[0:a]{audio}[a0]" if a.has_audio else f"anullsrc=r=44100:cl=stereo,atrim=duration={a.duration}[a0]")
        parts.append(
            f"[1:a]atrim=start={skip},asetpts=PTS-STARTPTS,{audio}[a1]"
            if b.has_audio
            else f"anullsrc=r=44100:cl=stereo,atrim=duration={max(b.duration - skip, 0.01)}[a1]"
        )
        parts.append("[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]")
        maps = ["-map", "[v]", "-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    else:
        parts.append("[v0][v1]concat=n=2:v=1:a=0[v]")
        maps = ["-map", "[v]"]
    _run("-i", first, "-i", second, "-filter_complex", ";".join(parts), *maps, *_H264, destination)


def copy_audio(video: Path, audio_source: Path, destination: Path) -> None:
    """Put `audio_source`'s sound on `video` (the upscaler returns video without sound)."""
    _run(
        "-i", video, "-i", audio_source,
        "-map", "0:v", "-map", "1:a",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest",
        destination,
    )


def to_fps(source: Path, destination: Path, fps: int) -> None:
    """The same video at another frame rate, with its sound (H3 takes reference videos at 24 fps)."""
    _run("-i", source, "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"fps={fps}", *_H264, "-c:a", "aac", "-b:a", "160k", destination)


def trim(source: Path, destination: Path, start: float, seconds: float, max_fps: float = 30) -> None:
    """
    Keep `seconds` from `start` at the video's own size, with its sound, nearly lossless
    (it's what the upscaler starts from). Frame rates above `max_fps` come down to it:
    60 fps would double the GPU time for motion you'd hardly see.
    """
    info = probe(source)
    filters = f"fps={max_fps:g}," if info.fps > max_fps + 0.5 else ""
    _run(
        "-ss", f"{start:.3f}", "-i", source, "-t", f"{seconds:.3f}",
        "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", -1,
        "-vf", filters + "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1",
        "-c:v", "libx264", "-preset", "medium", "-crf", "12", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k",
        destination,
    )


def cut_scene(source: Path, destination: Path, start: float, seconds: float, max_side: int = 1280) -> None:
    """
    Keep `seconds` of a video from `start`, at most `max_side` pixels and 30 frames a second
    (what Wan Animate works at anyway), with its sound. A smaller clip uploads to the
    AI service much faster, and it's what gets shown and reused later.
    """
    fit = (
        f"scale='min({max_side},iw)':'min({max_side},ih)':force_original_aspect_ratio=decrease,"
        "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,fps=30"
    )
    _run(
        "-ss", f"{start:.3f}", "-i", source, "-t", f"{seconds:.3f}",
        "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", -1,
        "-vf", fit,
        *_H264,
        "-c:a", "aac", "-b:a", "160k",
        destination,
    )


def scale(source: Path, destination: Path, factor: int = 2) -> None:
    """Plain enlargement (no AI). The mock upscaler uses it."""
    resize = f"scale=trunc(iw*{factor}/2)*2:trunc(ih*{factor}/2)*2:flags=lanczos"
    if destination.suffix == ".mp4":
        _run("-i", source, "-map", "0:v", "-map", "0:a?", "-vf", resize, *_H264, "-c:a", "copy", destination)
    else:
        _run("-i", source, "-vf", resize, "-frames:v", 1, destination)


# Widely playable MP4 video: H.264, high quality (crf 18), and "faststart" so browsers can play it while it loads.
_H264 = ("-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart")
