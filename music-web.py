from flask import Flask, request, render_template_string, jsonify
import subprocess
import threading
import os
import secrets
import re
from urllib.parse import urlparse

app = Flask(__name__)

DOWNLOAD_DIR = "/srv/music"
YTDLP = os.path.expanduser("~/.local/bin/yt-dlp")
DENO = os.path.expanduser("~/.deno/bin/deno")
ACCESS_KEY = secrets.token_urlsafe(24)

lock = threading.Lock()

job = {
    "status": "idle",
    "title": "",
    "progress": 0,
    "speed": "",
    "eta": "",
    "message": "Ready for a download",
    "error": ""
}

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>My Music Downloader</title>
<style>
body {
    font-family: Arial;
    background: #151515;
    color: white;
    padding: 25px;
    max-width: 500px;
    margin: auto;
}
input, button {
    box-sizing: border-box;
    width: 100%;
    padding: 14px;
    margin: 10px 0;
    border-radius: 8px;
    font-size: 16px;
}
button {
    background: #38a169;
    color: white;
    border: none;
}
.bar {
    background: #444;
    height: 12px;
    border-radius: 10px;
    overflow: hidden;
}
.fill {
    background: #38a169;
    height: 100%;
    width: 0%;
    transition: width .5s;
}
.small {
    color: #aaa;
    font-size: 14px;
}
</style>
</head>
<body>

<h2>🎵 My Music Downloader</h2>

<form method="POST" action="/download">
<input type="hidden" name="key" value="{{ key }}">
<input type="url" name="url"
placeholder="Paste an authorized video URL" required>
<button type="submit">Download Audio</button>
</form>

<hr>

<h3 id="status">Ready</h3>
<p id="title" class="small"></p>

<div class="bar">
<div class="fill" id="fill"></div>
</div>

<h2 id="progress">0%</h2>
<p id="speed" class="small"></p>
<p id="eta" class="small"></p>
<p id="message">Waiting for a download...</p>

<script>
async function updateStatus() {
    try {
        const response = await fetch(
            "/status?key=" + encodeURIComponent("{{ key }}")
        );
        const data = await response.json();

        document.getElementById("status").textContent =
            data.status.toUpperCase();

        document.getElementById("title").textContent =
            data.title;

        document.getElementById("progress").textContent =
            data.progress + "%";

        document.getElementById("fill").style.width =
            data.progress + "%";

        document.getElementById("speed").textContent =
            data.speed ? "Speed: " + data.speed : "";

        document.getElementById("eta").textContent =
            data.eta ? "Time remaining: " + data.eta : "";

        document.getElementById("message").textContent =
            data.error || data.message;

    } catch (error) {
        document.getElementById("message").textContent =
            "Cannot connect to laptop";
    }
}

setInterval(updateStatus, 1000);
updateStatus();
</script>

<p class="small">Music is saved directly to your laptop.</p>
</body>
</html>
"""

def update_job(**kwargs):
    with lock:
        job.update(kwargs)

def download_audio(url):
    update_job(
        status="downloading",
        progress=0,
        message="Starting download...",
        error="",
        speed="",
        eta=""
    )

    command = [
        YTDLP,
	"--js-runtimes",
    	"deno:" + DENO,
        "--newline",
        "--no-colors",
        "--extract-audio",
        "--audio-format", "mp3",
        "--audio-quality", "0",
        "--no-playlist",
        "--output", DOWNLOAD_DIR + "/%(title)s.%(ext)s",
        url
    ]

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        for line in process.stdout:
            print(line, end="", flush=True)

            if "Destination:" in line:
                name = line.split("Destination:", 1)[1].strip()
                update_job(title=os.path.basename(name))

            if "[ExtractAudio]" in line:
                update_job(
                    status="converting",
                    message="Converting audio to MP3...",
                    progress=100
                )

            match = re.search(r"(\d+(?:\.\d+)?)%", line)
            if match:
                percent = min(100, int(float(match.group(1))))
                speed_match = re.search(r" at\s+(.+?)(?:\s+ETA|$)", line)
                eta_match = re.search(r"ETA\s+(.+)", line)

                update_job(
                    status="downloading",
                    progress=percent,
                    speed=speed_match.group(1).strip() if speed_match else "",
                    eta=eta_match.group(1).strip() if eta_match else "",
                    message="Downloading audio..."
                )

        result = process.wait()

        if result == 0:
            update_job(
                status="completed",
                progress=100,
                message="Download completed! Check Jellyfin."
            )
        else:
            update_job(
                status="failed",
                message="Download failed. Check laptop terminal.",
                error="yt-dlp exited with an error."
            )

    except Exception as error:
        update_job(
            status="failed",
            message="Download failed.",
            error=str(error)
        )

@app.route("/")
def home():
    key = request.args.get("key", "")
    if not secrets.compare_digest(key, ACCESS_KEY):
        return "Access denied", 403
    return render_template_string(HTML, key=ACCESS_KEY)

@app.route("/status")
def status():
    key = request.args.get("key", "")
    if not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    with lock:
        return jsonify(job.copy())

@app.route("/download", methods=["POST"])
def download():
    if not secrets.compare_digest(
        request.form.get("key", ""), ACCESS_KEY
    ):
        return "Access denied", 403

    url = request.form.get("url", "").strip()
    parsed = urlparse(url)

    allowed_hosts = {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be"
    }

    if parsed.scheme != "https" or parsed.hostname not in allowed_hosts:
        return "Please enter a supported YouTube URL.", 400

    with lock:
        if job["status"] in ("downloading", "converting"):
            return "A download is already running. Please wait.", 409

        job.update({
            "status": "starting",
            "title": "",
            "progress": 0,
            "speed": "",
            "eta": "",
            "message": "Starting download...",
            "error": ""
        })

    threading.Thread(
        target=download_audio,
        args=(url,),
        daemon=True
    ).start()

    return "Download started! Return to the downloader page to see progress."

if __name__ == "__main__":
    print("Your private access key is:", ACCESS_KEY)
    app.run(host="0.0.0.0", port=5000)
