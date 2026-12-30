# Installing Crissa

This page is for a person installing Crissa on their own computer. The short version is in the
[README](../README.md#install); this page says what each step does.

## What you need

- **Linux on x86-64.** The kit is built and tested there. (Some parts carry macOS code paths; they are not tested
  for this release.)
- **A microphone and speakers**, and a desktop session (Crissa lives on your desktop's background).
- **Disk space** for the download, the library and the parts Setup fetches. The drawn head's model alone is about
  7 GB.
- **For Render (optional):** an NVIDIA graphics card, `git` on this computer, and about 36 GB of free disk under
  `~/.crissa/render` (the runner about 6 GB, the image model about 30 GB). Nothing is fetched until you press the button
  and tick the licence.
- **An agent to think for Crissa**: any server that speaks the OpenAI chat-completions API, on this computer or
  elsewhere. See [Choose the brain](../README.md#choose-the-brain).
- **For the drawn head**: an NVIDIA graphics card with at least 12 GB of its memory free while Setup runs its test.
  Without one Crissa wears the painted mouth, which needs no graphics card.

## 1. Download and check

From this repository's Releases page, take `crissa-<version>-linux-x86_64.tar.gz` and its `.sha256`, then:

    sha256sum -c crissa-<version>-linux-x86_64.tar.gz.sha256
    tar -xzf crissa-<version>-linux-x86_64.tar.gz
    cd crissa-<version>

The download carries the code and the library: the films, the mouth pictures, Crissa's stall films, and Crissa's and Lila's
voice clips.

## 2. `./install.sh`

In order, it:

1. finds [uv](https://docs.astral.sh/uv/), or fetches it into `~/.local/bin` with uv's own installer (no sudo; your
   shell files are left alone). With no network and no uv it stops and prints the link;
2. checks the library is in place (`display/crissa-poses/inventory.json`);
3. makes a Python 3.12 environment in `.venv` inside this folder and installs the requirements of the Wall and of the
   voice, face-check and feed modules. On Linux it also installs the Wall's Qt glass (PySide6, about 251 MB, from
   PyPI unmodified, pinned with sha256; needs glibc 2.34 or newer, Ubuntu 22.04 or later; on Arm 2.39); `./install.sh --no-qt` leaves it out and the Wall is the Tk glass;
4. runs each module's own first-use step (`--install`): the face check, presence, Voice ID, the ear, the speech-to-text,
   the voices, the voice picker and the render module. Models are fetched on this computer from their own projects and
   checked by sha256;
5. installs Crissa's knowledge lane (what Crissa's `recall` reads: this kit's docs, the release's docs, and the folders you approve
   in Setup): its own small environment from a hash lock (about 156 MB of packages) and one embedding model (about
   487 MB, checked by sha256), fetched once. Without the model it runs on keywords;
6. copies Crissa's phone loops to `~/.crissa/phone/packs` when the download carries them.

It keeps no download cache (`PIP_NO_CACHE_DIR=1`, `UV_NO_CACHE=1`), so a second run downloads again. Nothing outside
this folder, `~/.crissa`, `~/.local/bin` and the shared model folder `~/.local/share/crissa-models` is written. Render's optional fetches, if
you press them, go under `~/.crissa/render`.

## 3. First start: Setup

    .venv/bin/python scripts/crissa.py

The first start opens Setup in Crissa's own browser window (Crissa's own profile under `~/.crissa`, never your browser's).
Lila, Crissa's Setup guide, walks you through it. The steps, in order:

| step | what happens |
|---|---|
| **Connect an agent** | the address, key and model of your agent. Kinds fill the form for a server on this computer, Claude (Anthropic's OpenAI-compatible endpoint) or xAI. The key is stored in `~/.crissa/agent.json` (readable by you only) and never follows a changed address. |
| **The machine check** | with your permission, a timed check of this computer: the speech-to-text and Crissa's voices, then the face. **The voice** is picked from the hardware (see below). **The face**: on an NVIDIA card with room, Setup times the drawn head on your card. Where the card passes, it fetches the drawn head's model (about 7 GB, every file checked by sha256), then draws Crissa **warm starts** (the first moments of every start picture, drawn once and kept under `~/.crissa/flashhead/warm-starts/`: 66 pictures in 50 s on the reference desktop; they make the first picture of each line ready sooner, not the brain's answer), and Crissa wears the drawn head from then on. Where it does not pass, Setup says why in plain words and Crissa wears the painted mouth. |
| **Voice ID** | what Crissa should call you, then four short recordings (a count to six, facing the camera and then turned a little), so Crissa knows your voice. Your face photos are taken while you count. They stay on this computer. |
| **Face photos** | where the counts did not take them: look at the camera, then to the left. With no camera Crissa knows you by your voice. |
| **Your room** | a clock seen from above, the camera at its middle: where you sit, where the speakers are and where the door is, then the town the weather is for (Setup waits until you type it or skip it). |
| **Your files** | which folders Crissa's knowledge index may read (text files only; nothing hidden or secret-looking is read). Crissa reads nothing of yours unless you tick it here. Shown when the knowledge module is installed. |
| **Your hours** | overnight (when Crissa does Crissa's own work) and quiet hours (when Crissa's announcements keep quiet). |

Cancel at any step keeps nothing, and Setup runs again at the next start. After Setup the Wall is your desktop's
background, and the same command starts Crissa.

### The voice, beside each face

| The face | The voice | why |
|---|---|---|
| drawn head | Pocket TTS, on the processor | the card is left to draw the face |
| painted mouth, with an NVIDIA card with 6 GB free | Chatterbox-Turbo, on the card | the painted mouth runs on the processor |
| painted mouth, no card | Pocket TTS on the processor (4 GB of memory); else Kokoro; else text on screen | |

A voice you name yourself is kept. In this release, when one line of Crissa's falls back from the drawn head to the
painted mouth in the middle of a conversation, that line keeps Pocket: the voice changes only with the face Setup
chose.

## Starting, stopping, starting at login

- Start: `.venv/bin/python scripts/crissa.py`. Setup installs a user service at its end, so Crissa starts again after a
  crash. Setup's last step asks **Start Crissa when this computer turns on** (on a Mac: when you log in); the box starts
  ticked. Left ticked, Crissa starts at power-on and the window opens when you log in; unticked, Crissa starts only when you
  start Crissa. Change it later from the Control Panel, or `CRISSA_LOGIN=1` / `0`. A service installed by hand
  (`--service install`) without Setup is not started at login unless you choose it.
- The service: `.venv/bin/python scripts/crissa.py --service status`, `--service install`, `--uninstall`.
- Your brain, if it runs on this computer: start it AFTER Crissa's face is ready. A brain server takes the card memory
  that is free when it starts, so one started first can leave the drawn head no room. Name its start command in
  `~/.crissa/brain-start.json` (`{"command": ["docker", "start", "my-brain"]}`) and stop it starting by itself at boot
  (for Docker: `docker update --restart=no my-brain`); Crissa then runs that command once at each start, when the face
  reports ready and the brain does not answer yet. With no command named Crissa starts nothing, and Crissa's log says so if the
  brain was up first. A brain on another computer is never started from here.
- More than one brain on this computer: store how each one is started and stopped, once, in `~/.crissa/brain-roads.json`
  (`.venv/bin/python lib/crissa_brain_roads.py set qwen4 --start "docker start my-qwen4" --stop "docker stop -t 20 my-qwen4"`,
  then `boot qwen4` for the brain a boot starts; `show` prints the file, `adopt qwen4` copies the command of
  `brain-start.json` in). The Control Panel's brain card shows the stored commands and what a press of Switch would run.
  Nothing is run from the file until `CRISSA_BRAIN_SWAP_ROAD=1` (docs/CONFIGURATION.md); `brain-start.json` keeps working
  as before.
- What would start, and every switch it read: `.venv/bin/python scripts/crissa.py --plan`.
- Crissa's dock entry: `.venv/bin/python scripts/crissa.py --dock status | install | remove`.
- Ctrl-C (or stopping the service) stops every part of Crissa together.

## Where things live

| where | what |
|---|---|
| this folder | the code, the library, `.venv` |
| `~/.crissa/agent.json` | your agent's address, key and model |
| `~/.crissa/tuning.local.json` | your own settings ([CONFIGURATION.md](CONFIGURATION.md)) |
| `~/.crissa/flashhead/` | the drawn head's settings (`service.json`), its model and its warm starts |
| `~/.crissa/render/` | Render's runner and image model, if you fetched them (delete the folder to remove them) |
| `~/.crissa/memory/` | what Crissa remembers, documents you gave Crissa, Crissa's day notes |
| `~/.crissa/logs/` | one log per part of Crissa (`launcher.log`, `bridge.log`, ...) |

## Removing Crissa

    .venv/bin/python scripts/crissa.py --uninstall
    .venv/bin/python scripts/crissa.py --dock remove

then delete this folder, and `~/.crissa` if you want Crissa's settings, memories and voice prints gone too.

## From a clone instead of the download

See [DEVELOPING.md](DEVELOPING.md): the repository holds the code only, and `scripts/get-library.sh <version>` fetches
the library from the matching release.
