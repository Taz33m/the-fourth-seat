#!/bin/zsh
# npm install once, then ./build.sh [ART_FOLDER]: bundles the room into dist/
cd "$(dirname "$0")"
node_modules/.bin/esbuild src/main.js --bundle --minify --format=iife --target=es2022 --outfile=dist/game.js --log-level=warning && cp src/index.html src/PublicSans.woff2 dist/ && if [ -n "$1" ]; then rm -rf dist/art && cp -R "$1" dist/art; fi
