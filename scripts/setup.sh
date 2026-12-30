#!/usr/bin/env bash
# Downloads the two free models the system needs: MPFB (3D humans, CC0 assets) and Kokoro (voice, Apache-2.0).
set -euo pipefail
cd "$(dirname "$0")/.."
MPFB_COMMIT=33c2ef9af463d4e3c245026dfb5e27902584102c
KOKORO=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1
mkdir -p vendor/kokoro
if [ ! -f vendor/mpfb2/src/mpfb/__init__.py ]; then
  rm -rf vendor/mpfb2
  git init -q vendor/mpfb2
  git -C vendor/mpfb2 fetch -q --depth 1 https://github.com/makehumancommunity/mpfb2 "$MPFB_COMMIT"
  git -C vendor/mpfb2 checkout -q FETCH_HEAD
  rm -rf vendor/mpfb2/.git
fi
get() { [ -f "vendor/kokoro/$1" ] || curl -fsSL --retry 5 --retry-all-errors -o "vendor/kokoro/$1" "$KOKORO/$1"; }
get kokoro-v1.0.onnx
get voices-v1.0.bin
sha256sum -c - <<SUM
beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a  vendor/kokoro/kokoro-v1.0.onnx
bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d  vendor/kokoro/voices-v1.0.bin
SUM
echo "Setup complete."
