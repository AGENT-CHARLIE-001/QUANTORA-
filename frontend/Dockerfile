FROM node:26.13.1-bookworm-slim@sha256:0042e17d232a87a2cd485be1da7900fca4d10a4ad11b29e9285da1d2e54798c9
WORKDIR /work/frontend
RUN chown node:node /work/frontend
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN test "$(npm --version)" = 11.20.0 && npm ci --ignore-scripts --no-audit --no-fund
ENV NPM_CONFIG_OFFLINE=true
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173", "--strictPort"]
