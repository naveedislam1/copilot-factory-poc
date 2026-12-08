# Stage 1 practice image: plain Ubuntu plus the pinned Copilot CLI and nothing else (no git, curl, compilers,
# database clients): the agent has to find and install what it needs. Node comes from a build stage only
# because the CLI needs it to run.
FROM node:22-slim AS build
ARG COPILOT_VERSION=1.0.114
RUN npm install -g "@github/copilot@${COPILOT_VERSION}"

FROM ubuntu:24.04
COPY --from=build /usr/local/bin/node /usr/local/bin/node
COPY --from=build /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/@github/copilot/npm-loader.js /usr/local/bin/copilot 2>/dev/null \
    || ln -s /usr/local/lib/node_modules/@github/copilot/index.js /usr/local/bin/copilot; \
    copilot --version
ENV COPILOT_AUTO_UPDATE=false
WORKDIR /work
