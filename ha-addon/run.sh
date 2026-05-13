#!/bin/sh
set -e

OPTIONS=/data/options.json

get_option() {
    python3 -c "
import json, sys
try:
    d = json.load(open('$OPTIONS'))
    v = d.get('$1')
    print(v if v is not None else '$2')
except Exception:
    print('$2')
"
}

if [ -f "$OPTIONS" ]; then
    export FINGERD_PROXY_HOSTNAME=$(get_option proxy_hostname "finger.example.com")
    export FINGERD_REQUEST_TIMEOUT=$(get_option request_timeout 10)
    export FINGERD_RATE_LIMIT_WINDOW=$(get_option rate_limit_window 60)
    export FINGERD_RATE_LIMIT_MAX=$(get_option rate_limit_max 20)
    export FINGERD_MAX_POSTS=$(get_option max_posts 5)
    export FINGERD_LINE_WIDTH=$(get_option line_width 72)
fi

exec python3 /app/fingerd.py
