#!/usr/bin/env bash
# Re-run the self-test end to end (needs network for the two arXiv PDFs, python3, pdftotext).
# Usage: bash benchmark/reproduce.sh [/tmp/npe-bench]
set -euo pipefail
SK="$(cd "$(dirname "$0")/.." && pwd)"
W="${1:-/tmp/npe-bench}"
mkdir -p "$W"
fetch() { [ -f "$W/$2" ] || curl -sSL -o "$W/$2" "$1"; echo "$3  $W/$2" | sha256sum -c -; }
fetch https://arxiv.org/pdf/1809.06532v1 1809.06532v1.pdf 1fc89a328f149cba9509ff05b24c314abb73611d896f9d5a5f137affa998da7c
fetch https://arxiv.org/pdf/1706.03762v7 1706.03762v7.pdf bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697
NPE="python3 $SK/scripts/npe.py"
export SOURCE_DATE_EPOCH=1764547200
rm -rf "$W/A" "$W/Av" "$W/B"
$NPE index --input "$W/1809.06532v1.pdf" --work "$W/A" --output "$W/A/checkpoint.json" >/dev/null
$NPE build --draft "$SK/examples/real-paper-1809.06532/draft.json" --work "$W/A" --out "$W/A/out/result.json" --quiet
$NPE index --input "$W/1809.06532v1.pdf" --work "$W/Av" --output "$W/Av/checkpoint.json" >/dev/null
$NPE build --draft "$SK/benchmark/paper-A-1809.06532/verification_draft.json" --work "$W/Av" --out "$W/Av/out/result.json" --quiet
$NPE index --layout --input "$W/1706.03762v7.pdf" --work "$W/B" --output "$W/B/checkpoint.json" >/dev/null
$NPE build --draft "$SK/benchmark/paper-B-1706.03762/skill_draft.json" --work "$W/B" --out "$W/B/out/result.json" --quiet
python3 "$SK/benchmark/compare.py" --work "$W/A" --baseline "$SK/benchmark/paper-A-1809.06532/baseline_output.json" --skill "$W/A/result.full.json" --out "$W/compare-A.json" >/dev/null
python3 "$SK/benchmark/compare.py" --work "$W/B" --baseline "$SK/benchmark/paper-B-1706.03762/baseline_output.json" --skill "$W/B/result.full.json" --out "$W/compare-B.json" >/dev/null
echo "comparisons written to $W/compare-A.json and $W/compare-B.json"
