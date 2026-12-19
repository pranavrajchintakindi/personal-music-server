"""Normalize music metadata for candidate comparison."""

import unicodedata


def normalize_text(value):
    """Normalize text while preserving meaningful words and accents."""

    if not isinstance(value, str):
        raise ValueError("Metadata must be a string.")

    value = unicodedata.normalize("NFKC", value)
    value = value.casefold()

    characters = [
        character if character.isalnum() else " "
        for character in value
    ]

    return " ".join("".join(characters).split())


def normalize_title(title):
    """Normalize a song title for comparison."""
    return normalize_text(title)


def normalize_artist(artist):
    """Normalize an artist name for comparison."""
    return normalize_text(artist)


def normalize_candidate(title, artist):
    """Return original and normalized candidate metadata."""

    if not isinstance(title, str) or not title.strip():
        raise ValueError("Candidate title must not be empty.")

    if not isinstance(artist, str) or not artist.strip():
        raise ValueError("Candidate artist must not be empty.")

    normalized_title = normalize_title(title)
    normalized_artist = normalize_artist(artist)

    if not normalized_title:
        raise ValueError("Candidate title must contain letters or numbers.")

    if not normalized_artist:
        raise ValueError("Candidate artist must contain letters or numbers.")

    return {
        "title": title.strip(),
        "artist": artist.strip(),
        "normalized_title": normalized_title,
        "normalized_artist": normalized_artist,
    }
