#!/usr/bin/env bash
# Restore data without executing files from the data branch. A stale run must
# never overwrite a newer release. No credentials in repo URLs or git config.
set -euo pipefail
mode=${1:?restore or publish}
state=${2:?state directory}
remote="${GITHUB_SERVER_URL:?}/${GITHUB_REPOSITORY:?}.git"
ref=refs/heads/zhang-l-i-n-market-daily
tmp=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/market.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
git init --quiet --bare "$tmp"
repo=(git --git-dir="$tmp")
head=$(git ls-remote --refs "$remote" "$ref" | cut -f1)
if [[ -n "$head" ]]; then
    "${repo[@]}" fetch -q --depth=1 "$remote" "$ref"
    [[ $("${repo[@]}" rev-parse FETCH_HEAD) == "$head" ]] || exit 1
fi

case "$mode" in
  restore)
    mkdir "$state"
    printf '%s\n' "${head:-empty}" > "$state/parent"
    if [[ -n "$head" ]]; then
        "${repo[@]}" show "$head:market.json" > "$state/market.json"
    fi
    ;;
  publish)
    [[ ${GITHUB_REF:-} == refs/heads/main ]] || exit 1
    [[ ${GITHUB_EVENT_NAME:-} == schedule || ${GITHUB_EVENT_NAME:-} == workflow_dispatch ]] || exit 1
    [[ $(cat "$state/parent") == "${head:-empty}" ]] || { echo 'Stale release' >&2; exit 1; }
    args=()
    if [[ -n "$head" ]]; then
        "${repo[@]}" read-tree "$head"
        args=(-p "$head")
    fi
    shopt -s nullglob
    for file in "$state/market.json" "$state"/orders/????-??-??.json; do
        [[ -f "$file" && -s "$file" && ! -L "$file" ]] || exit 1
        object=$("${repo[@]}" hash-object -w -- "$file")
        "${repo[@]}" update-index --add --cacheinfo "100644,$object,${file#"$state"/}"
    done
    tree=$("${repo[@]}" write-tree)
    if [[ -n "$head" && $("${repo[@]}" rev-parse "$head^{tree}") == "$tree" ]]; then exit 0; fi
    commit=$("${repo[@]}" -c user.name='github-actions[bot]' \
        -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
        commit-tree "$tree" ${args[@]+"${args[@]}"} -m "Market check ${GITHUB_RUN_ID:?}")
    "${repo[@]}" -c credential.helper= -c 'credential.helper=!gh auth git-credential' \
        push "$remote" "$commit:$ref"
    ;;
  *) exit 2 ;;
esac
