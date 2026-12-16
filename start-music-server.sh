#!/bin/bash

source "$HOME/music-web-env/bin/activate"

cd "$HOME/personal-music-server"

python "$HOME/personal-music-server/music-web.py"
