# The bot image: the rules core plus the bot extra. Secrets come from the environment, never from the image.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY lore ./lore
# The server's deploy files travel with the image, so each deploy runs its own version of them.
COPY deploy ./deploy
RUN pip install --no-cache-dir ".[bot,ai,aws,art]"
RUN useradd --create-home isekai
# Portraits, when they're kept in a folder: docker-compose.yml mounts a volume here.
RUN mkdir -p /data/art && chown isekai /data/art
USER isekai
ENV HEARTBEAT_FILE=/tmp/isekai-heartbeat PYTHONUNBUFFERED=1
# The scheduler touches the heartbeat every few seconds; no touch for 3 minutes means the bot is stuck.
HEALTHCHECK --interval=60s --timeout=10s --start-period=120s --retries=3 CMD ["isekai-dm", "health"]
CMD ["isekai-dm", "bot"]
