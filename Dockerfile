# Runs web + API suites in a container (mobile needs a host emulator/simulator or a device cloud).
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY mockbot ./mockbot
RUN pip install --no-cache-dir -e ".[judge]"
COPY . .
ENV CHATQA_HEADLESS=true
ENTRYPOINT ["pytest", "tests"]
CMD ["-m", "smoke", "--platform", "web", "--profile", "mockbot"]
