#!/bin/sh

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if weather=$(sh "$SCRIPT_DIR/../piscripts/meteo" 2>&1); then
    printf 'Content-Type: text/plain; charset=utf-8\n\n%s\n' "$weather"
else
    printf 'Status: 502 Bad Gateway\nContent-Type: text/plain; charset=utf-8\n\n'
    printf 'Weather unavailable: %s\n' "$weather"
fi
