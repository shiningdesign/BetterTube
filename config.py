"""BetterTube settings. Edit this file, then restart BetterTube.

The packed .exe has these settings compiled in at build time and does not
read this file: after editing, run build.bat again.

BLOCKED_CHANNELS: channels you never want to see. Their channel pages and
videos are blocked, and they are hidden from search results, subscriptions
and playlists. Each entry can be any of:

    "@handle"                         the channel's handle (most reliable)
    "https://www.youtube.com/@handle" a pasted channel link
    "UCxxxxxxxxxxxxxxxxxxxxxx"        a channel ID
    "Channel Name"                    the exact display name (not case-sensitive)
"""

BLOCKED_CHANNELS = [
    # "@SomeChannel",
    # "https://www.youtube.com/@AnotherChannel",
    # "Some Channel Name",
]

# If YouTube is blocked for the whole PC in the Windows hosts file
# (e.g. "127.1.1.1 youtube.com"), BetterTube looks the real address up
# itself so it keeps working while Firefox/Chrome/Edge stay blocked.
# Set to False to make BetterTube obey the hosts file too.
BYPASS_HOSTS_FILE = True
