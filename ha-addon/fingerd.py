#!/usr/bin/env python3
"""
fingerd.py — ActivityPub WebFinger proxy over classic Finger protocol (RFC 1288)
Listens on TCP port 79. Accepts queries like:
  finger synapsmedia@synapsmedia.com@finger.fedi.pub
  finger @finger.fedi.pub                  (shows help)
  finger user@mastodon.social@finger.fedi.pub
"""

import asyncio
import json
import logging
import os
import re
import sys
import textwrap
import urllib.parse
from datetime import datetime, timezone

import aiohttp

# ── Config ─────────────────────────────────────────────────────────────────────
HOST              = os.environ.get("FINGERD_HOST", "")  # empty = all interfaces (IPv4 + IPv6)
PORT              = int(os.environ.get("FINGERD_PORT", "79"))
PROXY_HOSTNAME    = os.environ.get("FINGERD_PROXY_HOSTNAME", "finger.fedi.pub")
REQUEST_TIMEOUT   = aiohttp.ClientTimeout(total=int(os.environ.get("FINGERD_REQUEST_TIMEOUT", "10")))
RATE_LIMIT_WINDOW = int(os.environ.get("FINGERD_RATE_LIMIT_WINDOW", "60"))
RATE_LIMIT_MAX    = int(os.environ.get("FINGERD_RATE_LIMIT_MAX", "20"))
MAX_QUERY_BYTES   = 256
LINE_WIDTH        = int(os.environ.get("FINGERD_LINE_WIDTH", "72"))
MAX_POSTS         = int(os.environ.get("FINGERD_MAX_POSTS", "5"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("fingerd")

# ── Rate limiter ───────────────────────────────────────────────────────────────
class RateLimiter:
    def __init__(self):
        self._buckets: dict[str, list[float]] = {}

    def allow(self, ip: str) -> bool:
        now = asyncio.get_event_loop().time()
        bucket = self._buckets.get(ip, [])
        bucket = [t for t in bucket if now - t < RATE_LIMIT_WINDOW]
        if len(bucket) >= RATE_LIMIT_MAX:
            self._buckets[ip] = bucket
            return False
        bucket.append(now)
        self._buckets[ip] = bucket
        return True

rate_limiter = RateLimiter()

# ── Formatting helpers ─────────────────────────────────────────────────────────
def rule(char="─", width=LINE_WIDTH) -> str:
    return char * width

def wrap(text: str, indent: str = "  ") -> str:
    if not text:
        return ""
    # strip HTML tags (AP summaries often contain them)
    clean = re.sub(r"<[^>]+>", "", text)
    clean = clean.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    clean = clean.replace("&quot;", '"').replace("&#39;", "'").replace("&apos;", "'")
    clean = re.sub(r"\s+", " ", clean).strip()
    return textwrap.fill(clean, width=LINE_WIDTH - len(indent),
                         initial_indent=indent, subsequent_indent=indent)

def fmt_help() -> str:
    return "\r\n".join([
        rule("═"),
        f"  ActivityPub WebFinger Proxy  —  {PROXY_HOSTNAME}",
        rule("═"),
        "",
        "  Query any ActivityPub/Fediverse account with the finger protocol.",
        "",
        "  Usage:",
        f"    finger user@domain@{PROXY_HOSTNAME}",
        "",
        "  Examples:",
        f"    finger alice@mastodon.social@{PROXY_HOSTNAME}",
        f"    finger somebody@fosstodon.org@{PROXY_HOSTNAME}",
        f"    finger author@pixelfed.social@{PROXY_HOSTNAME}",
        "",
        "  The proxy resolves WebFinger on the target domain and fetches",
        "  the ActivityPub actor, returning a plain-text profile summary.",
        "",
        "  Notes:",
        "    · Connection is unencrypted (finger protocol, RFC 1288)",
        "    · Only public profile information is returned",
        "    · Rate limited to avoid abuse",
        "",
        rule("─"),
        "",
    ]) + "\r\n"

def fmt_error(msg: str) -> str:
    return f"\r\n  Error: {msg}\r\n\r\n"

def fmt_date(iso: str) -> str:
    """Turn an ISO 8601 timestamp into a readable short form."""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return iso[:16] if iso else ""

def extract_post_text(obj: dict) -> str:
    """Pull plain text out of an AP Note/Article object."""
    # prefer name (Article title) then content
    content = obj.get("name") or obj.get("content") or obj.get("summary") or ""
    return content

def fmt_posts(posts: list[dict]) -> list[str]:
    lines = []
    for i, post in enumerate(posts[:MAX_POSTS], 1):
        # unwrap Create{Note} if needed
        obj = post
        if post.get("type") == "Create":
            obj = post.get("object", post)
        if isinstance(obj, str):
            continue  # just a URL, can't display

        post_type = obj.get("type", "Note")
        published = fmt_date(obj.get("published", ""))
        url       = obj.get("url") or obj.get("id", "")
        sensitive = obj.get("sensitive", False)
        cw        = obj.get("summary", "") if sensitive else ""

        text = extract_post_text(obj)
        text_clean = re.sub(r"<[^>]+>", " ", text)
        text_clean = re.sub(r"&amp;", "&", text_clean)
        text_clean = re.sub(r"&lt;",  "<", text_clean)
        text_clean = re.sub(r"&gt;",  ">", text_clean)
        text_clean = re.sub(r"&quot;", '"', text_clean)
        text_clean = re.sub(r"&#39;|&apos;", "'", text_clean)
        text_clean = re.sub(r"\s+", " ", text_clean).strip()

        if not text_clean:
            continue

        lines.append(f"  [{i}] {published}  {post_type}")
        if cw:
            lines.append(f"  CW: {cw}")
        # wrap body with hanging indent
        wrapped = textwrap.fill(
            text_clean,
            width=LINE_WIDTH - 4,
            initial_indent="    ",
            subsequent_indent="    ",
        )
        lines.append(wrapped)
        if url:
            lines.append(f"    → {url}")
        if i < min(MAX_POSTS, len(posts)):
            lines.append("")
    return lines

def fmt_actor(handle: str, webfinger: dict, actor: dict, posts: list[dict]) -> str:
    lines = []

    name        = actor.get("name") or actor.get("preferredUsername") or ""
    username    = actor.get("preferredUsername", "")
    summary     = actor.get("summary", "")
    actor_url   = actor.get("url") or actor.get("id", "")
    actor_type  = actor.get("type", "Person")
    locked      = actor.get("manuallyApprovesFollowers", False)
    is_bot      = actor.get("bot", False) or actor_type in ("Service", "Application")
    created     = actor.get("published", "")

    attachments = actor.get("attachment", [])
    tags = [t.get("name", "") for t in actor.get("tag", [])
            if t.get("type") == "Hashtag"]

    lines.append(rule("═"))
    header = f"  {name}"
    if username:
        header += f"  (@{username}@{handle.split('@')[-1]})"
    lines.append(header)
    lines.append(rule("─"))

    lines.append(f"  Type       : {actor_type}" +
                 (" [BOT]" if is_bot else "") +
                 (" [LOCKED]" if locked else ""))
    if created:
        lines.append(f"  Joined     : {created[:10]}")
    lines.append(f"  Profile    : {actor_url}")

    if attachments:
        lines.append(rule("─"))
        lines.append("  Fields:")
        for att in attachments:
            k = re.sub(r"<[^>]+>", "", att.get("name", "")).strip()
            v = re.sub(r"<[^>]+>", "", att.get("value", "")).strip()
            if k and v:
                lines.append(f"    {k:<16}: {v}")

    if summary:
        lines.append(rule("─"))
        lines.append("  Bio:")
        lines.append(wrap(summary))

    if tags:
        lines.append(rule("─"))
        lines.append("  Tags: " + "  ".join(tags[:12]))

    if posts:
        lines.append(rule("─"))
        lines.append(f"  Recent posts ({len(posts)} shown):")
        lines.append("")
        lines.extend(fmt_posts(posts))

    lines.append(rule("═"))
    lines.append("")

    return "\r\n".join(lines) + "\r\n"

# ── WebFinger + ActivityPub fetching ───────────────────────────────────────────
async def fetch_webfinger(session: aiohttp.ClientSession, user: str, domain: str) -> dict:
    resource = f"acct:{user}@{domain}"
    url = f"https://{domain}/.well-known/webfinger?{urllib.parse.urlencode({'resource': resource})}"
    log.info("WebFinger: GET %s", url)
    async with session.get(
        url,
        headers={"Accept": "application/jrd+json, application/json"},
        timeout=REQUEST_TIMEOUT,
        ssl=True,
    ) as resp:
        if resp.status != 200:
            raise ValueError(f"WebFinger returned HTTP {resp.status} for {resource}")
        return await resp.json(content_type=None)

async def fetch_actor(session: aiohttp.ClientSession, webfinger: dict) -> dict:
    # find the self link with AP content type
    actor_url = None
    for link in webfinger.get("links", []):
        if (link.get("rel") == "self" and
                "activity" in link.get("type", "").lower()):
            actor_url = link.get("href")
            break
    if not actor_url:
        raise ValueError("No ActivityPub actor link found in WebFinger response")
    log.info("Actor: GET %s", actor_url)
    async with session.get(
        actor_url,
        headers={"Accept": 'application/activity+json, application/ld+json; profile="https://www.w3.org/ns/activitystreams"'},
        timeout=REQUEST_TIMEOUT,
        ssl=True,
    ) as resp:
        if resp.status != 200:
            raise ValueError(f"Actor endpoint returned HTTP {resp.status}")
        return await resp.json(content_type=None)

async def fetch_outbox(session: aiohttp.ClientSession, actor: dict) -> list[dict]:
    """
    Fetch the outbox and return a flat list of recent post objects.
    Handles both OrderedCollection and OrderedCollectionPage structures,
    and the common pattern where the outbox itself is a page stub that
    points to a `first` page URL.
    """
    outbox_url = actor.get("outbox")
    if not outbox_url:
        return []

    AP_HEADERS = {"Accept": 'application/activity+json, application/ld+json; profile="https://www.w3.org/ns/activitystreams"'}

    try:
        log.info("Outbox: GET %s", outbox_url)
        async with session.get(outbox_url, headers=AP_HEADERS,
                               timeout=REQUEST_TIMEOUT, ssl=True) as resp:
            if resp.status != 200:
                return []
            outbox = await resp.json(content_type=None)
    except Exception as e:
        log.warning("Outbox fetch failed: %s", e)
        return []

    # Some servers return a stub collection with a `first` link
    items = outbox.get("orderedItems") or outbox.get("items") or []
    if not items:
        first = outbox.get("first")
        if first and isinstance(first, str):
            try:
                log.info("Outbox first page: GET %s", first)
                async with session.get(first, headers=AP_HEADERS,
                                       timeout=REQUEST_TIMEOUT, ssl=True) as resp2:
                    if resp2.status == 200:
                        page = await resp2.json(content_type=None)
                        items = page.get("orderedItems") or page.get("items") or []
            except Exception as e:
                log.warning("Outbox first-page fetch failed: %s", e)
        elif first and isinstance(first, dict):
            items = first.get("orderedItems") or first.get("items") or []

    # Keep only public Create{Note/Article} and Note/Article activities
    posts = []
    for item in items:
        if isinstance(item, str):
            continue
        t = item.get("type", "")
        if t == "Create":
            obj = item.get("object", {})
            if isinstance(obj, dict) and obj.get("type") in ("Note", "Article", "Page"):
                # skip non-public items
                to = obj.get("to") or []
                if "https://www.w3.org/ns/activitystreams#Public" in to or \
                   "as:Public" in to or \
                   "Public" in to:
                    posts.append(item)
        elif t in ("Note", "Article", "Page"):
            to = item.get("to") or []
            if "https://www.w3.org/ns/activitystreams#Public" in to or \
               "as:Public" in to or \
               "Public" in to:
                posts.append(item)
        if len(posts) >= MAX_POSTS:
            break

    return posts
def parse_query(raw: str) -> tuple[str | None, str | None]:
    """
    Returns (user, domain) or (None, None) for a help/empty query.
    raw is the stripped query line, e.g. "alice@mastodon.social" or "/W alice@mastodon.social"
    """
    # strip /W flag
    q = re.sub(r"^/[Ww]\s*", "", raw).strip()
    if not q:
        return None, None
    # expect user@domain
    m = re.match(r"^([^@\s]+)@([^@\s]+)$", q)
    if not m:
        return None, None
    return m.group(1), m.group(2)

# ── Connection handler ─────────────────────────────────────────────────────────
async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    peer = writer.get_extra_info("peername")
    ip = peer[0] if peer else "unknown"
    log.info("Connection from %s", ip)

    try:
        if not rate_limiter.allow(ip):
            log.warning("Rate limit exceeded for %s", ip)
            writer.write(fmt_error("Rate limit exceeded. Please try again later.").encode())
            await writer.drain()
            return

        try:
            raw_bytes = await asyncio.wait_for(reader.readline(), timeout=5)
        except asyncio.TimeoutError:
            writer.write(fmt_error("Query timeout.").encode())
            await writer.drain()
            return

        if len(raw_bytes) > MAX_QUERY_BYTES:
            writer.write(fmt_error("Query too long.").encode())
            await writer.drain()
            return

        raw = raw_bytes.decode("utf-8", errors="replace").strip()
        log.info("Query from %s: %r", ip, raw)

        user, domain = parse_query(raw)

        if user is None:
            # empty or unparseable → show help
            writer.write(fmt_help().encode())
            await writer.drain()
            return

        # validate domain is sane
        if not re.match(r"^[a-zA-Z0-9._-]+$", domain) or len(domain) > 253:
            writer.write(fmt_error(f"Invalid domain: {domain!r}").encode())
            await writer.drain()
            return

        async with aiohttp.ClientSession() as session:
            try:
                wf = await fetch_webfinger(session, user, domain)
                actor = await fetch_actor(session, wf)
                posts = await fetch_outbox(session, actor)
                handle_str = f"{user}@{domain}"
                response = fmt_actor(handle_str, wf, actor, posts)
            except aiohttp.ClientConnectorError as e:
                response = fmt_error(f"Could not connect to {domain}: {e}")
            except aiohttp.ClientSSLError:
                response = fmt_error(f"TLS error connecting to {domain}")
            except asyncio.TimeoutError:
                response = fmt_error(f"Timeout fetching profile from {domain}")
            except ValueError as e:
                response = fmt_error(str(e))
            except Exception as e:
                log.exception("Unexpected error for %s@%s", user, domain)
                response = fmt_error(f"Unexpected error: {type(e).__name__}")

        writer.write(response.encode("utf-8", errors="replace"))
        await writer.drain()

    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass

# ── Main ───────────────────────────────────────────────────────────────────────
async def main():
    # None binds to all interfaces (IPv4 + IPv6); explicit HOST overrides
    host = HOST if HOST else None
    server = await asyncio.start_server(handle, host, PORT)
    addrs = ", ".join(str(s.getsockname()) for s in server.sockets)
    log.info("fingerd listening on %s", addrs)
    async with server:
        await server.serve_forever()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Shutting down.")