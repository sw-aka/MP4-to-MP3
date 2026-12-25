"""Extract the audio from MP4 videos and save it as MP3."""

import argparse
import os
import signal
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

# Used when no paths are given
INPUT_DIRECTORY = Path("INPUT_VIDEOS")
OUTPUT_DIRECTORY = Path("OUTPUT_AUDIO")

# File types picked up from a folder
VIDEO_SUFFIXES = {".mp4", ".m4v", ".mov"}


class ConversionError(Exception):
    """A problem with one file, worded for the user."""


def find_videos(path):
    """Return the videos in a folder, or the file itself."""
    if path.is_dir():
        videos = sorted(
            entry
            for entry in path.iterdir()
            if entry.suffix.lower() in VIDEO_SUFFIXES
            and not entry.name.startswith(".")
            and entry.is_file()
        )
        if not videos:
            raise ConversionError("no MP4, M4V or MOV files in this folder")
        return videos
    if not path.exists():
        raise ConversionError("file not found")
    return [path]


def convert(ffmpeg, video, output):
    """Write the audio of video to output. Return a warning, or None."""
    output.parent.mkdir(parents=True, exist_ok=True)

    # Write to a temporary file so that a failed or interrupted conversion
    # never leaves a broken MP3 or damages an existing one.
    partial = output.with_name(f".mp4-to-mp3-{os.getpid()}.mp3")
    try:
        result = subprocess.run(
            # "-f mov" accepts only MP4, M4V and MOV content. Otherwise a
            # playlist named .mp4 could make ffmpeg read other local files.
            # "file:" stops ffmpeg reading names like "-a.mp4" or "a:b.mp4"
            # as options or protocols.
            [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
            + ["-f", "mov", "-i", f"file:{video}", "-vn", f"file:{partial}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
        messages = result.stderr.strip().splitlines()
        if result.returncode != 0:
            if "does not contain any stream" in result.stderr:
                raise ConversionError("this video has no audio track")
            raise ConversionError(messages[-1] if messages else "ffmpeg failed")
        os.replace(partial, output)
    finally:
        partial.unlink(missing_ok=True)
    return messages[-1] if messages else None


def parse_arguments():
    parser = argparse.ArgumentParser(
        prog="mp4-to-mp3",
        description="Extract the audio from MP4 videos and save it as MP3.",
        epilog=f"With no paths and no -o, every video in {INPUT_DIRECTORY} is converted "
        f"into {OUTPUT_DIRECTORY}, replacing MP3s from earlier runs. "
        "If a name starts with a dash, write ./ before it: ./-name.mp4",
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, metavar="PATH", help="a video or a folder of videos"
    )
    parser.add_argument(
        "-o", "--output", type=Path, metavar="FOLDER",
        help="where to save the MP3s (default: next to each video)",
    )
    parser.add_argument(
        "-f", "--force", action="store_true", help="replace MP3s that already exist"
    )
    arguments = parser.parse_args()
    if not arguments.paths:
        if not INPUT_DIRECTORY.is_dir():
            parser.error(f"give a video or a folder (no {INPUT_DIRECTORY} folder here)")
        arguments.paths = [INPUT_DIRECTORY]
        if arguments.output is None:
            arguments.output = OUTPUT_DIRECTORY
            arguments.force = True
    return arguments


def run():
    arguments = parse_arguments()
    try:
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except RuntimeError:
        sys.exit("No bundled ffmpeg for this system. Install ffmpeg and try again.")

    failed = False
    written = []
    for path in arguments.paths:
        try:
            videos = find_videos(path)
        except (ConversionError, OSError) as error:
            print(f"Failed: {path}: {error}", file=sys.stderr)
            failed = True
            continue

        for video in videos:
            output = (arguments.output or video.parent) / f"{video.stem}.mp3"
            try:
                if output.exists():
                    # samefile, because a.mp3 and A.mp3 can be one file
                    if any(output.samefile(other) for other in written):
                        raise ConversionError(f"{output} was already made in this run")
                    if output.samefile(video):
                        raise ConversionError("this is already an MP3")
                    if not arguments.force:
                        print(f"Skipped: {output} already exists (--force replaces it)")
                        continue
                warning = convert(ffmpeg, video, output)
            except (ConversionError, OSError) as error:
                print(f"Failed: {video}: {error}", file=sys.stderr)
                failed = True
                continue
            written.append(output)
            print(f"Saved: {output}", flush=True)
            if warning:
                print(f"Warning: {video} may be damaged: {warning}", file=sys.stderr)
    return 1 if failed else 0


def main():
    # Never crash on a file name the terminal cannot display
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    # Closing the terminal or stopping the program cleans up like Ctrl-C does
    for name in ("SIGHUP", "SIGTERM"):
        number = getattr(signal, name, None)  # Windows has no SIGHUP
        if number and signal.getsignal(number) == signal.SIG_DFL:
            signal.signal(number, signal.default_int_handler)
    try:
        sys.exit(run())
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
