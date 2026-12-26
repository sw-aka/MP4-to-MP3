# MP4 to MP3

Save the sound of a video as an MP3, by typing one command in a terminal.
Everything runs on your computer: your files are not uploaded anywhere.

![Terminal: converting one video with a live percentage, then a folder of three videos into a Music folder](docs/demo.gif)

## Install

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), a
   program that installs command line tools.
2. Install [Git](https://git-scm.com/downloads), which uv uses for the download.
   On a Mac, `xcode-select --install` does this.
3. Open a new window of your terminal (Terminal on a Mac, PowerShell on
   Windows), paste this and press Enter:

```bash
uv tool install git+https://github.com/sw-aka/MP4-to-MP3
```

If the terminal then cannot find `mp4-to-mp3`, run `uv tool update-shell` and
open another new window.

With [pipx](https://pipx.pypa.io/), use `pipx install` and `pipx ensurepath`.

To convert one file without installing the tool:

```bash
uvx --from git+https://github.com/sw-aka/MP4-to-MP3 mp4-to-mp3 video.mp4
```

## Use

Type `mp4-to-mp3` and a space, drag a video from its folder into the terminal
window, and press Enter. The MP3 is saved next to the video.

You can also type names. The terminal looks for them in the folder it is in:

```bash
mp4-to-mp3 "My holiday.mp4" interview.mp4
```

Names with spaces need quotes. To convert every video in the folder `Videos` and
save the MP3s in the folder `Music`:

```bash
mp4-to-mp3 Videos -o Music
```

- It reads MP4, M4V, MOV, MKV, WebM and AVI videos. Subfolders are not searched.
- Titles, artists, chapters and other music tags are kept, also a date. Comments
  and everything else that phones and cameras store in a video, such as the GPS
  position, the phone model and the time of day, are left out of the MP3.
- An MP3 that already exists is skipped. Add `--force` to replace it.
- If one file fails, the others are still converted.
- Your videos are never changed.

| Option | What it does |
|---|---|
| `-o FOLDER` | Saves the MP3s in this folder. |
| `-f`, `--force` | Replaces MP3s that already exist. |
| `--quality high` | Loses less of the sound, in larger files. Without it, most stereo MP3s are 128 kbps. |
| `--track 2` | Saves the second audio track, for example another language, as `video.track2.mp3`. |

If a video has several audio tracks, the tool saves one and lists them all.

For scripts: the exit code is 0 if everything was saved or skipped, 1 if
something failed, 2 for a wrong command, 3 if everything was saved but a video
may be damaged and its MP3 cut short, and 130 if it was stopped. Not all damage
is noticed, so listen to an MP3 before you delete its video.

## Requirements

- macOS, Windows or Linux
- Python 3.9 or newer (uv downloads it for you if you have none)

You do not need to install ffmpeg. The conversion is done by a copy of
[ffmpeg](https://ffmpeg.org) that comes with the
[imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) package, a download
of about 20 to 70 MB. On systems that package has no ffmpeg for, such as Alpine
Linux, install ffmpeg yourself and it will be used instead.

## Run from a copy of the repository

```bash
git clone https://github.com/sw-aka/MP4-to-MP3.git
cd MP4-to-MP3
uv run --no-project --with-requirements requirements.txt main.py
```

With no file names, this converts every video in `INPUT_VIDEOS` and saves the
MP3s in `OUTPUT_AUDIO`, replacing any from an earlier run.

## Update or uninstall

- Update: `uv tool upgrade mp4-to-mp3`
- Uninstall: `uv tool uninstall mp4-to-mp3`

With pipx, use `pipx upgrade` and `pipx uninstall`.

## Licence

This tool is licensed under [MIT](LICENSE). It downloads two things with their
own licences: imageio-ffmpeg (BSD 2-Clause) and the ffmpeg program inside it
(GPL).

The example video is a clip from [Big Buck Bunny](https://peach.blender.org),
© Blender Foundation, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
