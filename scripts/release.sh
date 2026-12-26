#!/usr/bin/env bash
# Runs without any deployment credentials, before the production environment gate.
set -euo pipefail
[[ $GITHUB_REF == refs/heads/main && $RELEASE_TAG =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
    echo 'Select main and specify a vX.Y.Z release tag' >&2
    exit 1
}
sha=$(git rev-parse --verify "refs/tags/$RELEASE_TAG^{commit}")
git merge-base --is-ancestor "$sha" "$GITHUB_SHA"
api="repos/$GITHUB_REPOSITORY"
reviewers=$(gh api "$api/environments/production" --jq \
    '[.protection_rules[] | select(.type=="required_reviewers") | .reviewers[]] | length')
[[ $reviewers -gt 0 ]] || { echo 'Configure production reviewers first' >&2; exit 1; }
runs=$(gh api "$api/actions/workflows/ci.yml/runs?branch=main&event=push&status=success&head_sha=$sha" \
    --jq '.workflow_runs[].id')
for run in $runs; do
    passed=$(gh api "$api/actions/runs/$run/jobs" --jq \
        '[.jobs[] | select(.name=="deploy-test" and .conclusion=="success")] | length')
    if [[ $passed -gt 0 ]]; then
        echo "sha=$sha" >> "$GITHUB_OUTPUT"
        {
            echo "### $RELEASE_TAG · $sha"
            echo "Test deployment: $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$run"
            echo '~~~'
            git show -s --format='%h %s' "$sha"
            git ls-tree -r --name-only "$sha" database/migrations | grep -E '/V[0-9]+__.*\.sql$' | sort -V
            echo '~~~'
        } >> "$GITHUB_STEP_SUMMARY"
        git checkout --detach "$sha"
        exit 0
    fi
done
echo "No successful deploy-test on main for $sha" >&2
exit 1
