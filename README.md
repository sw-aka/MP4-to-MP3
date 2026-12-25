# MP4 to MP3

Save the sound of a video as an MP3, from the command line.
Everything runs on your computer: your files are not uploaded anywhere.

![Terminal: converting one video with a live percentage, then a folder of three videos into a Music folder](docs/demo.gif)

## Install

With [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv tool install git+https://github.com/sw-aka/MP4-to-MP3
```

Or with [pipx](https://pipx.pypa.io/): `pipx install git+https://github.com/sw-aka/MP4-to-MP3`

If your terminal then says that it cannot find `mp4-to-mp3`, run
`uv tool update-shell` or `pipx ensurepath`, and open a new terminal window.

To convert one file without installing anything permanently:

```bash
uvx --from git+https://github.com/sw-aka/MP4-to-MP3 mp4-to-mp3 video.mp4
```

## Use

Convert one video. This saves `video.mp3` next to it:

```bash
mp4-to-mp3 video.mp4
```

Convert several, with quotes around names that contain spaces:

```bash
mp4-to-mp3 "My holiday.mp4" interview.mp4
```

Convert every video in a folder. Without `-o`, each MP3 is saved next to its video:

```bash
mp4-to-mp3 Videos -o Music
```

- It reads MP4, M4V, MOV, MKV, WebM and AVI videos. Subfolders are not searched.
- Titles, artists and chapters in the video are kept in the MP3.
- The GPS position that iPhones and Android phones store in a video is removed. The date and phone model can remain.
- An MP3 that already exists is skipped. Add `--force` to replace it.
- If one file fails, for example because it has no audio track, the others are still converted.
- Your videos are never changed.

| Option | What it does |
|---|---|
| `-o FOLDER` | Saves the MP3s in this folder. |
| `-f`, `--force` | Replaces MP3s that already exist. |
| `--quality high` | Makes larger files that sound better. Without it, most stereo MP3s are 128 kbps. |
| `--track 2` | Saves the second audio track, for example another language, as `video.track2.mp3`. |

If a video has several audio tracks and you do not choose one, the tool saves one
and lists the others.

For scripts: the exit code is 0 if everything was saved or skipped, 1 if
something failed, 2 for a wrong command and 130 if it was stopped.

## Requirements

- macOS, Windows or Linux
- Python 3.9 or newer (uv downloads it for you if you have none)
- [Git](https://git-scm.com/downloads), for the install commands above

You do not need to install ffmpeg. The conversion is done by a copy of
[ffmpeg](https://ffmpeg.org) that comes with the
[imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) package, a download
of about 20 to 70 MB. On systems that package has no ffmpeg for, such as Alpine
Linux, install ffmpeg yourself and it will be used instead.

## Run from a copy of the repository

```bash
git clone https://github.com/sw-aka/MP4-to-MP3.git
cd MP4-to-MP3
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

The virtual environment is needed because some systems, such as Homebrew's
Python, refuse a plain `pip install`. On Windows, use these commands instead of
the last four:

```bat
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

With no arguments, this converts every video in `INPUT_VIDEOS` and saves the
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
