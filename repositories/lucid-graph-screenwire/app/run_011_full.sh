#!/usr/bin/env bash
set -e
APP="/home/nikoles16/Documents/ScreenWire AI/app"
LOG="/tmp/sw_011_full.log"
cd "$APP"

echo "[$(date +%H:%M:%S)] test011 START — all Haiku, full tuned pipeline" | tee -a "$LOG"

SW_PORT=8001 SW_SERVER_URL=http://localhost:8001 python3 run_pipeline.py --project sw_test011_blackhawk-jungle --model claude-haiku-4-5-20251001 2>&1 | tee -a "$LOG"

echo "[$(date +%H:%M:%S)] test011 COMPLETE" | tee -a "$LOG"
