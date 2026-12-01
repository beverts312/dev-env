# be
# bemini opens be's 1280x480 mini dashboard in a Chrome app window (no tabs or address bar).
# Args: the window's x and y, to place it on the third monitor (default 0 0), e.g. `bemini 2560 0`.
# Start `be server` first; BE_URL overrides the address.
bemini() {
  open -na "Google Chrome" --args \
    --app="${BE_URL:-http://127.0.0.1:8765}/mini" \
    --window-size=1280,480 \
    --window-position="${1:-0},${2:-0}"
}
