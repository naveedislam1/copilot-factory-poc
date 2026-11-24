# Memorization probes: Copilot CLI in a container with NO repository (empty /work), pinned like the agent image.
FROM node:22-slim
ARG COPILOT_VERSION=1.0.114
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git && rm -rf /var/lib/apt/lists/*
RUN npm install -g "@github/copilot@${COPILOT_VERSION}" && copilot --version
ENV COPILOT_AUTO_UPDATE=false
WORKDIR /work
