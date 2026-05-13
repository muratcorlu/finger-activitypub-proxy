#!/usr/bin/with-contenv bashio

export FINGERD_PROXY_HOSTNAME=$(bashio::config 'proxy_hostname')
export FINGERD_REQUEST_TIMEOUT=$(bashio::config 'request_timeout')
export FINGERD_RATE_LIMIT_WINDOW=$(bashio::config 'rate_limit_window')
export FINGERD_RATE_LIMIT_MAX=$(bashio::config 'rate_limit_max')
export FINGERD_MAX_POSTS=$(bashio::config 'max_posts')
export FINGERD_LINE_WIDTH=$(bashio::config 'line_width')

bashio::log.info "Starting fingerd on port 79 for ${FINGERD_PROXY_HOSTNAME}"

exec python3 /app/fingerd.py
