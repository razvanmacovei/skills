FROM python:3.13-slim

# Standard library only: nothing to pip install. The claude CLI and ~/.claude never enter
# the image; the host bridge runs claude on the Mac.
RUN useradd --uid 1000 --create-home --shell /usr/sbin/nologin ow
WORKDIR /app
COPY app/ /app/
USER ow
ENV PYTHONUNBUFFERED=1 OW_STATE=/state OW_UI_PORT=7316 OW_BIND=0.0.0.0
# The state folder is a virtiofs bind mount: a write made on the Mac shows here 5 to 16 ms later, so every state write
# waits this long after taking the lock and before its change check (app/statefiles.py).
ENV OW_STATE_SETTLE=0.1
EXPOSE 7316
HEALTHCHECK --interval=30s --timeout=5s CMD python3 -c "import urllib.request,sys; urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:7316/static/style.css'), timeout=4)" || exit 1
CMD ["python3", "/app/server.py"]
