#!/usr/bin/env bash

# Balanced partitioning of a JSON string array across CI matrix shards.
#
# Example (in a workflow step after checkout):
#   source scripts/ci/integration_shard.sh
#   map_integration_shard folders "$INTEGRATIONS" "$SHARD" "$SHARD_COUNT"
#
# shard and shard_count are zero-based indices; shard_count is the matrix size
# (e.g. 10 jobs with shard in 0..9). Set INTEGRATION_SHARD_COUNT once per workflow
# (workflow env) and pass it to integration_shard_active_indices_json in a prepare job.

INTEGRATION_SHARD_COUNT_DEFAULT="${INTEGRATION_SHARD_COUNT_DEFAULT:-10}"

# Drop non-integration folder names (e.g. integrations/.cursor, _infra).
integration_shard_sorted_items_json() {
  echo "$1" | jq -c '[.[] | select(. != "_infra" and . != ".cursor")] | sort'
}

# JSON array of shard indices that have at least one item (use for strategy.matrix).
integration_shard_active_indices_json() {
  local items_json="$1"
  local shard_count="$2"

  items_json=$(integration_shard_sorted_items_json "$items_json")

  echo "$items_json" | jq -c --argjson count "$shard_count" '
    . as $all |
    ($all | length) as $len |
    [range(0; $count) |
      . as $shard |
      select(
        (((($shard + 1) * $len) / $count) | floor) > ((($shard * $len) / $count) | floor)
      )
    ]
  '
}

# JSON array for strategy.matrix include: [{shard, number}, ...] (number is 1-based for job titles).
integration_shard_active_matrix_json() {
  local items_json="$1"
  local shard_count="$2"

  integration_shard_active_indices_json "$items_json" "$shard_count" | jq -c '
    [to_entries[] | {shard: .value, number: (.key + 1)}]
  '
}

# Populate a bash array with this shard's items. FOLDER_ARRAY_NAME is a nameref.
map_integration_shard() {
  local -n _folders="$1"
  local items_json="$2"
  local shard="$3"
  local shard_count="${4:-$INTEGRATION_SHARD_COUNT_DEFAULT}"

  items_json=$(integration_shard_sorted_items_json "$items_json")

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
