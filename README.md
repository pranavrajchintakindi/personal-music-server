# Personal Music Server

A personal music streaming, downloading and discovery project built with Jellyfin, Tailscale, Python, Flask, yt-dlp, SQLite and Deno.

## Features

### Music Server
- Stream a personal music library using Jellyfin.
- Access music remotely through Tailscale.
- Control the downloader through a phone-friendly web interface.
- Download authorized audio in MP3 format.
- View download progress, speed and estimated time remaining.
- Access the server privately without public port forwarding.

### Music Discovery
- Maintain a local music catalogue using SQLite.
- Extract available MP3 metadata without modifying audio files.
- Automatically detect new music files.
- Synchronize deleted music files with the database.
- Store track information, artist information and music origin.
- Build a taste profile from human-origin library tracks and saved feedback.
- Research live music leads with SearXNG and local Ollama analysis.
- Verify suggested song identities against MusicBrainz before recommendation.
- Rank recent releases and discovery picks, with links to research evidence.
- Keep uncertain research out of recommendations for manual review.

## Project Files

| File | Description |
|---|---|
| `music-web.py` | Flask web server and phone interface |
| `music-downloader.sh` | Terminal-based downloader |
| `start-music-server.sh` | Starts the web server |
| `music_discovery/database.py` | Creates and manages the SQLite database |
| `music_discovery/scanner.py` | Scans and synchronizes the music library |
| `.gitignore` | Excludes private and unnecessary files |

## Requirements

- Linux Mint 22.3 or Ubuntu-based Linux
- Python 3
- Flask
- Mutagen
- SQLite
- yt-dlp
- Deno
- FFmpeg
- Jellyfin
- Tailscale

## Installation Guide

### 1. Install system dependencies

```bash
sudo apt update
sudo apt install -y git curl ffmpeg python3 python3-venv
```

### 2. Clone this repository

```bash
git clone https://github.com/pranavrajchintakindi/personal-music-server.git
cd personal-music-server
```

### 3. Install yt-dlp

```bash
mkdir -p ~/.local/bin

curl -L https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp -o ~/.local/bin/yt-dlp

chmod a+rx ~/.local/bin/yt-dlp
```

Check the installation:

```bash
~/.local/bin/yt-dlp --version
```

### 4. Install Deno

```bash
curl -fsSL https://deno.land/install.sh | sh
```

Restart your Terminal or load the environment:

```bash
source ~/.bashrc
```

Check the installation:

```bash
~/.deno/bin/deno --version
```

### 5. Set up Python and Flask

```bash
python3 -m venv ~/music-web-env
source ~/music-web-env/bin/activate
pip install Flask
```

Install Mutagen for Music Discovery:

```bash
pip install mutagen
```

SQLite is included with Python through its standard `sqlite3` module.

### 6. Prepare the project files

The included startup script expects the Python server and launcher in your home directory.

Copy the files:

```bash
cp music-web.py ~/music-web.py
cp start-music-server.sh ~/start-music-server.sh
cp music-downloader.sh ~/music-downloader.sh
chmod +x ~/start-music-server.sh ~/music-downloader.sh
```

### 7. Prepare the music directory

Create the music directory:

```bash
sudo mkdir -p /srv/music
```

Configure permissions so your user can save music there and Jellyfin can read it.

### 8. Start the downloader server

```bash
~/start-music-server.sh
```

The server will display its private access key and network information in the Terminal.

Open the displayed address on a device connected to the same Tailscale network.

## Music Discovery Setup

Music Discovery uses SQLite to store track metadata and synchronizes its catalogue with the local MP3 library.

### 1. Initialize the database

From the project directory:

```bash
python3 music_discovery/database.py
```

The database is created at:

```text
data/music_discovery.db
```

The database is private and excluded from Git through `.gitignore`.

### 2. Scan the music library

Run a dry-run scan:

```bash
python3 music_discovery/scanner.py
```

The scanner previews:
- MP3 files found.
- New tracks.
- Existing tracks.
- Database records that would be deleted.

No database changes are made during a dry run.

To apply synchronization:

```bash
python3 music_discovery/scanner.py --apply
```

### 3. Automatic synchronization

Music Discovery uses a systemd user service and timer.

Configuration files:

```text
~/.config/systemd/user/music-discovery.service
~/.config/systemd/user/music-discovery.timer
```

The timer runs the scanner every five minutes.

To check the timer:

```bash
systemctl --user status music-discovery.timer
```

To inspect synchronization logs:

```bash
journalctl --user -u music-discovery.service
```

User lingering can be enabled to allow the user-level service manager to continue running after logout:

```bash
sudo loginctl enable-linger "$USER"
```

### 4. Synchronization behaviour

| Library change | Database behaviour |
|---|---|
| New MP3 added | New track record inserted |
| Existing MP3 retained | Existing record preserved |
| MP3 deleted | Corresponding local track record deleted |
| Music directory unavailable | Synchronization stopped |
| No MP3 files found | Synchronization stopped |

Deleting a track record also deletes its associated feedback through the configured foreign-key cascade.

Recommendation history is retained, with its track reference cleared when the track is deleted.

MP3 files are read only. The scanner does not modify audio files.

## Jellyfin Setup

1. Install Jellyfin on your Linux machine.
2. Complete the initial Jellyfin setup.
3. Create a music library.
4. Select `/srv/music` as the music folder.
5. Ensure the Jellyfin service can read the music files.
6. Access Jellyfin from your phone using your Tailscale network.

## Music Recommendations

Open the **Recommendations** tab to see up to **3 recent releases + 7 discovery picks**. Select **Research new discoveries** to search live results, classify them with the configured local Ollama model, and verify extracted song and artist names with MusicBrainz. Weak or uncertain identity matches are not added to the recommendation list.

Recommendations use the local library, available feedback, verified release dates, and research evidence. Use **More like this** or **Less like this** on a pick to tune future rankings and guide the next Ollama research plan for that artist; feedback stays in the local SQLite database. This changes the system's taste signals and prompts, not the Ollama model weights. **Find download** opens the existing YouTube search flow with the recommended artist and title filled in; review the returned match before starting a download. Downloads continue through the existing tagging review.

Live research requires a running SearXNG instance (default `http://127.0.0.1:8080`) and Ollama configuration through `SEARXNG_URL`, `OLLAMA_BASE_URL`, and `OLLAMA_MODEL`. If Ollama is unavailable, query planning can fall back to library-based searches, but new leads remain uncertain until local classification and MusicBrainz verification succeed.

## Tailscale Setup

1. Install Tailscale on your Linux machine.
2. Install Tailscale on your phone.
3. Sign in to the same Tailscale account on both devices.
4. Connect both devices to Tailscale.
5. Use the laptop's Tailscale IP address to access services remotely.

## Security

- Use Tailscale for private remote access.
- Do not expose the downloader directly to the public internet.
- Do not configure router port forwarding for the downloader.
- Keep your access key and private server details secret.
- Never upload passwords, private keys or personal media.
- Keep the Music Discovery database private and excluded from Git.
- Only download audio that you own or have permission to download.

## Technologies Used

- Linux Mint
- Python
- Flask
- Mutagen
- SQLite
- yt-dlp
- Deno
- FFmpeg
- Jellyfin
- Tailscale
- Git and GitHub

## Future Development

- Richer, track-level feedback history and preference controls.
- Acoustic and mood similarity features beyond evidence-grounded explanations.
- A persistent review queue for uncertain discovery leads.

## License

MIT
