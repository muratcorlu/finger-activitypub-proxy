# fingerd — ActivityPub over Finger Protocol

A proxy server that bridges the classic [Finger protocol](https://datatracker.ietf.org/doc/html/rfc1288) (RFC 1288, 1991) with the modern [ActivityPub](https://www.w3.org/TR/activitypub/) Fediverse. Query any Mastodon, Ghost, Pleroma, Misskey, or other ActivityPub-compatible account from your terminal using the same protocol ARPANET users had in 1971.

```
$ finger murat@muratcorlu.com@finger.fedi.pub

════════════════════════════════════════════════════════════════════════
  Murat Çorlu  (@murat@muratcorlu.com)
────────────────────────────────────────────────────────────────────────
  Type       : Person
  Joined     : 2024-11-14
  Profile    : https://muratcorlu.com/
────────────────────────────────────────────────────────────────────────
  Bio:
  Software engineer and entrepreneur based in The Netherlands. Founder
  of synapsmedia.com, a Managed Hosting for Ghost CMS
────────────────────────────────────────────────────────────────────────
  Recent posts (5 shown):

  [1] 2026-04-12 07:00 UTC  Article
    Ghost Theme Editor
    → https://muratcorlu.com/ghost-theme-editor/
...
════════════════════════════════════════════════════════════════════════
```

## How it works

The finger protocol speaks raw TCP on port 79. A client connects, sends a one-line query (`user@domain\r\n`), and waits for a plain-text response. This server:

1. Parses the incoming `user@domain` query
2. Resolves the account via **WebFinger** at `https://domain/.well-known/webfinger`
3. Fetches the **ActivityPub actor** JSON from the discovered endpoint
4. Fetches the actor's public **outbox** and extracts recent public posts
5. Formats everything as 72-column plain ASCII and returns it over the TCP connection

No persistent state, no database, no authentication. Public profiles only.

## Try it

A public instance is running at **`finger.fedi.pub`**. You can use it right now:

```bash
# Any Mastodon account
finger alice@mastodon.social@finger.fedi.pub

# Fosstodon
finger somebody@fosstodon.org@finger.fedi.pub

# Ghost blog with ActivityPub
finger author@ghost.io@finger.fedi.pub

# Misskey / Calckey
finger user@misskey.io@finger.fedi.pub

# Show help / usage info
finger @finger.fedi.pub
```

Don't have the `finger` command? On most systems:

```bash
# Debian / Ubuntu
apt install finger

# macOS (via Homebrew)
brew install inetutils

# Or just use netcat
echo "alice@mastodon.social" | nc finger.fedi.pub 79
```

## Requirements

- Python 3.10+
- [`aiohttp`](https://docs.aiohttp.org/)

```bash
apt install python3-aiohttp
# or
pip install aiohttp
```

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/yourname/finger-activitypub-proxy
cd finger-activitypub-proxy

# 2. Create a dedicated system user
useradd --system --no-create-home --shell /usr/sbin/nologin fingerd

# 3. Install files
mkdir -p /opt/fingerd
cp src/fingerd.py /opt/fingerd/
cp src/fingerd.service /etc/systemd/system/

# 4. Open the firewall (Optional - if you have ufw enabled)
ufw allow 79/tcp

# 5. Enable and start
systemctl daemon-reload
systemctl enable --now fingerd
```

## Configuration

All configuration is at the top of `fingerd.py`:

| Variable | Default | Description |
|---|---|---|
| `HOST` | `0.0.0.0` | Address to listen on |
| `PORT` | `79` | TCP port (finger standard) |
| `PROXY_HOSTNAME` | `finger.fedi.pub` | Your hostname, shown in help text |
| `REQUEST_TIMEOUT` | `10s` | Timeout for upstream HTTP requests |
| `RATE_LIMIT_WINDOW` | `60s` | Rolling window for rate limiting |
| `RATE_LIMIT_MAX` | `20` | Max requests per IP per window |
| `MAX_POSTS` | `5` | Recent posts to fetch and display |
| `LINE_WIDTH` | `72` | Wrap width for text output |

Change `PROXY_HOSTNAME` to your own domain before deploying.

## Systemd service

The included `fingerd.service` unit runs the daemon as an unprivileged user while still allowing it to bind to port 79 via `CAP_NET_BIND_SERVICE`. It also applies several hardening options:

```ini
AmbientCapabilities=CAP_NET_BIND_SERVICE
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
```

Check logs with:

```bash
journalctl -u fingerd -f
```

## Why this doesn't work behind a CDN

The finger protocol sends a bare query line with no `Host` header and no SNI — just `username@domain\r\n` over a raw TCP socket. CDNs like Cloudflare operate at the HTTP layer and require a hostname to route incoming connections to the right backend. Without a `Host` header, they have no way to identify the traffic.

This means you **must** expose port 79 directly from your server's public IP. Use a DNS-only (grey-cloud) A record pointing straight at your VPS — do not proxy it through Cloudflare or any other HTTP-based CDN.

Cloudflare Spectrum can proxy arbitrary TCP ports, but it requires an Enterprise plan. For a finger daemon, the simplest approach is a cheap VPS with a direct A record.

HTTPS traffic for a companion web page can still go through Cloudflare normally — just keep the finger address DNS-only.

## Compatibility notes

ActivityPub is a standard but implementations vary. The proxy handles the most common quirks:

- **Outbox structure**: some servers return items directly in `orderedItems`; others return a stub collection with a `first` URL pointing to the actual page
- **Public audience URI**: Mastodon uses the full `https://www.w3.org/ns/activitystreams#Public` URI; other servers use `as:Public` or just `"Public"`
- **HTML in bios and post content**: AP summaries are often HTML fragments — these are stripped to plain text before display
- **Ghost**: exposes ActivityPub via `/.ghost/activitypub/` — works fine
- **Pleroma / Akkoma**: may return empty outboxes depending on server configuration; the profile will still display without the posts section

## Security considerations

- The connection from the **client to this server is unencrypted** (finger is plaintext by design). Only public profile data is ever returned, so this is acceptable.
- Outbound requests to ActivityPub servers are made over **TLS**.
- The server rate-limits by IP (20 req/min by default) to prevent use as an open proxy for enumerating/probing arbitrary domains.
- Queries are validated: domain names must match `[a-zA-Z0-9._-]+` and queries are capped at 256 bytes.

## License

MIT
