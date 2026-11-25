recipe_version_and_base() {
  awk -F: '
    function clean(value) {
      sub(/[[:space:]]+#.*/, "", value)
      sub(/^[[:space:]]*/, "", value)
      sub(/[[:space:]]*$/, "", value)
      if (value ~ /^".*"$/ || value ~ /^\047.*\047$/) {
        value = substr(value, 2, length(value) - 2)
      }
      return value
    }
    $1 == "version" { version = clean($2) }
    $1 == "base" { base = clean($2) }
    $1 == "build-base" { build_base = clean($2) }
    END {
      if (base == "bare") base = build_base
      if (!version || !match(base, /([0-9][0-9][.@][0-9][0-9]|devel)$/)) exit 1
      print version
      print substr(base, RSTART, RLENGTH)
    }
  ' "$1"
}

release_image_tag() {
  local version=$1 base=$2
  if [[ "$version" == *-* ]]; then
    printf '%s-%s_edge\n' "$version" "$base"
  else
    printf '%s-%s\n' "$version" "$base"
  fi
}

release_tags_for_version() {
  local version=$1 base=$2 minor
  if [[ "$version" == *-* ]]; then
    printf '%s-%s_edge\n' "$version" "$base"
    return
  fi
  printf '%s-%s %s' "$version" "$base" "$version"
  if [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    minor=${version%.*}
    printf ' %s-%s %s' "$minor" "$base" "$minor"
  fi
  printf ' latest\n'
}

upload_tags() {
  local recipe=$1 ref=$2 ref_name=$3 values version base
  values=$(recipe_version_and_base "$recipe") || return
  version=${values%%$'\n'*}
  base=${values#*$'\n'}
  if [[ "$ref" == refs/tags/v* ]]; then
    if [[ "${ref_name#v}" != "$version" ]]; then
      echo "::error::Git tag '$ref_name' does not match rockcraft.yaml version '$version'." >&2
      return 1
    fi
    release_tags_for_version "$version" "$base"
  else
    printf '%s-%s_edge edge\n' "$version" "$base"
  fi
}

sbom_tag() {
  local recipe=$1 event_name=$2 release_tag=$3 default_tag=$4 override_tag=$5
  local values base
  if [[ -n "$override_tag" ]]; then
    printf '%s\n' "$override_tag"
  elif [[ "$event_name" == release && "$release_tag" == v* ]]; then
    values=$(recipe_version_and_base "$recipe") || return
    base=${values#*$'\n'}
    release_image_tag "${release_tag#v}" "$base"
  else
    printf '%s\n' "$default_tag"
  fi
}

verify_tag_reachable() {
  local ref=$1 sha=$2 main_ref=$3 commit
  [[ "$ref" == refs/tags/v* ]] || {
    printf '%s\n' "$sha"
    return
  }
  commit=$(git rev-parse --verify "${sha}^{commit}") || return
  git rev-parse --verify "${main_ref}^{commit}" >/dev/null || return
  if ! git merge-base --is-ancestor "$commit" "$main_ref"; then
    echo "::error::Release tag '$ref' points to commit $commit, which is not reachable from $main_ref." >&2
    return 1
  fi
  printf '%s\n' "$commit"
}

published_release_tags() {
  local repo=$1 releases tag
  releases=$(gh api --paginate "repos/$repo/releases?per_page=100" \
    --jq '.[] | select(.draft == false) | .tag_name') || return
  while IFS= read -r tag; do
    [[ "$tag" == v* ]] && printf '%s\n' "$tag"
  done <<< "$releases"
  return 0
}

release_scan_tags() {
  local repo=$1 base=$2 published tag version
  published=$(published_release_tags "$repo") || return
  while IFS= read -r tag; do
    [[ "$tag" == v* ]] || continue
    version=${tag#v}
    release_image_tag "$version" "$base"
  done <<< "$published"
  return 0
}

fetch_manifest() {
  local image_ref=$1 error_file error raw
  error_file=$(mktemp) || return
  if raw=$(timeout 30s docker buildx imagetools inspect \
    --format '{{json .Manifest}}' "$image_ref" 2>"$error_file"); then
    rm -f "$error_file"
    printf '%s\n' "$raw"
    return 0
  fi
  error=$(<"$error_file")
  rm -f "$error_file"
  if grep -Eqi 'manifest unknown|manifest not found|no such manifest|name unknown|404([[:space:]]|$)' <<< "$error"; then
    return 1
  fi
  echo "::error::Could not inspect $image_ref: $error" >&2
  return 2
}

scan_targets() {
  local recipe=$1 repo=$2 image=$3 default_tag=$4 override_tag=$5
  local values base releases tag image_ref raw inspect_json digest arch status
  local -a candidates=()
  local -A seen_tags=() seen_digests=()
  local result='[]'

  if [[ -n "$override_tag" ]]; then
    candidates=("$override_tag")
  else
    values=$(recipe_version_and_base "$recipe") || return
    base=${values#*$'\n'}
    candidates=("$default_tag" edge latest)
    releases=$(release_scan_tags "$repo" "$base") || return
    while IFS= read -r tag; do
      [[ -n "$tag" ]] && candidates+=("$tag")
    done <<< "$releases"
  fi

  for tag in "${candidates[@]}"; do
    [[ -n "$tag" && -z "${seen_tags[$tag]+x}" ]] || continue
    seen_tags[$tag]=1
    image_ref="ghcr.io/$repo/$image:$tag"
    if raw=$(fetch_manifest "$image_ref"); then
      if jq -e '(.manifests | type) == "array"' <<< "$raw" >/dev/null; then
        while IFS=$'\t' read -r arch digest; do
          [[ -n "$arch" && -n "$digest" && -z "${seen_digests[$digest]+x}" ]] || continue
          seen_digests[$digest]=1
          result=$(jq -c --arg tag "$tag" --arg arch "$arch" --arg digest "$digest" \
            '. + [{tag: $tag, architecture: $arch, digest: $digest}]' <<< "$result")
        done < <(jq -r '.manifests[]? | select(.platform.os == "linux" and .platform.architecture != null and .platform.architecture != "unknown" and .digest != null) | [.platform.architecture, .digest] | @tsv' <<< "$raw")
      else
        inspect_json=$(timeout 30s docker buildx imagetools inspect \
          --format '{{json .Image}}' "$image_ref") || return
        digest=$(jq -er '.digest' <<< "$raw") || return
        arch=$(jq -r '.architecture // "default"' <<< "$inspect_json") || return
        if [[ -z "${seen_digests[$digest]+x}" ]]; then
          seen_digests[$digest]=1
          result=$(jq -c --arg tag "$tag" --arg arch "$arch" --arg digest "$digest" \
            '. + [{tag: $tag, architecture: $arch, digest: $digest}]' <<< "$result")
        fi
      fi
    else
      status=$?
      [[ "$status" == 1 ]] || return "$status"
    fi
  done
  printf '%s\n' "$result"
}

wait_for_manifest() {
  local image=$1 tag=$2 timeout_seconds=$3 interval_seconds=$4
  local deadline=$((SECONDS + timeout_seconds)) image_ref="ghcr.io/$image:$tag" status remaining
  while true; do
    if fetch_manifest "$image_ref" >/dev/null; then
      return 0
    else
      status=$?
      [[ "$status" == 1 ]] || return "$status"
    fi
    remaining=$((deadline - SECONDS))
    if (( remaining <= 0 )); then
      echo "::error::Timed out waiting for $image_ref manifest." >&2
      return 1
    fi
    if (( remaining < interval_seconds )); then
      sleep "$remaining"
    else
      sleep "$interval_seconds"
    fi
  done
}
