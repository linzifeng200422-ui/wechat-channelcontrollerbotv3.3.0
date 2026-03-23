#!/bin/bash
pkill -f run_3_mins.sh
curl -s -X POST -H "Content-Type: application/json" -d '{"guaranteed_reply_mins": 1}' http://127.0.0.1:8080/api/start
echo "Bot started for 3 minutes at $(date)"
sleep 180
curl -s -X POST -H "Content-Type: application/json" -d '{}' http://127.0.0.1:8080/api/stop
echo "Bot stopped at $(date)"
