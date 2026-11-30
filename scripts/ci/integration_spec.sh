#!/usr/bin/env bash

# Shared helpers for locating integration .port/spec.json files.

resolve_spec_file() {
  local port_dir="$1"

  if [[ -f "$port_dir/spec.json" ]]; then
    printf '%s\n' "$port_dir/spec.json"
    return 0
  fi

  return 1
}

find_integration_spec_files() {
  local port_dir spec_file

  for port_dir in integrations/*/.port; do
    [[ -d "$port_dir" ]] || continue
    if spec_file=$(resolve_spec_file "$port_dir"); then
      printf '%s\n' "$spec_file"
    fi
  done
}
