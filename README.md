# MusicMigrate

MusicMigrate transfers saved songs and playlists from Spotify to YouTube Music.
It searches YouTube Music using normalized title, artist, album, and duration
metadata, and writes a retryable report for songs it cannot migrate.

## Requirements

- Python 3.9 or newer
- A [Spotify developer application](https://developer.spotify.com/dashboard)
- An authenticated `ytmusicapi` OAuth file

## Setup

Create the virtual environment and install the pinned dependencies:

```sh
make setup
```

Add the Spotify application values to `.env`:

```dotenv
SPOTIPY_CLIENT_ID=...
SPOTIPY_CLIENT_SECRET=...
SPOTIPY_REDIRECT_URI=http://localhost:8080
```

Follow the
[ytmusicapi OAuth setup guide](https://ytmusicapi.readthedocs.io/en/stable/setup/oauth.html)
and save the generated token as `youtube_music/oauth.json`. Authentication files
are intentionally ignored by Git.

## Usage

The command is explicit about what will be changed; invoking `app.py` without a
subcommand only displays an error and does not start a migration.

```sh
# Saved songs
venv/bin/python app.py --verbose library

# All playlists
venv/bin/python app.py --verbose playlists

# Retry songs from a generated report
venv/bin/python app.py --verbose retry youtube_music/unmigrated_tracks.json
```

Maintenance commands are destructive and require confirmation:

```sh
venv/bin/python app.py clean-library --yes
venv/bin/python app.py delete-playlists --yes
```

Generated Spotify snapshots and YouTube Music unmigrated-track reports remain
local and are ignored by Git.

## Development

```sh
make format  # Format Python files
make lint    # Check formatting and style
make test    # Run the unit tests
```

The main responsibilities are separated into domain models (`models.py`), API
adapters (`spotify/spotify.py` and `youtube_music/youtube.py`), deterministic
matching rules (`youtube_music/matching.py`), and orchestration (`app.py`). API
clients can be injected, so behavior can be tested without live accounts.
