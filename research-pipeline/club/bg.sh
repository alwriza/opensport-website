#!/bin/bash
# Run a command detached from the notebook cell (IPython refuses a trailing &):
#   bash bg.sh LOGFILE command args...
# The job gets its own session and a second to start: when this script was the last command of
# a "!" line, the closing pty hung the job up before nohup had started, and it died without a log.
log=$1; shift
setsid nohup "$@" > "$log" 2>&1 < /dev/null &
echo "started pid $! -> $log"
sleep 1
