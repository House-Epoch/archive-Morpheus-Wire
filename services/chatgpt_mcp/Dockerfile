FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MORPHEUSWIRE_DOTENV_LOADED=1 MORPHEUSWIRE_MCP_BIND_HOST=0.0.0.0
WORKDIR /app
COPY requirements.lock.txt /app/requirements.lock.txt
RUN python -m pip install --no-cache-dir -r requirements.lock.txt
RUN useradd --create-home --uid 10001 morpheus
# This context is produced by scripts/build_chatgpt_mcp_context.py.
# It contains selected source and dependency pins, never local credentials or workspaces.
COPY --chown=morpheus:morpheus . /app
USER morpheus
EXPOSE 8788
CMD ["python", "-m", "morpheus_chatgpt"]
