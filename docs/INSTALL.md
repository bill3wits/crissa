# Installing Crissa

This page is for a person installing Crissa on their own computer. The short version is in the
[README](../README.md#install); this page says what each step does.

## What you need

- **Linux on x86-64.** The kit is built and tested there. (Some parts carry macOS code paths; they are not tested
  for this release.)
- **A microphone and speakers**, and a desktop session (she lives on your desktop's background).
- **Disk space** for the download, her library and the parts Setup fetches. The drawn head's model alone is about
  7 GB.
- **For Render (optional):** an NVIDIA graphics card, `git` on this computer, and about 36 GB of free disk under
  `~/.crissa/render` (the runner about 6 GB, the image model about 30 GB). Nothing is fetched until you press the button
  and tick the licence.
- **An agent to think for her**: any server that speaks the OpenAI chat-completions API, on this computer or
  elsewhere. See [Choose her brain](../README.md#choose-her-brain).
- **For the drawn head**: an NVIDIA graphics card with at least 12 GB of its memory free while Setup runs its test.
  Without one she wears the painted mouth, which needs no graphics card.

## 1. Download and check

From this repository's Releases page, take `crissa-<version>-linux-x86_64.tar.gz` and its `.sha256`, then:

    sha256sum -c crissa-<version>-linux-x86_64.tar.gz.sha256
    tar -xzf crissa-<version>-linux-x86_64.tar.gz
    cd crissa-<version>

The download carries the code and her library: her films, her mouth pictures, her stall films, and Crissa's and Lila's
voice clips.

## 2. `./install.sh`

In order, it:

1. finds [uv](https://docs.astral.sh/uv/), or fetches it into `~/.local/bin` with uv's own installer (no sudo; your
   shell files are left alone). With no network and no uv it stops and prints the link;
2. checks her library is in place (`display/crissa-poses/inventory.json`);
3. makes a Python 3.12 environment in `.venv` inside this folder and installs the requirements of the Wall and of the
   voice, face-check and feed modules. On Linux it also installs the Wall's Qt glass (PySide6, about 251 MB, from
   PyPI unmodified, pinned with sha256; needs glibc 2.34 or newer, Ubuntu 22.04 or later; on Arm 2.39); `./install.sh --no-qt` leaves it out and the Wall is the Tk glass;
4. runs each module's own first-use step (`--install`): the face check, presence, Voice ID, the ear, the speech-to-text,
   the voices, the voice picker and the render module. Models are fetched on this computer from their own projects and
   checked by sha256;
5. installs her knowledge lane (what her `recall` reads: this kit's docs, the release's docs, and the folders you approve
   in Setup): its own small environment from a hash lock (about 156 MB of packages) and one embedding model (about
   487 MB, checked by sha256), fetched once. Without the model it runs on keywords;
6. copies her phone loops to `~/.crissa/phone/packs` when the download carries them.

It keeps no download cache (`PIP_NO_CACHE_DIR=1`, `UV_NO_CACHE=1`), so a second run downloads again. Nothing outside
this folder, `~/.crissa`, `~/.local/bin` and the shared model folder `~/.local/share/crissa-models` is written. Render's optional fetches, if
you press them, go under `~/.crissa/render`.

## 3. First start: Setup

    .venv/bin/python scripts/crissa.py

The first start opens Setup in her own browser window (her own profile under `~/.crissa`, never your browser's).
Lila, Crissa's Setup guide, walks you through it. The steps, in order:

| step | what happens |
|---|---|
| **Connect an agent** | the address, key and model of your agent. Kinds fill the form for a server on this computer, Claude (Anthropic's OpenAI-compatible endpoint) or xAI. The key is stored in `~/.crissa/agent.json` (readable by you only) and never follows a changed address. |
| **The machine check** | with your permission, a timed check of this computer: her speech-to-text and her voices, then her face. **Her voice** is picked from the hardware (see below). **Her face**: on an NVIDIA card with room, Setup times the drawn head on your card. Where the card passes, it fetches the drawn head's model (about 7 GB, every file checked by sha256), then draws her **warm starts** (the first moments of every start picture, drawn once and kept under `~/.crissa/flashhead/warm-starts/`: 66 pictures in 50 s on the reference desktop; they make the first picture of each line ready sooner, not her brain's answer), and she wears the drawn head from then on. Where it does not pass, Setup says why in plain words and she wears the painted mouth. |
| **Voice ID** | what she should call you, then four short recordings (a count to six, facing the camera and then turned a little), so she knows your voice. Your face photos are taken while you count. They stay on this computer. |
| **Face photos** | where the counts did not take them: look at the camera, then to the left. With no camera she knows you by your voice. |
| **Your room** | a clock seen from above, the camera at its middle: where you sit, where the speakers are and where the door is, then the town the weather is for (Setup waits until you type it or skip it). |
| **Your files** | which folders her knowledge index may read (text files only; nothing hidden or secret-looking is read). She reads nothing of yours unless you tick it here. Shown when the knowledge module is installed. |
| **Your hours** | overnight (when she does her own work) and quiet hours (when her announcements keep quiet). |

Cancel at any step keeps nothing, and Setup runs again at the next start. After Setup her Wall is your desktop's
background, and the same command starts her.

### Her voice, beside each face

| her face | her voice | why |
|---|---|---|
| drawn head | Pocket TTS, on the processor | the card is left to draw her face |
| painted mouth, with an NVIDIA card with 6 GB free | Chatterbox-Turbo, on the card | the painted mouth runs on the processor |
| painted mouth, no card | Pocket TTS on the processor (4 GB of memory); else Kokoro; else text on screen | |

A voice you name yourself is kept. In this release, when one line of hers falls back from the drawn head to the
painted mouth in the middle of a conversation, that line keeps Pocket: the voice changes only with the face Setup
chose.

## Starting, stopping, starting at login

- Start: `.venv/bin/python scripts/crissa.py`. Setup installs a user service at its end, so she starts again after a
  crash and at login.
- The service: `.venv/bin/python scripts/crissa.py --service status`, `--service install`, `--uninstall`.
- What would start, and every switch it read: `.venv/bin/python scripts/crissa.py --plan`.
- Her dock entry: `.venv/bin/python scripts/crissa.py --dock status | install | remove`.
- Ctrl-C (or stopping the service) stops every part of her together.

## Where things live

| where | what |
|---|---|
| this folder | the code, her library, `.venv` |
| `~/.crissa/agent.json` | your agent's address, key and model |
| `~/.crissa/tuning.local.json` | your own settings ([CONFIGURATION.md](CONFIGURATION.md)) |
| `~/.crissa/flashhead/` | the drawn head's settings (`service.json`), its model and its warm starts |
| `~/.crissa/render/` | Render's runner and image model, if you fetched them (delete the folder to remove them) |
| `~/.crissa/memory/` | what she remembers, documents you gave her, her day notes |
| `~/.crissa/logs/` | one log per part of her (`launcher.log`, `bridge.log`, ...) |

## Removing her

    .venv/bin/python scripts/crissa.py --uninstall
    .venv/bin/python scripts/crissa.py --dock remove

then delete this folder, and `~/.crissa` if you want her settings, memories and voice prints gone too.

## From a clone instead of the download

See [DEVELOPING.md](DEVELOPING.md): the repository holds the code only, and `scripts/get-library.sh <version>` fetches
her library from the matching release.
