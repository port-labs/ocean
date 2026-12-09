#!/usr/bin/env bash

# Balanced partitioning of a JSON string array across CI matrix shards.
#
# Example (in a workflow step after checkout):
#   source scripts/ci/integration_shard.sh
#   map_integration_shard folders "$INTEGRATIONS" "$SHARD" "$SHARD_COUNT"
#
# shard and shard_count are zero-based indices; shard_count is the matrix size
# (e.g. 10 jobs with shard in 0..9). Set INTEGRATION_SHARD_COUNT once per workflow
# (workflow env) and pass it here and when generating matrix indices in a prepare job.

INTEGRATION_SHARD_COUNT_DEFAULT="${INTEGRATION_SHARD_COUNT_DEFAULT:-10}"

# JSON array [0..count-1] for strategy.matrix (prepare job output; source this file after checkout).
integration_shard_matrix_json() {
  local shard_count="$1"
  jq -nc --argjson count "$shard_count" '[range(0; $count)]'
}

# Populate a bash array with this shard's items. FOLDER_ARRAY_NAME is a nameref.
map_integration_shard() {
  local -n _folders="$1"
  local items_json="$2"
  local shard="$3"
  local shard_count="${4:-$INTEGRATION_SHARD_COUNT_DEFAULT}"

  mapfile -t _folders < <(
    echo "$items_json" | jq -r --argjson shard "$shard" --argjson count "$shard_count" '
      . as $all |
      ($all | length) as $len |
      # Balanced partition: each shard gets floor(n/k) or ceil(n/k),
      # so trailing shards are not left empty when n % k != 0.
      ((($shard * $len) / $count) | floor) as $start |
      (((($shard + 1) * $len) / $count) | floor) as $end |
      $all[$start:$end][]
    '
  )
}
