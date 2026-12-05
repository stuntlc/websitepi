#!/bin/bash
if ! VAL=$(python3 /home/q/websd/piscripts/volt.py); then
    echo "Status: 500 Internal Server Error"
    echo "Content-Type: text/plain"
    echo ""
    echo "ERROR: Could not read the pack voltage."
    exit 1
fi
echo "Content-Type: text/plain"
echo ""
echo "sensor:$VAL"
