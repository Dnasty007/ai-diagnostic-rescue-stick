#!/bin/sh
# Copy the project onto a Ventoy data partition. Does not partition or format.
# Usage: ./builder/build-usb.sh [/mount/point] [--download-runtime] [--download-model]

set -eu
REPO=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
TARGET="${1:-$REPO/staging/usb-root}"
case "${1:-}" in
  --*) TARGET="$REPO/staging/usb-root" ;;
esac
DOWNLOAD_RUNTIME=0
DOWNLOAD_MODEL=0
for arg in "$@"; do
  case "$arg" in
    --download-runtime) DOWNLOAD_RUNTIME=1 ;;
    --download-model) DOWNLOAD_MODEL=1 ;;
  esac
done

STICK="$TARGET/rescue-stick"
mkdir -p "$STICK/models" "$STICK/logs" "$STICK/runtime" "$TARGET/ISOs" "$TARGET/autorun"
copy_tree() {
  src=$1
  dest=$2
  mkdir -p "$dest"
  find "$src" -type f ! -name '*.gguf' ! -name '*.pyc' ! -path '*/__pycache__/*' -print | while IFS= read -r file; do
    rel=${file#"$src"/}
    mkdir -p "$dest/$(dirname "$rel")"
    cp "$file" "$dest/$rel"
  done
}
for dir in rescue_agent ui launch live docs builder tests examples models runtime; do
  copy_tree "$REPO/$dir" "$STICK/$dir"
done
for file in README.md SAFETY.md LICENSE requirements.txt requirements-obd.txt rescue.json .gitignore; do
  if [ -f "$REPO/$file" ]; then
    cp "$REPO/$file" "$STICK/$file"
  fi
done
cp "$REPO/live/autorun/autorun0" "$TARGET/autorun/autorun0"
rm -f "$TARGET/autorun/autorun-rescue"

if [ "$DOWNLOAD_RUNTIME" -eq 1 ] || [ "$DOWNLOAD_MODEL" -eq 1 ]; then
  python3 - "$REPO" "$STICK" "$DOWNLOAD_RUNTIME" "$DOWNLOAD_MODEL" <<'PY'
import hashlib, json, sys, tarfile, urllib.request
from pathlib import Path
repo, stick, want_runtime, want_model = sys.argv[1:]
manifest = json.loads((Path(repo) / "builder" / "manifest.json").read_text(encoding="utf-8"))
stick = Path(stick)

def fetch(url, dest: Path):
    print("Downloading", url)
    dest.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(url, dest)

def digest(path: Path) -> str:
    hashed = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hashed.update(chunk)
    return hashed.hexdigest()

def check(path: Path, expected: str):
    if not expected:
        raise SystemExit(f"No SHA256 pin for {path}")
    if digest(path) != expected:
        path.unlink()
        raise SystemExit(f"SHA256 mismatch for {path}")

if want_runtime == "1":
    spec = manifest["llama"]["linux"]
    archive = stick / "runtime" / "llama.tar.gz"
    fetch(spec["url"], archive)
    check(archive, spec["sha256"])
    with tarfile.open(archive) as handle:
        handle.extractall(stick / "runtime" / "llama")
    archive.unlink()
if want_model == "1":
    spec = manifest["model"]
    dest = stick / "models" / spec["file"]
    partial = dest.with_name(dest.name + ".partial")
    ready = dest.is_file()
    if ready:
        try:
            check(dest, spec["sha256"])
        except SystemExit:
            ready = False
    if not ready:
        fetch(spec["url"], partial)
        check(partial, spec["sha256"])
        partial.replace(dest)
PY
fi

cat > "$TARGET/START-HERE.txt" <<'EOF'
AI Diagnostic Rescue Stick

If the installed system still boots, run rescue-stick/launch/rescue-stick.sh
If it does not boot, start SystemRescue from this USB and read rescue-stick/docs/BOOT.md
The stick starts in read-only mode. It does not program vehicles.
This builder does not format the drive. Install Ventoy yourself.
EOF

echo "Staged $STICK"
echo "This builder did not partition or format anything."
