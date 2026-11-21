#!/usr/bin/env bash
set -e
APP="/home/nikoles16/Documents/ScreenWire AI/app"
LOG="/tmp/sw_011_resume.log"
cd "$APP"

echo "[$(date +%H:%M:%S)] test011 RESUME — from Phase 4 (default port)" | tee "$LOG"

python3 run_pipeline.py --project sw_test011_blackhawk-jungle --model claude-haiku-4-5-20251001 --phase 4 2>&1 | tee -a "$LOG"

echo "[$(date +%H:%M:%S)] test011 COMPLETE" | tee -a "$LOG"
