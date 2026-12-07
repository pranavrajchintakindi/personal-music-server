
# Personal Music Server

A personal music streaming and downloading project built with Jellyfin, Tailscale, Python, Flask, yt-dlp and Deno.

## Features

- Stream a personal music library using Jellyfin.
- Access music remotely through Tailscale.
- Control the downloader through a phone-friendly web interface.
- Download authorized audio in MP3 format.
- View download progress, speed and estimated time remaining.
- Access the server privately without public port forwarding.

## Project Files

| File | Description |
|---|---|
| `music-web.py` | Flask web server and phone interface |
| `music-downloader.sh` | Terminal-based downloader |
| `start-music-server.sh` | Starts the web server |
| `.gitignore` | Excludes private and unnecessary files |

## Requirements

- Linux Mint 22.3 or Ubuntu-based Linux
- Python 3
- Flask
- yt-dlp
- Deno
- FFmpeg
- Jellyfin
- Tailscale

## Installation Guide

### 1. Install system dependencies

Open Terminal and run:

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

## Jellyfin Setup

1. Install Jellyfin on your Linux machine.
2. Complete the initial Jellyfin setup.
3. Create a music library.
4. Select `/srv/music` as the music folder.
5. Ensure the Jellyfin service can read the music files.
6. Access Jellyfin from your phone using your Tailscale network.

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
- Only download audio that you own or have permission to download.

## Technologies Used

- Linux Mint
- Python
- Flask
- yt-dlp
- Deno
- FFmpeg
- Jellyfin
- Tailscale
- Git and GitHub

## License

MIT
