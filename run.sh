#!/usr/bin/env bash
# Resumable, connection-drop-proof runner for the V Rides segment batch.
# Invoked by cron under flock so ticks never overlap; each tick resumes where the last stopped.
cd /mnt/projects/dev/vrides-segment || exit 1
exec /mnt/projects/dev/cigar-aficionado-db/.venv/bin/python batch.py
