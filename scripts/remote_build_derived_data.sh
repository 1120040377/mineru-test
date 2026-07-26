#!/usr/bin/env bash
set -euo pipefail

source /root/autodl-tmp/mineru-bench/env.sh
cd "${MINERU_WORKSPACE}"

mkdir -p "${MINERU_BENCH_ROOT}/logs"
echo "derived_build_started=$(date --iso-8601=seconds)"

python -m py_compile \
  scripts/build_matched_pdf_pairs.py \
  scripts/build_pdf_corpus.py \
  scripts/build_server_test_manifests.py

echo "matched_pairs_started=$(date --iso-8601=seconds)"
python scripts/build_matched_pdf_pairs.py \
  --native-manifest manifests/public-native-text-balanced.csv \
  --native-index datasets/index/parsebench-2805a1d940f9/pdf_index.csv \
  --output-dir datasets/derived/parsebench-2805a1d940f9 \
  --manifest-dir manifests \
  --dpi 200 \
  --bundle-pages 50 200
echo "matched_pairs_completed=$(date --iso-8601=seconds)"

echo "quality_pdf_started=$(date --iso-8601=seconds)"
python scripts/build_pdf_corpus.py \
  --dataset-dir datasets/source/OmniDocBench-aa1ee96d106d \
  --sample-index datasets/index/aa1ee96d106d/sample_index.csv \
  --output-dir datasets/derived/aa1ee96d106d \
  --manifest-dir manifests \
  --skip-long
echo "quality_pdf_completed=$(date --iso-8601=seconds)"

echo "derived_sizes:"
du -sh datasets/derived
echo "derived_file_counts:"
find datasets/derived -type f | wc -l
echo "derived_sha_manifests:"
find datasets/derived -type f -name 'SHA256SUMS' -print -exec wc -l {} \;
df -h "${MINERU_BENCH_ROOT}"
echo "derived_build_completed=$(date --iso-8601=seconds)"
touch "${MINERU_BENCH_ROOT}/logs/derived-build.success"
