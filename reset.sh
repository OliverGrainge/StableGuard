#!/usr/bin/env bash
# Remove the database and uploaded files to start fresh.

rm -f data/stableguard.db && echo "Database removed" || echo "No database found"
rm -rf profiles/ && echo "Profiles removed" || echo "No profiles found"
rm -rf frames/ && echo "Frames removed" || echo "No frames found"
