from flask import Flask, request, render_template_string, jsonify
import subprocess
import threading
import os
import secrets
import re
import json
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
    font-family: Arial, sans-serif;
    background: #151515;
    color: white;
    padding: 20px;
    max-width: 600px;
    margin: auto;
}
input, button {
    box-sizing: border-box;
    width: 100%;
    padding: 14px;
    margin: 8px 0;
    border-radius: 8px;
    font-size: 16px;
}
input {
    background: #292929;
    color: white;
    border: 1px solid #555;
}
button {
    background: #38a169;
    color: white;
    border: none;
    cursor: pointer;
}
button:disabled {
    opacity: .5;
}
.card {
    display: flex;
    gap: 12px;
    background: #252525;
    padding: 10px;
    margin: 12px 0;
    border-radius: 10px;
    align-items: center;
}
.card img {
    width: 120px;
    aspect-ratio: 16 / 9;
    object-fit: cover;
    border-radius: 6px;
}
.details {
    flex: 1;
    min-width: 0;
}
.details p {
    color: #aaa;
    font-size: 13px;
    margin: 6px 0;
}
.card button {
    padding: 10px;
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

<form id="searchForm">
<input id="query" type="search"
placeholder="Enter song name or artist" required maxlength="100">
<button id="searchButton" type="submit">Search YouTube</button>
</form>

<p id="searchMessage" class="small"></p>
<div id="results"></div>

<hr>

<h3 id="status">Ready</h3>
<p id="title" class="small"></p>
<div class="bar"><div class="fill" id="fill"></div></div>
<h2 id="progress">0%</h2>
<p id="speed" class="small"></p>
<p id="eta" class="small"></p>
<p id="message">Waiting for a download...</p>

<script>
const accessKey = "{{ key }}";

document.getElementById("searchForm").addEventListener("submit", async (event) => {
    event.preventDefault();

    const query = document.getElementById("query").value.trim();
    const button = document.getElementById("searchButton");
    const message = document.getElementById("searchMessage");
    const results = document.getElementById("results");

    if (!query) return;

    button.disabled = true;
    message.textContent = "Searching YouTube...";
    results.replaceChildren();

    try {
        const response = await fetch("/search", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({key: accessKey, query: query})
        });

        const data = await response.json();

        if (!response.ok) throw new Error(data.error || "Search failed.");

        if (!data.results.length) {
            message.textContent = "No results found. Try another search.";
            return;
        }

        message.textContent = data.results.length + " results found.";

        data.results.forEach(video => {
            const card = document.createElement("div");
            card.className = "card";

            const img = document.createElement("img");
            img.src = video.thumbnail || "";
            img.alt = "Video thumbnail";
            img.loading = "lazy";

            const details = document.createElement("div");
            details.className = "details";

            const heading = document.createElement("strong");
            heading.textContent = video.title;

            const channel = document.createElement("p");
            channel.textContent = video.channel;

            const duration = document.createElement("p");
            duration.textContent = "Duration: " + video.duration;

            const select = document.createElement("button");
            select.textContent = "Select";
            select.addEventListener("click", () => downloadSelected(video));

            details.append(heading, channel, duration, select);
            card.append(img, details);
            results.append(card);
        });

    } catch (error) {
        message.textContent = error.message;
    } finally {
        button.disabled = false;
    }
});

async function downloadSelected(video) {
    const confirmed = confirm(
        "Download this video as an MP3 to your laptop?\\n\\n" +
        video.title + "\\n" + video.channel
    );

    if (!confirmed) return;

    const body = new URLSearchParams();
    body.set("key", accessKey);
    body.set("url", video.url);

    try {
        const response = await fetch("/download", {
            method: "POST",
            headers: {"Content-Type": "application/x-www-form-urlencoded"},
            body: body
        });

        const message = await response.text();

        if (!response.ok) {
            alert(message);
            return;
        }

        document.getElementById("message").textContent = message;
    } catch (error) {
        alert("Could not contact the laptop.");
    }
}

async function updateStatus() {
    try {
        const response = await fetch("/status?key=" + encodeURIComponent(accessKey));
        const data = await response.json();

        if (!response.ok) throw new Error("Access denied");

        document.getElementById("status").textContent = data.status.toUpperCase();
        document.getElementById("title").textContent = data.title;
        document.getElementById("progress").textContent = data.progress + "%";
        document.getElementById("fill").style.width = data.progress + "%";
        document.getElementById("speed").textContent =
            data.speed ? "Speed: " + data.speed : "";
        document.getElementById("eta").textContent =
            data.eta ? "Time remaining: " + data.eta : "";
        document.getElementById("message").textContent = data.error || data.message;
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


def search_videos(query):
    command = [
        YTDLP,
        "--js-runtimes", "deno:" + DENO,
        "--flat-playlist",
        "--dump-json",
        "--no-warnings",
        "ytsearch10:" + query
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=60
    )

    if result.returncode != 0 and not result.stdout.strip():
        raise RuntimeError("YouTube search failed. Check laptop terminal.")

    videos = []

    for line in result.stdout.splitlines():
        try:
            item = json.loads(line)
            video_id = item.get("id")
            if not video_id:
                continue

            thumbnails = item.get("thumbnails") or []
            thumbnail = thumbnails[-1].get("url", "") if thumbnails else ""

            duration = item.get("duration_string", "")
            if not duration and item.get("duration") is not None:
                seconds = int(item["duration"])
                duration = f"{seconds // 60}:{seconds % 60:02d}"

            videos.append({
                "title": item.get("title", "Untitled"),
                "channel": item.get("channel") or item.get("uploader") or "Unknown channel",
                "duration": duration or "Unknown",
                "thumbnail": thumbnail,
                "url": "https://www.youtube.com/watch?v=" + video_id
            })
        except (ValueError, TypeError, IndexError):
            continue

    return videos


@app.route("/search", methods=["POST"])
def search():
    data = request.get_json(silent=True) or {}

    if not secrets.compare_digest(data.get("key", ""), ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    query = data.get("query", "").strip()

    if not query or len(query) > 100:
        return jsonify({"error": "Enter a search term (maximum 100 characters)."}), 400

    try:
        videos = search_videos(query)
        return jsonify({"results": videos})
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Search took too long. Please try again."}), 504
    except Exception as error:
        print("Search error:", error)
        return jsonify({"error": "Search failed. Check laptop terminal."}), 500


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
