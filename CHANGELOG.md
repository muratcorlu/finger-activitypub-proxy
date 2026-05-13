# Changelog

## [1.0.2] - 2026-05-13

### Fixed
- Server now listens on all interfaces (IPv4 + IPv6) by default, fixing
  "Connection reset by peer" errors when macOS resolves `homeassistant.local`
  to an IPv6 link-local address via mDNS/Bonjour

## [1.0.1] - 2026-05-13

### Fixed
- Replaced deprecated `build.yaml` with a direct `FROM python:3.12-alpine`
  in the Dockerfile — the HA-specific base image tag (`3.12`) did not exist,
  causing the build to fail with "image not found"
- Rewrote `run.sh` to read `/data/options.json` directly using Python instead
  of `bashio`, which is only available in HA base images
- Removed deprecated `armv7`, `armhf`, `i386` entries from `arch` in config.yaml

## [1.0.0] - 2026-05-13

### Added
- Initial release with Docker and Home Assistant App support
- All configuration via `FINGERD_*` environment variables
- `Dockerfile` and `docker-compose.yml` for standalone deployment
- HA App support via `ha-addon/` directory (config.yaml, Dockerfile, run.sh)
- `repository.yaml` for installation via the HA App Store
