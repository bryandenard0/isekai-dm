# The bot image: the rules core plus the bot extra. Secrets come from the environment, never from the image.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY lore ./lore
RUN pip install --no-cache-dir ".[bot,ai]"
RUN useradd --create-home isekai
USER isekai
CMD ["isekai-dm", "bot"]
