#!/usr/bin/env bash
# Ship only the committed runtime tree. The receiving script is installed out of band.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
env_name=${1:?usage: deploy.sh test|production FULL_COMMIT_SHA [TAG]}
sha=${2:?missing commit}
tag=${3:-test}
[[ $sha =~ ^[0-9a-f]{40}$ ]] || exit 2
if [[ $env_name == production ]]; then
    [[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 2
    [[ $(git rev-parse --verify "refs/tags/$tag^{commit}") == "$sha" ]] || exit 1
elif [[ $env_name != test || $tag != test ]]; then
    exit 2
fi
target=${DEPLOY_TARGET:?missing DEPLOY_TARGET}
port=${DEPLOY_PORT:-22}
[[ $target =~ ^([a-zA-Z0-9_][a-zA-Z0-9_-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]] || exit 2
[[ $port =~ ^[1-9][0-9]{0,4}$ && $port -le 65535 ]] || exit 2
tmp=$(mktemp -d)
trap 'rm -f "$tmp/bundle.tar" "$tmp/key" "$tmp/known_hosts"; rmdir "$tmp"' EXIT
git archive --format=tar "$sha" app web database requirements.txt > "$tmp/bundle.tar"
digest=$(sha256sum < "$tmp/bundle.tar" | cut -d' ' -f1)
opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=20 -p "$port")
if [[ -n ${GITHUB_ACTIONS:-} || -n ${DEPLOY_KEY:-} ]]; then
    printf '%s\n' "${DEPLOY_KEY:?missing SSH key}" > "$tmp/key"
    printf '%s\n' "${DEPLOY_KNOWN_HOSTS:?missing pinned host key}" > "$tmp/known_hosts"
    opts+=(-F /dev/null -i "$tmp/key" -o IdentitiesOnly=yes -o "UserKnownHostsFile=$tmp/known_hosts")
    unset DEPLOY_KEY DEPLOY_KNOWN_HOSTS
fi
echo "Deploying $env_name $sha (sha256=$digest)"
ssh "${opts[@]}" "$target" ".local/share/campus-seat-$env_name/receive.py $sha $digest $tag" < "$tmp/bundle.tar"
