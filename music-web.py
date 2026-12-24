from flask import Flask, request, render_template_string, jsonify
import subprocess
import threading
import os
import secrets
import re
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

TAGGING_DIR = os.path.expanduser("~/personal-music-server/music_discovery")
sys.path.insert(0, TAGGING_DIR)
sys.path.insert(0, str(Path(__file__).resolve().parent))

from music_discovery.config import load_project_env

load_project_env()

from tagging_acoustid import identify_track
from tagging_musicbrainz import enrich_candidate
from tagging_writer import write_approved_candidate
from database import get_connection, initialize_database
from tagging_database import initialize_tagging_database
from manual_tag_editor import get_track_tags, save_track_tags
from music_discovery.recommendation_service import (
    get_recommendations,
    record_candidate_feedback,
)
from music_discovery.research_coordinator import discover_from_taste

app = Flask(__name__)

DOWNLOAD_DIR = "/srv/music"
YTDLP = os.path.expanduser("~/.local/bin/yt-dlp")
DENO = os.path.expanduser("~/.deno/bin/deno")
ACCESS_KEY = secrets.token_urlsafe(24)

lock = threading.Lock()
recommendation_research_lock = threading.Lock()
recommendation_research_job = {
    "status": "idle",
    "result": None,
    "error": "",
    "stage": "",
    "progress": 0,
}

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
input, select, button {
    box-sizing: border-box;
    width: 100%;
    padding: 14px;
    margin: 8px 0;
    border-radius: 8px;
    font-size: 16px;
}
input, select {
    max-width: 100%;
    min-width: 0;
    background: #292929;
    color: white;
    border: 1px solid #555;
}
select {
    display: block;
    width: 100%;
    padding: 11px 36px 11px 12px;
    margin: 8px 0 14px;
    border: 1px solid #555;
    border-radius: 8px;
    color: white;
    font-size: 14px;
    text-overflow: ellipsis;
}
select option {
    background: #292929;
    color: white;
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
.tab-nav {
    display: flex;
    gap: 8px;
    margin: 16px 0;
}
.tab-nav button {
    flex: 1;
    padding: 12px 6px;
    margin: 0;
    background: #333;
}
.tab-nav button.active {
    background: #38a169;
}
.tab-panel[hidden] {
    display: none;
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

<nav class="tab-nav">
    <button type="button" class="active" data-tab="downloaderTab">Downloader</button>
    <button type="button" data-tab="deleteTab">Delete Songs</button>
    <button type="button" data-tab="editTagsTab">Edit Tags</button>
    <button type="button" data-tab="recommendationsTab">Recommendations</button>
</nav>

<section id="downloaderTab" class="tab-panel">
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
<div id="tagReview"></div>
<hr>
</section>

<section id="deleteTab" class="tab-panel" hidden>
<h3>My Music Library</h3>
<p class="small" id="libraryMessage">Loading songs...</p>
<div id="libraryList"></div>
</section>

<section id="editTagsTab" class="tab-panel" hidden>
<h3>Edit Music Tags</h3>
<p class="small">Choose a song to view and edit its embedded MP3 tags.</p>
<select id="editTrackSelect">
<option value="">Choose a song...</option>
</select>
<form id="editTagsForm" hidden>
<label for="editTitle">Title</label>
<input id="editTitle" maxlength="500" required>
<label for="editArtist">Artist</label>
<input id="editArtist" maxlength="500" required>
<label for="editAlbum">Album</label>
<input id="editAlbum" maxlength="500">
<label for="editYear">Year</label>
<input id="editYear" maxlength="4" inputmode="numeric" placeholder="YYYY">
<label for="editGenre">Genre</label>
<input id="editGenre" maxlength="500">
<button id="saveTagsButton" type="submit">Review and Save Tags</button>
</form>
<p id="editTagsMessage" class="small"></p>
</section>

<section id="recommendationsTab" class="tab-panel" hidden>
<h3>Music Recommendations: 3 + 7</h3>
<p class="small">Up to 3 recent releases and 7 discovery picks. Use the feedback buttons to tune future recommendations.</p>
<p id="recommendationMessage" class="small">Open this tab to load recommendations from your researched music candidates.</p>
<button id="refreshRecommendations" type="button">Refresh recommendations</button>
<button id="researchRecommendations" type="button">Research new discoveries</button>
<div class="bar" id="researchProgressBar" role="progressbar"
     aria-label="Recommendation research progress" aria-valuemin="0"
     aria-valuemax="100" aria-valuenow="0" hidden>
<div class="fill" id="researchProgressFill"></div>
</div>
<p id="researchStage" class="small" aria-live="polite"></p>
<div id="recommendationResults"></div>
</section>

<script>
const accessKey = "{{ key }}";

document.querySelectorAll(".tab-nav button").forEach(button => {
    button.addEventListener("click", () => {
        document.querySelectorAll(".tab-nav button").forEach(tab => {
            tab.classList.toggle("active", tab === button);
        });
        document.querySelectorAll(".tab-panel").forEach(panel => {
            panel.hidden = panel.id !== button.dataset.tab;
        });
        if (button.dataset.tab === "recommendationsTab") {
            loadRecommendations();
            resumeRecommendationResearch();
        }
    });
});

document.getElementById("refreshRecommendations").addEventListener(
    "click", loadRecommendations
);

document.getElementById("researchRecommendations").addEventListener(
    "click", researchRecommendations
);

async function researchRecommendations() {
    const button = document.getElementById("researchRecommendations");
    const message = document.getElementById("recommendationMessage");
    const progressBar = document.getElementById("researchProgressBar");
    const progressFill = document.getElementById("researchProgressFill");
    const stage = document.getElementById("researchStage");
    progressBar.hidden = false;
    progressFill.style.width = "2%";
    progressBar.setAttribute("aria-valuenow", "2");
    stage.textContent = "Starting research on the music server…";
    button.disabled = true;
    button.textContent = "Researching live music leads...";
    message.textContent = "Connecting to Windows Ollama and preparing live music research…";
    try {
        const response = await fetch("/recommendations/research?key=" + encodeURIComponent(accessKey), {
            method: "POST"
        });
        let data = await response.json();
        if (!response.ok) throw new Error(data.error || "Research failed.");
        updateResearchProgress(data);
        while (data.status === "running") {
            await new Promise(resolve => setTimeout(resolve, 2000));
            const statusResponse = await fetch(
                "/recommendations/research/status?key=" + encodeURIComponent(accessKey)
            );
            data = await statusResponse.json();
            if (!statusResponse.ok) throw new Error(data.error || "Could not check research status.");
            updateResearchProgress(data);
        }
        if (data.status === "failed") throw new Error(data.error || "Research failed.");
        data = data.result || data;
        progressFill.style.width = "100%";
        progressBar.setAttribute("aria-valuenow", "100");
        stage.textContent = data.plan_status === "ai"
            ? "Windows Ollama completed the personalized research plan."
            : (data.ai_message || "Windows Ollama was unavailable; fallback research was used.");
        message.textContent = data.candidates_saved + " verified candidate(s) added; " +
            data.already_present + " already in your library or saved. " +
            data.uncertain.length + " uncertain lead(s) were left out." +
            (data.errors.length ? " " + data.errors.length + " source check(s) failed." : "");
        await loadRecommendations();
        renderResearchOutput(data);
        if (data.uncertain.length) {
            const host = document.getElementById("recommendationResults");
            const heading = document.createElement("h4");
            heading.textContent = "Identity check needed";
            host.append(heading);
            for (const item of data.uncertain) {
                const card = document.createElement("div");
                card.className = "card";
                const details = document.createElement("div");
                details.className = "details";
                const title = document.createElement("strong");
                title.textContent = item.title + " — " + item.artist;
                const reason = document.createElement("p");
                reason.className = "small";
                reason.textContent = item.reason;
                details.append(title, reason);
                if (item.connection) {
                    const connection = document.createElement("p");
                    connection.className = "small";
                    connection.textContent = item.connection;
                    details.append(connection);
                }
                if (item.source_url) {
                    const source = document.createElement("a");
                    source.href = item.source_url;
                    source.target = "_blank";
                    source.rel = "noopener noreferrer";
                    source.textContent = "Review research source";
                    details.append(source);
                }
                card.append(details);
                host.append(card);
            }
        }
    } catch (error) {
        stage.textContent = "Research stopped.";
        message.textContent = error.message;
        progressBar.hidden = true;
    } finally {
        button.disabled = false;
        button.textContent = "Research new discoveries";
    }
}

async function resumeRecommendationResearch() {
    const progressBar = document.getElementById("researchProgressBar");
    const button = document.getElementById("researchRecommendations");
    try {
        const response = await fetch(
            "/recommendations/research/status?key=" + encodeURIComponent(accessKey)
        );
        let data = await response.json();
        if (!response.ok || data.status !== "running") return;
        button.disabled = true;
        button.textContent = "Researching live music leads...";
        progressBar.hidden = false;
        updateResearchProgress(data);
        while (data.status === "running") {
            await new Promise(resolve => setTimeout(resolve, 2000));
            const statusResponse = await fetch(
                "/recommendations/research/status?key=" + encodeURIComponent(accessKey)
            );
            data = await statusResponse.json();
            if (!statusResponse.ok) throw new Error(data.error || "Could not check research status.");
            updateResearchProgress(data);
        }
        if (data.status === "completed") {
            const result = data.result || {};
            document.getElementById("recommendationMessage").textContent =
                result.candidates_saved + " verified candidate(s) added; " +
                result.already_present + " already in your library or saved.";
            await loadRecommendations();
            renderResearchOutput(result);
        } else if (data.status === "failed") {
            document.getElementById("recommendationMessage").textContent =
                data.error || "Research failed. Check the music server terminal.";
        }
    } catch (error) {
        document.getElementById("recommendationMessage").textContent = error.message;
    } finally {
        button.disabled = false;
        button.textContent = "Research new discoveries";
    }
}

function updateResearchProgress(data) {
    const message = document.getElementById("recommendationMessage");
    const stage = document.getElementById("researchStage");
    const progressBar = document.getElementById("researchProgressBar");
    const progressFill = document.getElementById("researchProgressFill");
    const progress = Math.max(0, Math.min(100, Number(data.progress) || 0));
    progressBar.hidden = false;
    progressFill.style.width = progress + "%";
    progressBar.setAttribute("aria-valuenow", String(progress));
    stage.textContent = data.stage || "Research is running…";
    message.textContent = data.status === "running"
        ? "Research is running on the music server; this page will update when it finishes."
        : message.textContent;
}

function renderResearchOutput(data) {
    const host = document.getElementById("recommendationResults");
    const section = document.createElement("section");
    const heading = document.createElement("h4");
    heading.textContent = data.plan_status === "ai"
        ? "Research plan from Windows Ollama"
        : "Fallback research plan";
    section.append(heading);
    const summary = document.createElement("p");
    summary.className = "small";
    summary.textContent = data.ai_message || data.research_summary ||
        "Research finished. Review the recommendations and uncertain leads below.";
    section.append(summary);
    if (Array.isArray(data.research_queries) && data.research_queries.length) {
        const list = document.createElement("ul");
        for (const item of data.research_queries) {
            const entry = document.createElement("li");
            entry.textContent = item.query + (item.reason ? " — " + item.reason : "");
            list.append(entry);
        }
        section.append(list);
    }
    host.prepend(section);
}

async function loadRecommendations() {
    const message = document.getElementById("recommendationMessage");
    const host = document.getElementById("recommendationResults");
    const button = document.getElementById("refreshRecommendations");
    button.disabled = true;
    message.textContent = "Loading researched recommendations...";
    host.replaceChildren();

    try {
        const response = await fetch(
            "/recommendations?key=" + encodeURIComponent(accessKey)
        );
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not load recommendations.");

        const groups = [
            ["Recent releases", data.recent_releases || []],
            ["Discoveries", data.discoveries || []]
        ];
        const items = groups.flatMap(([, group]) => group);

        if (!items.length) {
            message.textContent =
                "No eligible recommendations yet. Saved research candidates must pass the recommendation eligibility and duplicate filters before they can appear here.";
            return;
        }

        message.textContent =
            items.length + " recommendations available (" +
            groups[0][1].length + " recent releases, " +
            groups[1][1].length + " discovery picks).";

        for (const [headingText, group] of groups) {
            if (!group.length) continue;
            const heading = document.createElement("h4");
            heading.textContent = headingText;
            host.append(heading);

            for (const item of group) {
                const card = document.createElement("div");
                card.className = "card";
                const details = document.createElement("div");
                details.className = "details";

                const title = document.createElement("strong");
                title.textContent = item.title;
                const artist = document.createElement("p");
                artist.textContent = item.artist;
                details.append(title, artist);

                if (item.release_date) {
                    const release = document.createElement("p");
                    release.className = "small";
                    release.textContent = "Release: " + item.release_date;
                    details.append(release);
                }

                const kind = document.createElement("p");
                kind.className = "small";
                kind.textContent = item.group === "recent_release"
                    ? "Recent release" : (item.taste_match === "known_artist"
                        ? "Familiar-style pick" : (item.taste_match === "feedback_artist"
                            ? "Taste feedback match" : "Adventurous discovery"));
                details.append(kind);

                const confidence = item.confidence || {};
                if (Number.isFinite(confidence.musicbrainz_score)) {
                    const verification = document.createElement("p");
                    verification.className = "small";
                    verification.textContent = "MusicBrainz identity match: " +
                        confidence.musicbrainz_score + "/100";
                    details.append(verification);
                }

                for (const reasonText of (item.reasons || [])) {
                    const reason = document.createElement("p");
                    reason.className = "small";
                    reason.textContent = "• " + reasonText;
                    details.append(reason);
                }
                for (const source of (item.evidence || [])) {
                    if (!source.source_url) continue;
                    const link = document.createElement("a");
                    link.href = source.source_url;
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    link.textContent = source.source_type === "musicbrainz"
                        ? "Verified recording details" : "Research source";
                    details.append(link);
                }

                const findButton = document.createElement("button");
                findButton.type = "button";
                findButton.textContent = "Find download";
                findButton.addEventListener("click", () => {
                    document.getElementById("query").value = item.artist + " " + item.title;
                    document.querySelector('[data-tab="downloaderTab"]').click();
                    document.getElementById("searchForm").requestSubmit();
                });
                details.append(findButton);

                const feedback = document.createElement("div");
                const likeButton = document.createElement("button");
                likeButton.type = "button";
                likeButton.textContent = item.user_feedback === "like"
                    ? "Liked · More like this" : "More like this";
                likeButton.addEventListener("click", () =>
                    submitRecommendationFeedback(item.candidate_id, "like", likeButton)
                );
                const dislikeButton = document.createElement("button");
                dislikeButton.type = "button";
                dislikeButton.textContent = item.user_feedback === "dislike"
                    ? "Not for me · Less like this" : "Less like this";
                dislikeButton.addEventListener("click", () =>
                    submitRecommendationFeedback(item.candidate_id, "dislike", dislikeButton)
                );
                feedback.append(likeButton, dislikeButton);
                details.append(feedback);
                card.append(details);
                host.append(card);
            }
        }
    } catch (error) {
        message.textContent = error.message;
    } finally {
        button.disabled = false;
    }
}

async function submitRecommendationFeedback(candidateId, feedbackType, button) {
    const message = document.getElementById("recommendationMessage");
    button.disabled = true;
    try {
        const response = await fetch("/recommendation-feedback", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                key: accessKey,
                candidate_id: candidateId,
                feedback_type: feedbackType
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not save feedback.");
        message.textContent = feedbackType === "like"
            ? "Got it. Future rankings will favor this artist and similar picks."
            : "Got it. This song is removed, and future rankings will lower this artist.";
        await loadRecommendations();
        if (feedbackType === "dislike") {
            const undo = document.createElement("button");
            undo.type = "button";
            undo.textContent = "Undo";
            undo.addEventListener("click", async () => {
                undo.disabled = true;
                try {
                    const clearResponse = await fetch("/recommendation-feedback", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({
                            key: accessKey, candidate_id: candidateId,
                            feedback_type: "clear"
                        })
                    });
                    const clearData = await clearResponse.json();
                    if (!clearResponse.ok) throw new Error(clearData.error || "Could not clear feedback.");
                    await loadRecommendations();
                    message.textContent = "Feedback cleared.";
                } catch (error) {
                    message.textContent = error.message;
                    undo.disabled = false;
                }
            });
            message.append(" ", undo);
        }
    } catch (error) {
        message.textContent = error.message;
        button.disabled = false;
    }
}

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


function renderTagReview(candidate) {
    const host = document.getElementById("tagReview");
    if (host.dataset.candidateId === String(candidate.id)) return;

    host.dataset.candidateId = String(candidate.id);
    host.replaceChildren();

    const heading = document.createElement("h3");
    heading.textContent = "Review proposed tags";
    host.append(heading);

    const form = document.createElement("form");
    const fields = [
        ["title", "Title", true],
        ["artist", "Artist", true],
        ["album", "Album", false],
        ["release_date", "Year", false],
        ["genre", "Genre", false]
    ];

    const inputs = {};
    for (const [name, labelText, required] of fields) {
        const label = document.createElement("label");
        label.textContent = labelText;

        const input = document.createElement("input");
        input.name = name;
        input.value = candidate[name] || "";
        input.required = required;
        input.maxLength = 500;

        label.append(input);
        form.append(label);
        inputs[name] = input;
    }

    const originLabel = document.createElement("label");
    originLabel.textContent = "Music origin";

    const originSelect = document.createElement("select");
    originSelect.name = "music_origin";

    for (const [value, labelText] of [
        ["unknown", "Unknown — not sure"],
        ["human", "Human-made"],
        ["ai", "AI-generated"]
    ]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = labelText;
        originSelect.append(option);
    }

    originSelect.value = "unknown";
    originLabel.append(originSelect);
    form.append(originLabel);

    const button = document.createElement("button");
    button.type = "submit";
    button.textContent = "Approve & Write Tags";
    form.append(button);

    const note = document.createElement("p");
    note.className = "small";
    note.textContent = "Nothing is written until you approve.";
    host.append(form, note);

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        button.disabled = true;
        button.textContent = "Writing and verifying...";

        const metadata = {};
        for (const [name] of fields) metadata[name] = inputs[name].value.trim();

        try {
            const response = await fetch("/approve-tags", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    key: accessKey,
                    candidate_id: candidate.id,
                    metadata,
                    music_origin: originSelect.value
                })
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || "Tag writing failed.");

            host.replaceChildren();
            document.getElementById("message").textContent = result.message;
            updateStatus();
        } catch (error) {
            note.textContent = error.message;
            button.disabled = false;
            button.textContent = "Approve & Write Tags";
        }
    });
}

async function loadLibrary() {
    const message = document.getElementById("libraryMessage");
    const host = document.getElementById("libraryList");

    try {
        const response = await fetch("/library?key=" + encodeURIComponent(accessKey));
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not load library.");

        host.replaceChildren();
        message.textContent = data.tracks.length + " songs in your library.";

        const editSelect = document.getElementById("editTrackSelect");
        const previousSelection = editSelect.value;
        editSelect.replaceChildren();
        const placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = "Choose a song...";
        editSelect.append(placeholder);
        data.tracks.forEach(track => {
            const option = document.createElement("option");
            option.value = track.id;
            option.textContent = track.title + " — " + track.filename;
            editSelect.append(option);
        });
        if ([...editSelect.options].some(option => option.value === previousSelection)) {
            editSelect.value = previousSelection;
        }

        data.tracks.forEach(track => {
            const card = document.createElement("div");
            card.className = "card";

            const details = document.createElement("div");
            details.className = "details";

            const heading = document.createElement("strong");
            heading.textContent = track.title;

            const filename = document.createElement("p");
            filename.textContent = track.filename;

            details.append(heading, filename);
            const deleteButton = document.createElement("button");
            deleteButton.textContent = "Delete";
            deleteButton.style.background = "#b83232";
            deleteButton.addEventListener("click", () => deleteTrack(track));
            details.append(deleteButton);
            card.append(details);
            host.append(card);
        });
    } catch (error) {
        message.textContent = error.message;
    }
}

async function deleteTrack(track) {
    if (!confirm("Permanently delete this MP3 from your music library?\\n\\n" + track.filename)) return;

    const message = document.getElementById("libraryMessage");
    try {
        const response = await fetch("/delete", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({key: accessKey, track_id: track.id})
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not delete song.");
        message.textContent = data.message;
        await loadLibrary();
    } catch (error) {
        message.textContent = error.message;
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
        const tagHost = document.getElementById("tagReview");
        if (data.status === "tag_review" && data.candidates && data.candidates.length) {
            renderTagReview(data.candidates[0]);
        } else if (data.status === "tags_written" && data.tagging_result) {
            tagHost.replaceChildren();
            const result = document.createElement("pre");
            result.textContent = "Tags written and verified:\\n" +
                JSON.stringify(data.tagging_result.written, null, 2) +
                "\\nBackup: " + data.tagging_result.backup_path;
            tagHost.append(result);
        }
    } catch (error) {
        document.getElementById("message").textContent =
            "Cannot connect to laptop";
    }
}

async function loadTrackTags() {
    const select = document.getElementById("editTrackSelect");
    const form = document.getElementById("editTagsForm");
    const message = document.getElementById("editTagsMessage");
    const trackId = select.value;

    form.hidden = true;
    form.reset();
    message.textContent = "";
    if (!trackId) return;

    try {
        const response = await fetch(
            "/track-tags?key=" + encodeURIComponent(accessKey) +
            "&track_id=" + encodeURIComponent(trackId)
        );
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not read tags.");

        document.getElementById("editTitle").value = data.tags.title;
        document.getElementById("editArtist").value = data.tags.artist;
        document.getElementById("editAlbum").value = data.tags.album;
        document.getElementById("editYear").value = data.tags.year;
        document.getElementById("editGenre").value = data.tags.genre;
        form.hidden = false;
        message.textContent = "Current tags loaded from " + data.filename;
    } catch (error) {
        message.textContent = error.message;
    }
}

document.getElementById("editTrackSelect").addEventListener("change", loadTrackTags);

document.getElementById("editTagsForm").addEventListener("submit", async event => {
    event.preventDefault();

    const trackId = document.getElementById("editTrackSelect").value;
    if (!trackId) return;

    const metadata = {
        title: document.getElementById("editTitle").value.trim(),
        artist: document.getElementById("editArtist").value.trim(),
        album: document.getElementById("editAlbum").value.trim(),
        year: document.getElementById("editYear").value.trim(),
        genre: document.getElementById("editGenre").value.trim()
    };

    if (!metadata.title || !metadata.artist) {
        alert("Title and Artist are required.");
        return;
    }
    if (metadata.year && !/^\d{4}$/.test(metadata.year)) {
        alert("Year must contain exactly four digits, or be left blank.");
        return;
    }

    const summary = Object.entries(metadata)
        .map(([field, value]) => field + ": " + (value || "(blank)"))
        .join("\\n");

    if (!confirm("Review the tags that will be written:\\n\\n" + summary +
        "\\n\\nA timestamped backup will be created. Save these tags?")) return;

    const button = document.getElementById("saveTagsButton");
    const message = document.getElementById("editTagsMessage");
    button.disabled = true;
    message.textContent = "Saving and verifying tags...";

    try {
        const response = await fetch("/save-track-tags", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                key: accessKey,
                track_id: trackId,
                metadata: metadata
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not save tags.");

        message.textContent = "Tags saved and verified. Backup: " + data.backup_path;
        await loadLibrary();
    } catch (error) {
        message.textContent = error.message;
    } finally {
        button.disabled = false;
    }
});

setInterval(updateStatus, 1000);
updateStatus();
loadLibrary();
</script>

<p class="small">Music is saved directly to your laptop.</p>
</body>
</html>
"""

def update_job(**kwargs):
    with lock:
        job.update(kwargs)

def register_downloaded_track(file_path):
    path = Path(file_path).resolve()
    music_root = Path(DOWNLOAD_DIR).resolve()

    if not path.is_relative_to(music_root) or path.suffix.lower() != ".mp3" or not path.is_file():
        raise ValueError("Downloaded MP3 path is invalid")

    with get_connection() as connection:
        connection.execute(
            """INSERT INTO tracks (title, file_path, status, music_origin)
               VALUES (?, ?, 'downloaded', 'unknown')
               ON CONFLICT(file_path) DO NOTHING""",
            (path.stem, str(path)),
        )
        row = connection.execute(
            "SELECT id FROM tracks WHERE file_path = ?", (str(path),)
        ).fetchone()

        if row is None:
            raise RuntimeError("Could not register downloaded track")

        # An explicit download is a positive save signal, even while its
        # origin metadata remains unknown pending tag review.
        saved_feedback = connection.execute(
            """SELECT 1 FROM feedback
               WHERE track_id = ? AND feedback_type = 'save' LIMIT 1""",
            (row["id"],),
        ).fetchone()
        if saved_feedback is None:
            connection.execute(
                "INSERT INTO feedback (track_id, feedback_type) VALUES (?, 'save')",
                (row["id"],),
            )

        return row["id"]


def prepare_tag_review(track_id):
    try:
        identify_track(track_id, save=True)
    except Exception as error:
        print("AcoustID identification error:", error)

    with get_connection() as connection:
        candidates = connection.execute(
            """SELECT id, source, external_recording_id
               FROM tagging_candidates
               WHERE track_id = ? AND review_status = 'pending'
               ORDER BY match_score DESC""",
            (track_id,),
        ).fetchall()

        if not candidates:
            connection.execute(
                """INSERT OR IGNORE INTO tagging_candidates
                   (track_id, source, external_recording_id, title,
                    review_status, metadata_source)
                   VALUES (?, 'manual', ?, ?, 'pending', 'manual')""",
                (track_id, f"manual:{track_id}", ""),
            )
            candidates = connection.execute(
                """SELECT id, source, external_recording_id FROM tagging_candidates
                   WHERE track_id = ? AND review_status = 'pending'""",
                (track_id,),
            ).fetchall()

    acoustid_candidate = next(
        (candidate for candidate in candidates
         if candidate["source"] == "acoustid"
         and candidate["external_recording_id"]),
        None,
    )
    if acoustid_candidate:
        try:
            enrich_candidate(acoustid_candidate["id"], save=True)
        except Exception as error:
            print("MusicBrainz enrichment error:", error)

    with get_connection() as connection:
        rows = connection.execute(
            """SELECT id, source, title, artist, album, release_date,
                      genre, match_score
               FROM tagging_candidates
               WHERE track_id = ? AND review_status = 'pending'
               ORDER BY match_score DESC""",
            (track_id,),
        ).fetchall()

    update_job(
        status="tag_review",
        progress=100,
        speed="",
        eta="",
        track_id=track_id,
        candidates=[dict(row) for row in rows],
        message="Identification finished. Review the proposed tags before approving."
    )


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
        "--no-overwrites",
        "--print", "after_move:filepath",
        "--output", DOWNLOAD_DIR + "/%(title)s.%(ext)s",
        url
    ]

    final_path = None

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

            printed_path = line.strip()
            if printed_path.startswith(DOWNLOAD_DIR + "/") and printed_path.lower().endswith(".mp3"):
                final_path = printed_path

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

        if result == 0 and final_path:
            try:
                track_id = register_downloaded_track(final_path)
                update_job(
                    status="identifying",
                    progress=100,
                    title=os.path.basename(final_path),
                    track_id=track_id,
                    downloaded_path=final_path,
                    candidates=[],
                    message="Download complete. Identifying the song..."
                )
                prepare_tag_review(track_id)
            except Exception as error:
                update_job(
                    status="failed",
                    message="Download completed, but tagging setup failed.",
                    error=str(error)
                )
        elif result == 0:
            update_job(
                status="failed",
                message="Download completed, but the final MP3 path was not detected.",
                error="yt-dlp did not report its final MP3 path."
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

@app.route("/recommendations")
def recommendations():
    key = request.args.get("key", "")
    if not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    try:
        return jsonify(get_recommendations())
    except Exception as error:
        print("Recommendation error:", error)
        return jsonify({
            "error": "Could not load recommendations. Check laptop terminal."
        }), 500


@app.route("/recommendations/research", methods=["POST"])
def research_recommendations():
    key = request.args.get("key", "")
    if not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403
    with recommendation_research_lock:
        if recommendation_research_job["status"] == "running":
            return jsonify({
                "status": "running",
                "message": "Recommendation research is already running.",
            }), 202
        recommendation_research_job.update({
            "status": "running", "result": None, "error": "",
            "stage": "Starting live research…",
            "progress": 1,
        })

    worker = threading.Thread(
        target=run_recommendation_research,
        daemon=True,
    )
    try:
        worker.start()
    except Exception as error:
        with recommendation_research_lock:
            recommendation_research_job.update({
                "status": "failed", "error": str(error),
                "stage": "",
            })
        return jsonify({"status": "failed", "error": "Could not start research."}), 500
    with recommendation_research_lock:
        return jsonify(dict(recommendation_research_job)), 202


def run_recommendation_research():
    try:
        result = discover_from_taste(
            max_results_per_query=10,
            candidate_limit=12,
            progress_callback=update_recommendation_research_stage,
        )
        with recommendation_research_lock:
            recommendation_research_job.update({
                "status": "completed", "result": result, "error": "",
                "stage": "Research complete.",
                "progress": 100,
            })
    except Exception as error:
        print("Recommendation research error:", error)
        with recommendation_research_lock:
            recommendation_research_job.update({
                "status": "failed", "result": None,
                "error": "Could not research music. Check laptop terminal.",
                "stage": "Research failed. Check the server terminal for connection details.",
                "progress": 0,
            })


def update_recommendation_research_stage(message):
    with recommendation_research_lock:
        if recommendation_research_job["status"] == "running":
            recommendation_research_job["stage"] = str(message)[:200]
            recommendation_research_job["progress"] = min(
                95, recommendation_research_job.get("progress", 1) + 8
            )


@app.route("/recommendations/research/status")
def recommendation_research_status():
    key = request.args.get("key", "")
    if not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403
    with recommendation_research_lock:
        return jsonify(dict(recommendation_research_job))


@app.route("/recommendation-feedback", methods=["POST"])
def recommendation_feedback():
    data = request.get_json(silent=True) or {}
    if not secrets.compare_digest(data.get("key", ""), ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403
    try:
        candidate_id = int(data.get("candidate_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid recommendation."}), 400
    try:
        return jsonify(record_candidate_feedback(
            candidate_id, data.get("feedback_type")
        ))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except LookupError as error:
        return jsonify({"error": str(error)}), 404


@app.route("/approve-tags", methods=["POST"])
def approve_tags():
    data = request.get_json(silent=True) or {}

    if not secrets.compare_digest(data.get("key", ""), ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    try:
        candidate_id = int(data.get("candidate_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid candidate."}), 400

    metadata = data.get("metadata")
    allowed_fields = ("title", "artist", "album", "release_date", "genre")
    if not isinstance(metadata, dict):
        return jsonify({"error": "Metadata is required."}), 400

    metadata = {
        field: metadata.get(field, "").strip()
        for field in allowed_fields
        if isinstance(metadata.get(field, ""), str)
    }
    if not metadata.get("title") or not metadata.get("artist"):
        return jsonify({"error": "Title and Artist are required."}), 400
    if any(len(value) > 500 for value in metadata.values()):
        return jsonify({"error": "Metadata fields must be 500 characters or fewer."}), 400

    music_origin = data.get("music_origin", "unknown")
    if music_origin not in ("human", "ai", "unknown"):
        return jsonify({"error": "Invalid music origin."}), 400

    with lock:
        track_id = job.get("track_id")
        review_active = job.get("status") == "tag_review"

    if not track_id or not review_active:
        return jsonify({"error": "There is no active tag review."}), 409

    with get_connection() as connection:
        candidate = connection.execute(
            """SELECT id FROM tagging_candidates
               WHERE id = ? AND track_id = ? AND review_status = 'pending'""",
            (candidate_id, track_id),
        ).fetchone()

    if candidate is None:
        return jsonify({"error": "This proposal is no longer pending."}), 404

    try:
        result = write_approved_candidate(
            candidate_id, metadata=metadata, music_origin=music_origin
        )
        update_job(
            status="tags_written",
            tagging_result=result,
            message="Tags written and verified successfully."
        )
        return jsonify({"message": "Tags written and verified successfully."})
    except Exception as error:
        print("Approved tag writing failed:", error)
        return jsonify({"error": str(error)}), 400


@app.route("/library")
def library():
    key = request.args.get("key", "")
    if not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    music_root = Path(DOWNLOAD_DIR).resolve()
    tracks = []
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT id, title, file_path FROM tracks WHERE status IN (\u0027library\u0027, \u0027downloaded\u0027) AND file_path IS NOT NULL ORDER BY title COLLATE NOCASE"
        ).fetchall()

    for row in rows:
        path = Path(row["file_path"])
        try:
            if path.is_symlink() or path.resolve().parent != music_root:
                continue
            if not path.is_file() or path.suffix.lower() != ".mp3":
                continue
            tracks.append({"id": row["id"], "title": row["title"], "filename": path.name})
        except OSError:
            continue
    return jsonify({"tracks": tracks})


@app.route("/track-tags")
def track_tags():
    key = request.args.get("key", "")
    if not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    try:
        track_id = int(request.args.get("track_id", ""))
        return jsonify(get_track_tags(track_id))
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error) or "Invalid track ID."}), 400
    except Exception as error:
        return jsonify({"error": str(error)}), 400


@app.route("/save-track-tags", methods=["POST"])
def save_manual_track_tags():
    data = request.get_json(silent=True) or {}
    key = data.get("key", "")
    if not isinstance(key, str) or not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    try:
        track_id = int(data.get("track_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid track ID."}), 400

    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        return jsonify({"error": "Metadata is required."}), 400

    with lock:
        if job["status"] in ("starting", "downloading", "converting", "identifying", "tag_review"):
            return jsonify({"error": "A download or tagging operation is active. Please wait."}), 409
        try:
            result = save_track_tags(track_id, metadata)
            return jsonify({
                "message": "Tags saved and verified successfully.",
                "backup_path": result["backup_path"],
                "written": result["written"]
            })
        except Exception as error:
            print("Manual tag editing failed:", error)
            return jsonify({"error": str(error)}), 400


@app.route("/delete", methods=["POST"])
def delete_track():
    data = request.get_json(silent=True) or {}
    key = data.get("key", "")
    if not isinstance(key, str) or not secrets.compare_digest(key, ACCESS_KEY):
        return jsonify({"error": "Access denied"}), 403

    try:
        track_id = int(data.get("track_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid track ID."}), 400

    with lock:
        if job["status"] in ("starting", "downloading", "converting", "identifying", "tag_review"):
            return jsonify({"error": "A download or tagging operation is active. Please wait."}), 409

        music_root = Path(DOWNLOAD_DIR).resolve()
        with get_connection() as connection:
            row = connection.execute(
                "SELECT file_path FROM tracks WHERE id = ? AND status IN (\u0027library\u0027, \u0027downloaded\u0027)",
                (track_id,)
            ).fetchone()

            if row is None or not row["file_path"]:
                return jsonify({"error": "Song not found in the library."}), 404

            path = Path(row["file_path"])
            try:
                if path.is_symlink():
                    return jsonify({"error": "Refusing to delete a symbolic link."}), 400
                resolved = path.resolve()
                if resolved.parent != music_root or resolved.suffix.lower() != ".mp3":
                    return jsonify({"error": "Song path is outside the music library."}), 400
                if resolved.exists():
                    if not resolved.is_file():
                        return jsonify({"error": "The library entry is not a regular file."}), 400
                    resolved.unlink()
                connection.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
            except OSError as error:
                return jsonify({"error": "Could not delete song: " + str(error)}), 500

    return jsonify({"message": "Song deleted and library database synchronized."})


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
        if job["status"] in ("starting", "downloading", "converting", "identifying", "tag_review"):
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
    initialize_database()
    initialize_tagging_database()

    print("\nYour private access key is:", ACCESS_KEY)
    print("\nLaptop link:")
    print("http://localhost:5000/?key=" + ACCESS_KEY)

    tailscale = subprocess.run(
        ["tailscale", "ip", "-4"],
        capture_output=True,
        text=True
    )

    if tailscale.returncode == 0 and tailscale.stdout.strip():
        print("\nPhone link (Tailscale):")
        print("http://" + tailscale.stdout.strip() + ":5000/?key=" + ACCESS_KEY)

    print("\nMusic server is starting...")
    app.run(host="0.0.0.0", port=5000)
