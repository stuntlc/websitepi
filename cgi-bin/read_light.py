#!/bin/bash
if ! VAL=$(python3 /home/q/websd/piscripts/light.py); then
    echo "Status: 500 Internal Server Error"
    echo "Content-Type: text/plain"
    echo ""
    echo "ERROR: Could not read the Pi light sensor."
    exit 1
fi
echo "Content-Type: text/plain"
echo ""
echo "sensor:$VAL"
