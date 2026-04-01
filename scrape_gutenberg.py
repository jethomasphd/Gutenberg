#!/usr/bin/env python3
"""
Gutenberg Plain Text Scraper
=============================
Reads gutenberg_metadata.csv, downloads plain text UTF-8 for each book,
and writes an enhanced CSV with a "Content" column.

Features:
- Resume capability: saves progress to checkpoint file, picks up where it left off
- Rate limiting: 1-second delay between requests (be polite to Gutenberg)
- Retry logic: exponential backoff on failures
- Progress tracking: prints status every 50 books
- Handles encoding edge cases and missing texts gracefully

Usage:
    pip install requests tqdm
    python scrape_gutenberg.py

Output:
    gutenberg_metadata_with_content.csv
"""

import csv
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from tqdm import tqdm

# ── Config ──────────────────────────────────────────────────────────────────
INPUT_CSV = "gutenberg_metadata.csv"
OUTPUT_CSV = "gutenberg_metadata_with_content.csv"
CHECKPOINT_FILE = "scrape_checkpoint.json"
REQUEST_DELAY = 1.0          # seconds between requests (Gutenberg rate limit)
MAX_RETRIES = 3
RETRY_BACKOFF = 2.0          # exponential backoff multiplier
TIMEOUT = 30                 # request timeout in seconds

# Gutenberg plain text URL patterns (tried in order)
TEXT_URL_PATTERNS = [
    "https://www.gutenberg.org/cache/epub/{book_id}/pg{book_id}.txt",
    "https://www.gutenberg.org/files/{book_id}/{book_id}-0.txt",
    "https://www.gutenberg.org/files/{book_id}/{book_id}.txt",
    "https://www.gutenberg.org/ebooks/{book_id}.txt.utf-8",
]

HEADERS = {
    "User-Agent": "GutenbergResearchScraper/1.0 (academic research; polite crawl)"
}


def extract_book_id(link: str) -> str | None:
    """Extract numeric book ID from a Gutenberg URL like http://www.gutenberg.org/ebooks/17748"""
    match = re.search(r'/ebooks/(\d+)', link)
    return match.group(1) if match else None


def download_text(book_id: str) -> str | None:
    """Try multiple URL patterns to download plain text for a given book ID."""
    for pattern in TEXT_URL_PATTERNS:
        url = pattern.format(book_id=book_id)
        for attempt in range(MAX_RETRIES):
            try:
                resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
                if resp.status_code == 200:
                    # Try UTF-8 first, fall back to latin-1
                    resp.encoding = "utf-8"
                    text = resp.text
                    # Basic sanity check: real text files have substantial content
                    if len(text) > 100:
                        return text
                elif resp.status_code == 404:
                    break  # Try next URL pattern
                else:
                    # Rate limited or server error — back off and retry
                    wait = RETRY_BACKOFF ** attempt
                    time.sleep(wait)
            except requests.RequestException:
                wait = RETRY_BACKOFF ** attempt
                time.sleep(wait)
    return None


def load_checkpoint() -> dict:
    """Load checkpoint with completed book IDs and their content."""
    if os.path.exists(CHECKPOINT_FILE):
        with open(CHECKPOINT_FILE, "r") as f:
            return json.load(f)
    return {"completed": {}, "failed": []}


def save_checkpoint(checkpoint: dict) -> None:
    """Save checkpoint to disk."""
    with open(CHECKPOINT_FILE, "w") as f:
        json.dump(checkpoint, f)


def main():
    if not os.path.exists(INPUT_CSV):
        print(f"ERROR: {INPUT_CSV} not found. Place it in the same directory as this script.")
        sys.exit(1)

    # Read all rows
    with open(INPUT_CSV, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    total = len(rows)
    print(f"Loaded {total} books from {INPUT_CSV}")

    # Load checkpoint
    checkpoint = load_checkpoint()
    completed = checkpoint["completed"]
    failed = checkpoint["failed"]
    print(f"Checkpoint: {len(completed)} already downloaded, {len(failed)} previously failed")

    # Process each book
    newly_done = 0
    newly_failed = 0

    try:
        for i, row in enumerate(tqdm(rows, desc="Scraping", unit="book")):
            link = row.get("Link", "")
            book_id = extract_book_id(link)

            if not book_id:
                row["Content"] = ""
                continue

            # Skip if already in checkpoint
            if book_id in completed:
                row["Content"] = completed[book_id]
                continue

            if book_id in failed:
                # Retry previously failed ones too
                pass

            # Download
            text = download_text(book_id)

            if text:
                row["Content"] = text
                completed[book_id] = text
                newly_done += 1
            else:
                row["Content"] = ""
                if book_id not in failed:
                    failed.append(book_id)
                newly_failed += 1

            # Rate limit
            time.sleep(REQUEST_DELAY)

            # Checkpoint every 50 books
            if (newly_done + newly_failed) % 50 == 0 and (newly_done + newly_failed) > 0:
                save_checkpoint({"completed": completed, "failed": failed})
                tqdm.write(f"  [checkpoint] {len(completed)} done, {len(failed)} failed")

    except KeyboardInterrupt:
        print(f"\n\nInterrupted! Saving checkpoint...")
        save_checkpoint({"completed": completed, "failed": failed})
        print(f"Progress saved. Re-run to resume from where you left off.")
        sys.exit(0)

    # Final checkpoint save
    save_checkpoint({"completed": completed, "failed": failed})

    # Write output CSV
    print(f"\nWriting {OUTPUT_CSV}...")
    fieldnames = ["Title", "Author", "Link", "Bookshelf", "Content"]
    with open(OUTPUT_CSV, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            if "Content" not in row:
                book_id = extract_book_id(row.get("Link", ""))
                row["Content"] = completed.get(book_id, "") if book_id else ""
            writer.writerow(row)

    print(f"\nDone!")
    print(f"  Total books:      {total}")
    print(f"  Newly downloaded: {newly_done}")
    print(f"  Failed:           {len(failed)}")
    print(f"  Output:           {OUTPUT_CSV}")

    if failed:
        print(f"\nFailed book IDs saved in {CHECKPOINT_FILE} — re-run to retry them.")


if __name__ == "__main__":
    main()
