#!/usr/bin/env bash
set -euo pipefail

base=https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1
case "${RUNNER_OS:?}" in
  Windows)
    platform=win32-x64
    suffix=.exe
    video=04e1307997530f9cf2fe35cba2ca7e8875ca91da02f89d6c7243df819c94ad00
    probe=3a7e2dc003dc2cd1472827e4c7c4f056ae1ae0ae7c5bbc580c99b49827351ba4
    ;;
  Linux)
    platform=linux-x64
    suffix=
    video=e7e7fb30477f717e6f55f9180a70386c62677ef8a4d4d1a5d948f4098aa3eb99
    probe=4f231a1960d83e403d08f7971e271707bec278a9ae18e21b8b5b03186668450d
    ;;
  *) exit 2 ;;
esac

mkdir -p .tools/bin
for name in ffmpeg ffprobe; do
  checksum=$video
  if [[ $name == ffprobe ]]; then checksum=$probe; fi
  dest=.tools/bin/$name$suffix
  curl -fsSL --retry 3 "$base/$name-$platform" -o "$dest.download"
  echo "$checksum  $dest.download" | sha256sum --check --status
  chmod +x "$dest.download"
  mv "$dest.download" "$dest"
done
