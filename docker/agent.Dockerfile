# Derived agent image: SWE-bench-Live task image + Node 22 + pinned Copilot CLI (+ optional Claude Code),
# with git history stripped so the real fix cannot be found with `git log --all`.
ARG BASE
FROM ${BASE}
ARG COPILOT_VERSION=1.0.114
ARG CLAUDE_VERSION=
ARG BASE_COMMIT
ARG NODE_VERSION=22.12.0

# Node 22 from the official tarball (amd64). Needs glibc >= 2.28; the build fails loudly if not.
RUN set -eux; \
    if ! command -v curl >/dev/null || ! command -v xz >/dev/null; then \
      if command -v apt-get >/dev/null; then apt-get update && apt-get install -y --no-install-recommends curl xz-utils ca-certificates && rm -rf /var/lib/apt/lists/*; \
      else echo "need curl and xz in the base image" >&2; exit 1; fi; \
    fi; \
    curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz" | tar -xJ -C /usr/local --strip-components=1; \
    node --version

RUN npm install -g "@github/copilot@${COPILOT_VERSION}" \
    && if [ -n "${CLAUDE_VERSION}" ]; then npm install -g "@anthropic-ai/claude-code@${CLAUDE_VERSION}"; fi \
    && copilot --version

ENV COPILOT_AUTO_UPDATE=false DISABLE_AUTOUPDATER=1

# Strip history: remotes, tags, every ref except the current branch, reflog, unreachable objects.
RUN set -eux; cd /testbed; \
    git remote | xargs -r -n1 git remote remove; \
    git tag -l | xargs -r git tag -d; \
    cur="$(git rev-parse --abbrev-ref HEAD)"; \
    git for-each-ref --format='%(refname)' refs/ | grep -v "^refs/heads/${cur}\$" | xargs -r -n1 git update-ref -d || true; \
    git reflog expire --expire=now --all; git gc --prune=now -q; \
    test "$(git rev-parse HEAD)" = "${BASE_COMMIT}"

WORKDIR /testbed
