
# Personal Music Server

A personal music server built with Jellyfin, Tailscale, and a phone-controlled music downloader.

## Features

- Stream your personal music library using Jellyfin.
- Access your music remotely through Tailscale.
- Use a phone-friendly web page to submit authorized video URLs for audio downloads.
- Download audio in MP3 format.
- View download progress, speed, and estimated time remaining.

## Project Files

- `music-web.py` – Flask web server for the phone interface.
- `music-downloader.sh` – Terminal-based downloader.
- `start-music-server.sh` – Script to start the web server.
- `.gitignore` – Excludes downloaded media and private files.

## Requirements

- Linux
- Python 3
- Flask
- yt-dlp
- Deno
- Jellyfin
- Tailscale
- FFmpeg

## Security

- Use Tailscale for private remote access.
- Do not expose the downloader web server directly to the public internet.
- Do not configure router port forwarding for the downloader.
- Keep your access key and private server details secret.
- Never upload passwords, private keys, or personal media.

## Usage

Start the downloader server using:

```bash
./start-music-server.sh
```

Open the private server address on a device connected to your Tailscale network.

Only download audio that you own or have permission to download.

## License

MIT
