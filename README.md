# BetterTube

A distraction-free, YouTube-only desktop browser for study use, built with Python and Qt (PySide6 WebEngine).

It opens YouTube and nothing else, removes Shorts and recommendations, and can keep working while YouTube is blocked for every other browser on the PC.

## Features

- **YouTube only** – the window can navigate to YouTube and the Google sign-in pages. Every other site is refused.
- **No Shorts** – Shorts shelves, tabs, menu entries and links are hidden, and Shorts URLs bounce back to Home.
- **No recommendations** – the home feed, the "up next" sidebar, end-of-video suggestions, extra shelves in search results and Trending/Explore are removed. Autoplay-next is kept off.
- **Channel block list** – channels listed in `config.py` are blocked and hidden from search results, subscriptions and playlists.
- **Hosts-file bypass** – if YouTube is blocked in the Windows hosts file, BetterTube still works while Firefox, Chrome and Edge stay blocked.
- **Kept on purpose** – search, Subscriptions, Playlists, History, playlist panels on watch pages, fullscreen, and a sign-in that persists between runs.

## Requirements

- Windows 10 or 11
- Python 3.9 or newer on `PATH`

## Run from source

Double-click `run.bat`. The first run creates a local `.venv` and installs PySide6; later runs start straight away.

Manually:

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python bettertube.py
```

Shortcuts: `Alt+Left` / `Alt+Right` back and forward, `F5` reload, `Alt+Home` home, `Ctrl+L` focus the search box. The search box accepts search terms or a pasted YouTube link.

## Configuration

All settings live in `config.py`. Restart the app after editing.

```python
BLOCKED_CHANNELS = [
    "@SomeChannel",                             # handle (most reliable)
    "https://www.youtube.com/@AnotherChannel",  # pasted channel link
    "UCxxxxxxxxxxxxxxxxxxxxxx",                 # channel ID
    "Some Channel Name",                        # exact display name, not case-sensitive
]

BYPASS_HOSTS_FILE = True
```

| Setting | What it does |
| --- | --- |
| `BLOCKED_CHANNELS` | Channels to block. Their pages and videos are refused and they are hidden from listings. A display name must match exactly and also hides any other channel with the same name, so prefer handles. |
| `BYPASS_HOSTS_FILE` | `True` (default): keep working when YouTube is blocked in the hosts file. `False`: obey the hosts file like any other browser. |

If `config.py` has a typo, the app still starts, ignores the settings and shows the error in the status bar.

## Blocking YouTube everywhere else

To make BetterTube the only way to reach YouTube on a PC, add these lines to `C:\Windows\System32\drivers\etc\hosts` (needs admin rights), then restart the other browsers:

```
127.0.0.1 youtube.com
127.0.0.1 www.youtube.com
127.0.0.1 m.youtube.com
127.0.0.1 youtu.be
```

The hosts file has no wildcards, so each name needs its own line.

At startup BetterTube checks whether these names resolve to a dead address. For any that do, it looks up the real address from a public DNS server (Cloudflare or Google) and gives it to its own browser engine only. The hosts file is never modified. If the lookup fails, for example on a network that blocks outside DNS, a message appears in the status bar and YouTube will not load.

## Build the .exe

Double-click `build.bat`. It installs PyInstaller into `.venv` and produces:

```
dist\BetterTube\BetterTube.exe
dist\BetterTube\_internal\
```

- The exe and `_internal` must stay together. Copy or zip the whole `dist\BetterTube` folder to move it. It is large (several hundred MB) because the browser engine is bundled.
- `config.py` is **compiled into the app**. The packed app reads no settings file, so the block list cannot be changed by editing a file. To change it, edit `config.py` here and build again.
- `icon.ico` is used for the exe, the window and the taskbar. Replace it and rebuild to change the icon.
- `build.bat --onefile` builds a single `dist\BetterTube.exe` instead. It starts more slowly because it unpacks itself on every launch.

Give end users only the `dist\BetterTube` folder, not this project folder.

## Project layout

| File | Purpose |
| --- | --- |
| `bettertube.py` | The app |
| `config.py` | Settings: blocked channels, hosts-file bypass |
| `run.bat` | Set up `.venv` and run from source |
| `build.py`, `build.bat` | Pack the app with PyInstaller |
| `icon.ico` | App icon |
| `requirements.txt` | Python dependencies |

## Limitations

- **Hiding rules can go stale.** They depend on YouTube's page structure. If Shorts or recommendations reappear after a YouTube redesign, update the selectors in `HIDE_CSS` near the top of `bettertube.py`.
- **Blocked videos flash briefly.** A video from a blocked channel is detected about a second after its page loads, then redirected to Home.
- **Google sign-in** can reject embedded browsers. The app hides the Qt marker from its user agent, which usually works but is not guaranteed.
- **Codecs.** The pip build of Qt WebEngine has no H.264. Most videos play in VP9 or AV1; an occasional one may not play.
- **No ad blocking.**
- **Not tamper-proof.** Compiling the settings in stops casual editing. A technical user could still unpack the exe, and anyone with admin rights can edit the hosts file. For a real lock, the end user needs a Windows account without admin rights.
