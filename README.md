# MP4 to MP3

Extract the audio from MP4 videos and save it as MP3, from the command line.
Everything runs on your computer: your files are not uploaded anywhere.

![Terminal: converting one video, then a folder of three videos into a Music folder](docs/demo.gif)

## Install

With [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv tool install git+https://github.com/sw-aka/MP4-to-MP3
```

Or with [pipx](https://pipx.pypa.io/): `pipx install git+https://github.com/sw-aka/MP4-to-MP3`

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

Convert every video in a folder, and save the MP3s in another folder:

```bash
mp4-to-mp3 Videos -o Music
```

- An MP3 that already exists is skipped. Add `--force` to replace it.
- From a folder, `.mp4`, `.m4v` and `.mov` files are converted. Subfolders are not searched.
- If one file fails, for example because it has no audio track, the others are still converted.
- Most stereo MP3s are saved at 128 kbps. Mono and low-quality audio uses less.
- If a video has several audio tracks, for example two languages, only one is saved.
- Your videos are never changed.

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

```bash
uv tool upgrade mp4-to-mp3
uv tool uninstall mp4-to-mp3
```

With pipx, use `pipx upgrade` and `pipx uninstall`.

## Licence

This tool is licensed under [MIT](LICENSE). It downloads two things with their
own licences: imageio-ffmpeg (BSD 2-Clause) and the ffmpeg program inside it
(GPL).

The example video is a clip from [Big Buck Bunny](https://peach.blender.org),
© Blender Foundation, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
