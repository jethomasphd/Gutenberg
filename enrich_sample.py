import pandas as pd
import requests
import time
import re

df = pd.read_csv("gutenberg_metadata.csv")
sample = df.sample(n=100, random_state=42).copy()

session = requests.Session()
session.headers.update({"User-Agent": "GutenbergResearchBot/1.0"})

URL_PATTERNS = [
    "https://www.gutenberg.org/cache/epub/{id}/pg{id}.txt",
    "https://www.gutenberg.org/files/{id}/{id}-0.txt",
    "https://www.gutenberg.org/files/{id}/{id}.txt",
]

def download_text(book_id):
    for pattern in URL_PATTERNS:
        url = pattern.format(id=book_id)
        for attempt in range(3):  # initial + 2 retries
            try:
                resp = session.get(url, timeout=30)
                if resp.status_code == 200:
                    try:
                        text = resp.content.decode("utf-8")
                    except UnicodeDecodeError:
                        text = resp.content.decode("latin-1")
                    if len(text) > 100:
                        return text
                    break  # got 200 but too short, try next pattern
                elif resp.status_code == 404:
                    break  # no point retrying 404
                else:
                    if attempt < 2:
                        time.sleep(2 ** attempt)
                    continue
            except requests.RequestException:
                if attempt < 2:
                    time.sleep(2 ** attempt)
                continue
        # small delay between URL pattern attempts
    return ""

contents = []
failed_ids = []
success = 0

for i, (idx, row) in enumerate(sample.iterrows()):
    match = re.search(r"/ebooks/(\d+)", row["Link"])
    book_id = match.group(1) if match else None
    if not book_id:
        contents.append("")
        failed_ids.append(row["Link"])
        continue

    print(f"[{i+1}/100] Downloading book {book_id}...", end=" ", flush=True)
    text = download_text(book_id)
    contents.append(text)
    if text:
        success += 1
        print(f"OK ({len(text)} chars)")
    else:
        failed_ids.append(book_id)
        print("FAILED")

    if i < 99:
        time.sleep(1)

sample["Content"] = contents
sample[["Title", "Author", "Link", "Bookshelf", "Content"]].to_csv(
    "gutenberg_sample_100.csv", index=False
)

print(f"\n=== Summary ===")
print(f"Total sampled: 100")
print(f"Successful downloads: {success}")
print(f"Failures: {100 - success}")
if failed_ids:
    print(f"Failed book IDs: {failed_ids}")
