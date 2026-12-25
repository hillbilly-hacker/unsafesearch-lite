#!/usr/bin/env python3
import sys, json, urllib.request, readline
from ddgs import DDGS
from playwright.sync_api import sync_playwright

MODEL = "gpt-oss-ablit-16k"
HOST = "127.0.0." + "1"
PORT = 11434
API_URL = f"http://{HOST}:{PORT}/api/chat"
ENGINES = ["google", "bing", "duckduckgo"]

if len(sys.argv) < 2:
    print('Usage: unsafe "<query 1>" ["<query 2>" ...] [--question "Your prompt"]')
    sys.exit(1)

queries = []
question = "Compare and answer based on the full content of these pages:"
args = sys.argv[1:]
i = 0
while i < len(args):
    if args[i] == "--question" and i + 1 < len(args):
        question = args[i + 1]
        i += 2
    else:
        queries.append(args[i])
        i += 1

def fetch_all_engines(queries):
    collected = []
    seen_urls = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        for q in queries:
            for engine in ENGINES:
                print(f"\033[90mSearching [{engine}]: {q}\033[0m")
                try:
                    results = list(DDGS().text(q, max_results=3, backend=engine))
                except Exception as e:
                    print(f"\033[90m  [{engine}] search failed: {e}\033[0m")
                    continue

                for idx, item in enumerate(results, 1):
                    url = item.get("href")
                    title = item.get("title", "")
                    if not url:
                        continue
                    if url in seen_urls:
                        print(f"\033[90m  [{engine} {idx}/3] Duplicate URL skipped: {url}\033[0m")
                        continue
                    seen_urls.add(url)

                    print(f"\033[90m  [{engine} {idx}/3] Fetching: {url}\033[0m")
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=20000)
                        page.wait_for_timeout(1500)
                        text = page.inner_text("body")
                        clean_text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
                        # Cap per page (~6,000 chars ≈ 1,500 tokens) so up to 9 pages fit in 16K context
                        clean_text = clean_text[:6000]
                        collected.append(
                            f"=== ENGINE: {engine.upper()} | QUERY: {q} | RESULT {idx}: {title} ({url}) ===\n{clean_text}"
                        )
                    except Exception as e:
                        print(f"\033[90m  Skipped {url}: {e}\033[0m")

        browser.close()
    return "\n\n".join(collected)

pages_dump = fetch_all_engines(queries)
if not pages_dump.strip():
    print("No page content could be retrieved.")
    sys.exit(1)

messages = [{
    "role": "user",
    "content": f"{pages_dump}\n\n---\n{question}"
}]

def ask():
    req = urllib.request.Request(
        API_URL,
        data=json.dumps({"model": MODEL, "messages": messages, "stream": True}).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    reply = []
    thinking = False
    with urllib.request.urlopen(req) as resp:
        for line in resp:
            if not line.strip():
                continue
            data = json.loads(line.decode("utf-8"))
            msg = data.get("message", {})
            if msg.get("thinking"):
                if not thinking:
                    print("\033[90mThinking...\033[0m", end="", flush=True)
                    thinking = True
            if msg.get("content"):
                if thinking:
                    print("\r\033[K", end="", flush=True)
                    thinking = False
                chunk = msg["content"]
                print(chunk, end="", flush=True)
                reply.append(chunk)
    print("\n")
    messages.append({"role": "assistant", "content": "".join(reply)})

ask()

while True:
    try:
        follow_up = input(">>> ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nBye!")
        break
    if not follow_up:
        continue
    if follow_up == "/bye":
        break
    if follow_up == "/clear":
        messages.clear()
        print("Context cleared.\n")
        continue
    messages.append({"role": "user", "content": follow_up})
    ask()
