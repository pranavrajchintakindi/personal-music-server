#!/bin/bash

# Personal Music Downloader
DOWNLOAD_DIR="/srv/music"

echo "================================"
echo "     PERSONAL MUSIC DOWNLOADER"
echo "================================"

read -rp "Paste an authorized video URL: " URL

if [ -z "$URL" ]; then
    echo "No URL entered."
    exit 1
fi

~/.local/bin/yt-dlp \
    --extract-audio \
    --audio-format mp3 \
    --audio-quality 0 \
    --no-playlist \
    --output "$DOWNLOAD_DIR/%(title)s.%(ext)s" \
    "$URL"

echo ""
echo "Download finished!"
echo "Your music folder: $DOWNLOAD_DIR"
