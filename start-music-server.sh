#!/bin/bash

source "$HOME/music-web-env/bin/activate"

cd "$HOME/personal-music-server"

if [ -f .env ]; then
    set -a
    source .env
    set +a
fi

python "$HOME/personal-music-server/music-web.py"
