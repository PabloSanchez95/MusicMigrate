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

### Apple Music to Spotify setup

Provide your own `Library.xml` export in the `apple_music/` folder before
migrating your Apple Music library to Spotify.

1. In the Music app on your Mac, choose **File → Library → Export Library**.
   Save the export as `apple_music/Library.xml`.
   [Apple's export instructions](https://support.apple.com/en-ie/guide/music/-mus27cd5060f/mac)
2. From the repository root, generate `apple_music/library_tracks.json`.

   ```sh
   make run COMMAND=export-apple-music
   ```

3. From the repository root, migrate your library to Spotify.

   ```sh
   make run COMMAND=apple-music-library
   ```

The migration reads `apple_music/library_tracks.json`. Git ignores the original
export and the converted file.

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

# Exercise Spotify search with the hardcoded test track
venv/bin/python app.py test-spotify-search

# Migrate tracks under Library in the Apple Music JSON export
venv/bin/python app.py apple-music-library

# Migrate every playlist in the Apple Music JSON export
make run COMMAND=apple-music-playlists
```

Apple Music tracks that cannot be migrated are written to
`spotify/apple_music_unmigrated_tracks.json`.

Playlist migration checks the Spotify playlists you own for a name match,
ignoring capitalization and surrounding spaces. After one confirmation per
playlist, it appends missing tracks to the existing playlist or creates a new
private playlist. If multiple owned playlists share the name, it skips that
playlist. Spotify may ask you to authorize playlist editing again.

Library migration and updates to existing playlists skip tracks with the same
Spotify track identifier or ISRC (International Standard Recording Code). If a
recording code is missing, it compares the title and artists and allows up to
two seconds of duration difference. This comparison ignores remaster labels
and preserves labels like “Live” and “Remix”. If the track details match but
both recording codes differ, the corresponding unmigrated-tracks report lists
the conflict for review.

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
matching rules (`matching.py`), and orchestration (`app.py`). API
clients can be injected, so behavior can be tested without live accounts.

Spotipy 2.26 or newer uses Spotify’s current playlist item routes and supports
creating playlists for the authenticated user. Playlist items may wrap a song
under `item` or the older `track` key. [Spotify’s playlist changes](https://developer.spotify.com/documentation/web-api/references/changes/february-2026)
