"""Save the sound of a video as an MP3."""

import argparse
import contextlib
import errno
import fnmatch
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

# Used when no paths are given
INPUT_DIRECTORY = Path("INPUT_VIDEOS")
OUTPUT_DIRECTORY = Path("OUTPUT_AUDIO")

# File types picked up from a folder
VIDEO_SUFFIXES = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"}

# What ffmpeg may read, whatever the file is called. Never add playlist
# formats: a playlist named .mp4 could make ffmpeg read other local files.
INPUT_FORMATS = "mov,matroska,avi,mpegts"

QUALITY = {
    "normal": [],  # ffmpeg's default: 128 kbps for most stereo sound
    "high": ["-q:a", "0"],  # LAME's best variable rate
}

# The only tags that reach the MP3, which people may share. Phones, cameras and
# editors also store places, serial numbers and names under tags of their own.
SAFE_TAGS = set(
    "title subtitle artist album album_artist author composer lyricist conductor performer "
    "publisher copyright genre date year track disc grouping description synopsis "
    "lyrics language compilation bpm isrc show network episode_id episode_sort season_number "
    "sort_name sort_artist sort_album sort_album_artist sort_composer sort_show "
    "title-sort artist-sort album-sort".split()
)
CHAPTER_TAGS = {"timebase", "start", "end", "title"}

# A place as devices write it, for example +52.5200+013.4050/
PLACE = re.compile(rb"[+-]\d{2,6}\.\d+[+-]\d{3,7}\.\d+")
# The day at the start of a date, or else its year. Not the time of day, which
# can be four digits too.
DAY = re.compile(rb"^\d{4}(?! +\d{4}$)(?:[-:/.]?\d\d){0,2}|(?<!\d)(?:19|20)\d\d(?!\d)")

# Outer parts of an MP4 file. Anything else at its end is not video.
MP4_BOXES = {b"ftyp", b"styp", b"moov", b"moof", b"mdat", b"sidx", b"mfra", b"free", b"skip", b"wide", b"uuid"}

# What ffmpeg calls sound that is not surround
FEW_CHANNELS = (None, "mono", "stereo", "1 channels", "2 channels")

# Mixing many channels into two can exceed full volume. The limiter holds back
# the last few milliseconds, so add some silence.
LIMITER = ["-af", "aformat=channel_layouts=stereo,apad=pad_len=1000,alimiter=level=0"]

# A temporary file this old belongs to a run that was killed
LEFTOVER_AGE = 7 * 24 * 60 * 60

DESCRIPTION = """\
Save the sound of a video as an MP3. Your videos are never changed.

  mp4-to-mp3 video.mp4            saves video.mp3 next to it
  mp4-to-mp3 "My holiday.mp4"     use quotes if the name has spaces
  mp4-to-mp3 Videos -o Music      a whole folder, saved in Music
"""

EPILOG = f"""\
Video types: MP4, M4V, MOV, MKV, WebM and AVI. Subfolders are not searched.

With no PATH and no -o, every video in {INPUT_DIRECTORY} is converted into
{OUTPUT_DIRECTORY}, replacing MP3s from earlier runs.
If a name starts with a dash, write ./ before it: ./-name.mp4

Exit codes: 0 all saved or skipped, 1 something failed, 2 wrong command,
3 all saved, but a video may be damaged and its MP3 cut short, 130 stopped.
"""


class ConversionError(Exception):
    """A problem with one file, worded for the user."""


class Stop:
    """Ends the program on Ctrl-C and similar signals, by KeyboardInterrupt."""

    held = False
    waiting = False

    def signal(self, number, frame):
        if self.held:
            self.waiting = True
        else:
            # Let the clean-up finish if more signals follow. Python drops an
            # exception in some rare places: then release raises it again.
            self.held = self.waiting = True
            raise KeyboardInterrupt

    def release(self):
        self.held = self.waiting
        if self.waiting:
            raise KeyboardInterrupt


stop = Stop()


def stray_quote(path):
    """Whether Windows took the last quote of "C:\\My Videos\\" as part of the name."""
    return '"' in str(path) and (os.name == "nt" or "\\" in str(path))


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
            raise ConversionError(
                "no videos in this folder. Only MP4, M4V, MOV, MKV, WebM and AVI "
                "are found, and subfolders are not searched"
            )
        return videos
    if path.exists():
        return [path]
    if "*" in path.name:  # Windows does not expand *.mp4 itself
        pattern = path.name.replace("[", "[[]")  # only * and ? are special
        videos = sorted(
            entry
            for entry in path.parent.iterdir()
            if fnmatch.fnmatch(entry.name, pattern) and entry.is_file()
        )
        if videos:
            return videos
    if stray_quote(path):
        raise ConversionError("not found. Remove the backslash before the closing quote")
    if re.match("https?:", str(path)):
        raise ConversionError("this is a web address. Download the video first")
    where = "" if path.is_absolute() else f" in {Path.cwd()}"
    raise ConversionError(f"file not found{where}")


def identity(path):
    """The same for every path to one file: a.mp3 and A.mp3 can be one file."""
    info = path.stat()
    if info.st_ino == 0:  # some Windows network drives number no files
        return path.resolve()
    return info.st_dev, info.st_ino


def same_but_for_case(output, spellings):
    """Whether output is an MP3 of this run under a name in other capitals."""
    names = spellings.get(fold(output))
    if not names:
        return False
    try:  # separate files are listed under each of the names
        return not {output.name, *names} <= set(os.listdir(output.parent))
    except OSError:
        return True


def fold(path):
    return unicodedata.normalize("NFC", str(path)).casefold()


def columns(text):
    """Room the text needs on a terminal. Asian scripts and emoji are wide."""
    return sum(2 if char > "\u10ff" else 1 for char in text)


class LiveLine:
    """One line on the terminal that is redrawn. Silent when piped."""

    def __init__(self):
        self.enabled = bool(sys.stderr) and sys.stderr.isatty() and os.environ.get("TERM") != "dumb"
        self.text = ""

    def width(self):
        try:
            return os.get_terminal_size(sys.stderr.fileno()).columns or 80
        except OSError:
            return 80

    def show(self, before, name, after=""):
        if not self.enabled:
            return
        # Line breaks and control codes in a name would spoil the line
        name = "".join(char if char.isprintable() else "?" for char in name)
        room = self.width() - len(before) - len(after) - 1
        if columns(name) > room:
            while name and columns(name) > room - 3:
                name = name[:-1]
            name += "..."
        text = before + name + after
        if text != self.text:
            self.draw(text)

    def clear(self):
        if self.text:
            self.draw("")

    def draw(self, text):
        blank = " " * (self.width() - 1)
        print(f"\r{blank}\r{text}", end="", file=sys.stderr, flush=True)
        self.text = text


class Report:
    """What ffmpeg said about one video."""

    def __init__(self):
        self.opened = False
        self.duration = 0
        self.tags_next = False  # the second input, see run_ffmpeg, has a duration too
        self.start = None  # second at which the sound starts, see sound_start
        self.tracks = {}  # language of each audio track, by stream number
        self.unreadable = set()  # those ffmpeg has no decoder for
        self.used = None  # stream number of the saved track
        self.silent = False  # nothing was written to the MP3
        self.written = 0  # seconds of sound in the MP3
        self.surround = set()  # those with more than two channels, as decimal numbers
        self.turned_surround = False  # the sound got more channels on the way, as in TV recordings
        self.error = None

    def choices(self):
        """Return the language of each track that can be saved, by track number."""
        return {
            number: language
            for number, (stream, language) in enumerate(sorted(self.tracks.items()), 1)
            if stream not in self.unreadable
        }

    def read(self, line):
        """Take in one line. Return how much is done in percent, if it says so."""
        # Both are microseconds. ffmpeg 4.0 has only the wrongly named one.
        if found := re.match(r"out_time_[mu]s=(\d{1,18})$", line):
            self.written = int(found[1]) / 1_000_000
            if self.duration:
                return min(self.written * 100 / self.duration, 100)
        elif line.startswith("[info] Input #0"):
            self.opened = True
        elif line.startswith("[info] Input #1"):
            self.tags_next = True
        elif found := re.match(r"\[info\]   Duration: (\d{1,9}):(\d\d):(\d\d\.\d{1,6}),", line):
            if not self.tags_next:
                self.duration = int(found[1]) * 3600 + int(found[2]) * 60 + float(found[3])
        elif found := re.match(r"\[info\]   Stream #0:(\d{1,9}) -> ", line):
            self.used = int(found[1])
        elif found := re.match(
            # Four spaces: ffmpeg 4.3 and older, and tracks 9.0 lists as a group
            r"\[info\]   (?:  )?Stream #0:(\d{1,9})(?:\[\w+\])?(?:\(([^)]*)\))?"
            r": Audio: (none|apple_apac|ac4|mpegh_3d_audio)?(?:.*? Hz, ([^,]+), (?:flt|dbl))?",
            line,
        ):
            if self.used is None:  # later ones describe the MP3
                self.tracks[int(found[1])] = found[2]
                if found[3]:
                    self.unreadable.add(int(found[1]))
                elif found[4] not in FEW_CHANNELS:
                    self.surround.add(int(found[1]))
        elif found := re.match(r"\[Parsed_ashowinfo_0 @ \w+\] \[info\] n:0 .*?pts_time:([\d.]+(?:e-\d+)?)", line):
            self.start = float(found[1])
        elif found := re.search(r"\[info\] Reconfiguring filter graph because .* Hz, ([^,]+), (?:flt|dbl)", line):
            self.turned_surround |= found[1] not in FEW_CHANNELS
        elif re.match(r"(?:\[[^]]* @ \w+\] )*\[warning\] Output file is empty", line):
            self.silent = True
        elif found := re.match(r"(?:\[[^]]* @ \w+\] )*\[(?:error|fatal)\] (.*)", line):
            # The times of joined recordings can jump back. No sound is lost then.
            if found[1].startswith("Application provided invalid, non monotonically increasing dts"):
                return None
            # The last line is often only "Error opening output files"
            if not (self.error and found[1].startswith("Error opening output")):
                self.error = found[1]
        return None


def safe_tags(text, start=0):
    """Keep only the safe tags of a text in ffmpeg's "ffmetadata" format.

    start is the second at which the sound starts. The MP3 begins there, so
    chapters move forward by it.
    """
    sections = [(b";FFMETADATA1", {})]
    # A backslash joins the next character to the line, even a line break
    for line in re.findall(rb"(?:\\.|[^\\\n])+", text, re.DOTALL):
        if line in (b"[CHAPTER]", b"[STREAM]"):
            sections.append((line, {}))
            continue
        key, _, value = line.partition(b"=")
        header, tags = sections[-1]
        name = key.decode("utf-8", "replace").lower()
        if name.startswith("com.apple.quicktime."):
            name = name[len("com.apple.quicktime."):]
        plain = re.sub(r"-[a-z]{2,3}(-\w+)*$", "", name)  # title-eng
        safe = CHAPTER_TAGS if header == b"[CHAPTER]" else SAFE_TAGS
        if plain not in safe or PLACE.search(value):
            continue
        if plain in ("date", "year"):
            day = DAY.search(value)
            if not day:
                continue
            value = day[0]
        # ffmpeg writes this line break unmarked, but stops reading at it
        value = re.sub(rb"\r(\\\n)?", rb"\\\n", value)
        if value.endswith(b"\\"):  # ffmpeg would join the next line to it
            value += b" "
        if name == plain and header != b"[CHAPTER]":
            tags[plain] = value
        else:  # in a chapter the first ones are ffmpeg's own
            tags.setdefault(plain, value)
    lines = []
    for header, tags in sections:
        if header == b"[STREAM]":
            continue
        if header == b"[CHAPTER]":
            top, bottom = map(int, tags["timebase"].split(b"/"))
            for name in ("start", "end"):
                tags[name] = b"%d" % max(0, int(tags[name]) - round(start * bottom / top))
            if start and tags["end"] == b"0":
                continue
        lines.append(header)
        for name, value in tags.items():
            if name in ("timebase", "start", "end"):
                name = name.upper()
            lines.append(name.encode() + b"=" + value)
    return b"\n".join(lines) + b"\n"


def input_options(video):
    # "file:" stops ffmpeg reading names like "-a.mp4" or "a:b.mp4" as
    # options or protocols.
    return ["-format_whitelist", INPUT_FORMATS, "-i", f"file:{video}"]


def tags_file(tags=b""):
    """Return an open temporary file. ffmpeg reads or writes tags there."""
    try:
        file = tempfile.TemporaryFile()
        try:
            file.write(tags)
            file.seek(0)
        except OSError:
            with contextlib.suppress(OSError):
                file.close()
            raise
    except OSError as error:
        raise ConversionError(f"cannot write a temporary file ({error.strerror or error})") from error
    return file


def read_tags(ffmpeg, video):
    """Return all tags of a video, for safe_tags, or None, and a Report."""
    with tags_file() as text:
        options = [*input_options(video), "-f", "ffmetadata", "pipe:1"]
        worked, report = watch_ffmpeg(ffmpeg, options, stdout=text)
        text.seek(0)
        return text.read() if worked else None, report


def choose_track(ffmpeg, video, report):
    """Return the number of the audio track to save, or None if ffmpeg may choose."""
    choices = report.choices()
    if len(report.tracks) < 2 or not choices:
        return None
    options = [*input_options(video), "-vn", "-t", "0", "-f", "null", "-"]
    used = watch_ffmpeg(ffmpeg, options)[1].used
    # iPhones can put a spatial track that ffmpeg cannot read first
    if report.unreadable and (used is None or used in report.unreadable):
        return min(choices)
    return sorted(report.tracks).index(used) + 1 if used in report.tracks else None


def sound_start(ffmpeg, video, options):
    """Return the second at which the sound starts, counted from the start of the video."""
    options = [*input_options(video), *options, "-vn", "-af", "ashowinfo", "-frames:a", "1", "-f", "null", "-"]
    return watch_ffmpeg(ffmpeg, options)[1].start or 0


def run_ffmpeg(ffmpeg, video, output, options, progress, tags=safe_tags(b"")):
    """Convert a video. Return whether it worked, and a Report."""
    with tags_file(tags) as text:
        options = [
            *input_options(video), "-f", "ffmetadata", "-i", "pipe:0",
            "-map_metadata", "1", "-map_chapters", "1", *options, "-vn", f"file:{output}",
        ]
        return watch_ffmpeg(ffmpeg, options, progress, stdin=text)


def watch_ffmpeg(ffmpeg, options, progress=None, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL):
    """Run ffmpeg to the end. Return whether it worked, and a Report."""
    report = Report()
    command = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-y"]
    command += ["-loglevel", "level+info", "-progress", "pipe:2", *options]
    # Stopping while ffmpeg starts would leave it running, so wait for it
    stop.held = True
    try:
        process = subprocess.Popen(
            command,
            stdin=stdin,
            stdout=stdout,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "AV_LOG_FORCE_NOCOLOR": "1"},
        )
    except BaseException:
        stop.release()
        raise
    with process:
        try:
            stop.release()
            for line in process.stderr:
                percent = report.read(line.rstrip())
                if percent is not None and progress:
                    progress(percent)
        except BaseException:
            process.kill()
            raise
    return process.returncode == 0, report


def move(partial, output, force):
    """Give the finished MP3 its name. Without force, never replace a file."""
    if force:
        os.replace(partial, output)
        return
    if os.name == "nt":  # never replaces a file, on any disk
        os.rename(partial, output)
        return
    try:
        os.link(partial, output)  # fails if output exists, in one step
    except FileExistsError:
        raise
    except OSError:  # a disk without hard links, such as exFAT
        open(output, "x").close()
        try:
            os.replace(partial, output)
        except BaseException:
            os.unlink(output)  # the empty file made above
            raise


def write_to_disk(path):
    """Wait until the disk has the file, so that a power cut cannot empty it."""
    try:
        with open(path, "rb+") as file:
            os.fsync(file.fileno())
    except OSError as error:  # some network drives cannot do this
        if error.errno in (errno.EIO, errno.ENOSPC, errno.EDQUOT):
            raise ConversionError(f"cannot save the MP3 ({error.strerror})") from error


def remove_leftovers(folder):
    """Delete old temporary files of runs that were killed."""
    try:
        entries = list(os.scandir(folder))
    except OSError:  # a new folder, or one that may not be read
        return
    for entry in entries:
        if re.fullmatch(r"\.mp4-to-mp3-[0-9a-f]{8}\.mp3", entry.name):
            try:
                age = time.time() - entry.stat(follow_symlinks=False).st_mtime
                if entry.is_file(follow_symlinks=False) and age > LEFTOVER_AGE:
                    os.unlink(entry.path)
            except OSError:
                pass


def cut_off(video):
    """Whether the end of an MP4 or AVI file is missing. ffmpeg does not always say so."""
    with open(video, "rb") as file:
        size = file.seek(0, os.SEEK_END)
        file.seek(0)
        start = file.read(12)
        if start[:4] == b"RIFF" and start[8:] == b"AVI ":
            stated = int.from_bytes(start[4:8], "little")  # some writers count 8 bytes too many
            return size < stated < 0xFFFFFFFF
        if start[4:8] not in MP4_BOXES:
            return False
        at = 0
        while at < size:
            file.seek(at)
            header = file.read(16)
            if len(header) < 8:
                return header[0] == 0 and any(header)  # not for a line break or padding
            length = int.from_bytes(header[:4], "big")
            if header[4:8] not in MP4_BOXES or length == 0:  # 0: up to the end
                return False
            if length == 1:
                length = int.from_bytes(header[8:16], "big")
            if length < 8:
                return False
            at += length
        return at > size


def convert(ffmpeg, video, output, track, quality, force, progress):
    """Write the sound of video to output. Return a Report."""
    try:
        end_missing = cut_off(video)
    except OSError as error:
        if os.path.exists(video) and not os.path.isfile(video):
            raise ConversionError("this is not an ordinary file. Save the video to disk first") from error
        raise ConversionError(f"cannot read it ({error.strerror or error})") from error

    # Write to a temporary file so that a failed or interrupted conversion
    # never leaves a broken MP3 or damages an existing one. A new name each
    # time: a leftover that could not be deleted may be a second name of an MP3.
    holding = False
    partial = output.with_name(f".mp4-to-mp3-{os.urandom(4).hex()}.mp3")
    try:
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            partial.touch(exist_ok=False)
        except OSError as error:
            raise ConversionError(
                f"cannot write to the folder {output.parent} ({error.strerror})"
            ) from error
        text, report = read_tags(ffmpeg, video)
        number = track or choose_track(ffmpeg, video, report)
        options = ["-map", f"0:a:{number - 1}"] if number else []
        start = sound_start(ffmpeg, video, options) if b"\n[CHAPTER]\n" in (text or b"") else 0
        options += QUALITY[quality]
        surround = set(sorted(report.tracks)[number - 1:number] if number else report.tracks) & report.surround
        limited = options + LIMITER
        tags = safe_tags(text or b"", start)
        worked, report = run_ffmpeg(ffmpeg, video, partial, limited if surround else options, progress, tags)
        if worked and surround and report.written < 0.2:  # is there only the added silence?
            worked, report = run_ffmpeg(ffmpeg, video, partial, options, progress, tags)
        elif worked and report.turned_surround and not surround:
            worked, report = run_ffmpeg(ffmpeg, video, partial, limited, progress, tags)
        holding = stop.held = True  # from here on, finish before stopping
        choices = report.choices()
        if not worked:
            if not report.opened and not report.error:
                raise ConversionError(
                    "ffmpeg stopped before it read the video. If you installed "
                    "ffmpeg yourself, it may be older than version 4"
                )
            if not report.opened:
                raise ConversionError(
                    "this file cannot be read as a video. It may be damaged, "
                    "only partly downloaded, or of a type this tool does not support"
                )
            if not choices:
                readable = " that can be read" if report.tracks else ""
                raise ConversionError(f"this video has no audio track{readable}")
            if track and track not in choices:
                problem = f"there is no track {track}"
                if track <= len(report.tracks):
                    problem = f"ffmpeg cannot read track {track}"
                raise ConversionError(f"{problem}, only {list_tracks(report)}")
            raise ConversionError(f"ffmpeg could not convert it ({report.error or 'it stopped unexpectedly'})")
        # ffmpeg 6.0 and older report success when the disk is full at the very end
        if re.match("Error (writing trailer|closing file)", report.error or ""):
            raise ConversionError(f"ffmpeg could not save the MP3 ({report.error})")
        if report.silent or partial.stat().st_size == 0:
            raise ConversionError(
                "no sound could be read. The video may be damaged or only partly downloaded"
            )
        if end_missing and not report.error:
            report.error = "the end of the file is missing"
        if text is None and not report.error:
            report.error = "its title and other tags could not be read"
        write_to_disk(partial)
        try:
            move(partial, output, force)
        except FileExistsError as error:
            raise ConversionError(
                f"{output} already exists (--force replaces it)"
            ) from error
        except PermissionError as error:  # Windows, while a player has it open
            raise ConversionError(
                f"cannot replace {output}. It may be locked, or open in another program"
            ) from error
    finally:
        try:
            partial.unlink(missing_ok=True)
        except OSError:  # Windows, if ffmpeg has not quite ended
            pass
        if holding:
            stop.release()
    return report


def list_tracks(report):
    """Describe the audio tracks, for example "2 audio tracks: 1 (eng), 2 (fra)"."""
    names = [
        f"{number} ({language})" if language and language != "und" else str(number)
        for number, language in report.choices().items()
    ]
    return f"{len(names)} audio track{'s' * (len(names) > 1)}: {', '.join(names)}"


def print_notes(video, report, track):
    if report.error:
        print(f"Warning: {video} may be damaged: {report.error}", file=sys.stderr)
    if len(report.choices()) > 1 and report.used in report.tracks and not track:
        saved = sorted(report.tracks).index(report.used) + 1
        print(
            f"Note: {video} has {list_tracks(report)}. Saved track {saved}. "
            "To choose another, add --track NUMBER",
            file=sys.stderr,
        )


def track_number(text):
    if not re.fullmatch("[1-9][0-9]{0,2}", text):
        raise argparse.ArgumentTypeError(f"{text} is not a track number like 1 or 2")
    return int(text)


def parse_arguments():
    parser = argparse.ArgumentParser(
        prog="mp4-to-mp3",
        usage="%(prog)s [options] PATH [PATH ...]",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, metavar="PATH", help="a video, or a folder of videos"
    )
    parser.add_argument(
        "-o", "--output", type=Path, metavar="FOLDER",
        help="where to save the MP3s (default: next to each video)",
    )
    parser.add_argument(
        "-f", "--force", action="store_true", help="replace MP3s that already exist"
    )
    parser.add_argument(
        "--quality", choices=QUALITY, default="normal",
        help="normal (default), or high for larger files",
    )
    parser.add_argument(
        "--track", type=track_number, metavar="NUMBER",
        help="which audio track to save, if there are several",
    )
    arguments = parser.parse_args()

    output = arguments.output
    # os.path, unlike Path, does not raise for a folder that may not be opened
    if output and not os.path.isdir(output):
        if stray_quote(output):
            parser.error("-o: remove the backslash before the closing quote")
        if os.path.exists(output):
            parser.error(f"-o needs a folder, and {output} is a file")
        if output.suffix.lower() == ".mp3":
            parser.error(f"-o needs a folder, not a file name: {output}")
    if not arguments.paths:
        if not os.path.isdir(INPUT_DIRECTORY):
            parser.error('give a video or a folder, for example: mp4-to-mp3 "My holiday.mp4"')
        arguments.paths = [INPUT_DIRECTORY]
        if output is None:
            arguments.output = OUTPUT_DIRECTORY
            arguments.force = True
    return arguments


def run():
    arguments = parse_arguments()

    import imageio_ffmpeg  # Slow to load, and --help does not need it

    try:
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except RuntimeError:
        sys.exit("No bundled ffmpeg for this system. Install ffmpeg and try again.")

    live = LiveLine()
    saved = failed = skipped = damaged = 0
    written = set()  # paths and identity of every MP3 made in this run
    spellings = {}  # their names, by path without regard to capitals

    tidied = set()  # folders without old temporary files

    def fail(path, error):
        nonlocal failed
        failed += 1
        live.clear()
        print(f"Failed: {path}: {error}", file=sys.stderr)

    videos = []
    for path in arguments.paths:
        before = failed
        try:
            videos += find_videos(path)
        except ConversionError as error:
            fail(path, error)
        except OSError as error:
            fail(path, f"cannot open it ({error.strerror})")
        last_failed = failed > before
    together = " ".join(map(str, arguments.paths))
    if failed and len(arguments.paths) > 1 and os.path.exists(together):
        print(f'Names with spaces need quotes: "{together}"', file=sys.stderr)
    elif last_failed and videos and not arguments.output and (
        arguments.paths[-1].suffix.lower() == ".mp3" or os.path.isdir(arguments.paths[-1])
    ):
        print(
            "The MP3 gets the name of the video. To choose its folder, add -o FOLDER",
            file=sys.stderr,
        )

    ending = f".track{arguments.track}.mp3" if arguments.track else ".mp3"
    for number, video in enumerate(videos, 1):
        output = (arguments.output or video.parent) / f"{video.stem}{ending}"
        before = f"Converting {number} of {len(videos)}: " if len(videos) > 1 else "Converting "
        try:
            # os.path, unlike Path, does not raise for a folder that may not be opened
            if os.path.exists(output):
                if (
                    output in written
                    or identity(output) in written
                    or same_but_for_case(output, spellings)
                ):
                    raise ConversionError(
                        f"{output} was already made in this run. Rename this "
                        "video, or save it in another folder with -o"
                    )
                if identity(output) == identity(video):
                    raise ConversionError("this is already an MP3")
                if not arguments.force:
                    if os.path.isfile(output) and not os.path.getsize(output):
                        raise ConversionError(f"{output} exists but is empty (--force replaces it)")
                    skipped += 1
                    live.clear()
                    print(f"Skipped: {output} already exists (--force replaces it)", flush=True)
                    continue
            if output.parent not in tidied:
                tidied.add(output.parent)
                remove_leftovers(output.parent)
            live.show(before, video.name)
            report = convert(
                ffmpeg, video, output,
                arguments.track, arguments.quality, arguments.force,
                lambda percent: live.show(before, video.name, f"  {percent:.0f}%"),
            )
            written |= {output, identity(output)}
            spellings.setdefault(fold(output), set()).add(output.name)
        except ConversionError as error:
            fail(video, error)
            continue
        except BrokenPipeError:
            raise
        except OSError as error:
            fail(video, error.strerror or error)
            continue
        finally:
            live.clear()
        saved += 1
        damaged += bool(report.error)
        print(f"Saved: {output}", flush=True)
        print_notes(video, report, arguments.track)

    if len(videos) > 1:
        print(f"Done: {saved} saved, {skipped} skipped, {failed} failed", file=sys.stderr)
    return 1 if failed else 3 if damaged else 0


def main():
    # Never crash on a file name the terminal cannot display
    for stream in (sys.stdout, sys.stderr):
        if stream:  # None if the caller closed it
            stream.reconfigure(errors="backslashreplace")
    # Closing the terminal or stopping the program cleans up like Ctrl-C does
    handled = []
    for name in ("SIGINT", "SIGHUP", "SIGTERM", "SIGBREAK"):
        number = getattr(signal, name, None)  # not every system has them all
        if number and signal.getsignal(number) in (signal.SIG_DFL, signal.default_int_handler):
            signal.signal(number, stop.signal)
            handled.append(number)
    try:
        try:
            sys.exit(run())
        finally:
            for number in handled:  # Python would show an error while it ends
                signal.signal(number, signal.SIG_DFL)
            # Python itself would end with 120 if this fails later
            for stream in (sys.stdout, sys.stderr):
                if stream:
                    stream.flush()
    except KeyboardInterrupt:
        sys.exit(130)
    except OSError as error:  # the messages cannot be written any more
        nowhere = os.open(os.devnull, os.O_WRONLY)
        os.dup2(nowhere, 1)
        if not isinstance(error, BrokenPipeError):
            try:
                print(f"Stopped: {error.strerror}", file=sys.stderr, flush=True)
            except OSError:
                pass
        os.dup2(nowhere, 2)  # for example: mp4-to-mp3 Videos | head
        sys.exit(1)


if __name__ == "__main__":
    main()
