# Reproduction image: Node, Python, Puppeteer Chrome and Firefox, and Playwright's browsers at pinned versions.
# Build:  docker build -t autovisqa .
# Run:    docker run --rm -v "$PWD/repro:/avq/repro" autovisqa            (writes tables to ./repro)
FROM mcr.microsoft.com/playwright:v1.66.1-noble
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip git \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /avq
COPY requirements.txt .
RUN pip3 install --break-system-packages -r requirements.txt
COPY analysis/package.json analysis/package-lock.json analysis/
RUN cd analysis && npm ci --ignore-scripts
COPY crawler/package.json crawler/package-lock.json crawler/
RUN cd crawler && npm ci && npx puppeteer browsers install firefox
COPY baselines/playwright/package.json baselines/playwright/package-lock.json baselines/playwright/
RUN cd baselines/playwright && npm ci
COPY . .
ENV AVQ_BROWSER_TESTS=1
CMD ["bash", "scripts/reproduce.sh", "/avq/repro"]
