#!/bin/bash
cd "$(dirname "$0")/../.." || exit 1
exec ./launch/rescue-stick.sh --no-browser
