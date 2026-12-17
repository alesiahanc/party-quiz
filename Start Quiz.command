#!/bin/bash
# Double-click me to start the quiz. Keep this window open while you play.
cd "$(dirname "$0")" || exit 1
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
if [ "$(uname)" = "Darwin" ] && [ "$(command -v python3)" = "/usr/bin/python3" ] && ! xcode-select -p >/dev/null 2>&1; then
  echo "The quiz needs Apple's free Command Line Tools (one-time install)."
  echo "Press Install in the window that opens, wait for it to finish,"
  echo "then double-click Start Quiz again."
  xcode-select --install
  read -n 1 -s -r -p "Press any key to close."
  exit 0
fi
python3 app/server.py
echo
read -n 1 -s -r -p "The quiz has stopped. Press any key to close."
