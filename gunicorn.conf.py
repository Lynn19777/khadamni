"""Gunicorn settings. Gunicorn reads this file by itself when it starts in the project folder,
so Render's start command (render.yaml) does not change.

Without it gunicorn runs one worker that serves one request at a time: a photo upload, or a
slow phone downloading a picture, makes every other visitor wait. Two workers with four
threads each serve about 60% more requests per second in the load test, for about 170 MB of
memory in all (Render's free plan has 512 MB).
"""
import os

workers = int(os.environ.get("WEB_CONCURRENCY", 2))
threads = int(os.environ.get("GUNICORN_THREADS", 4))
worker_class = "gthread"
timeout = 60                 # uploads of several photos are re-encoded; a small instance is slow
keepalive = 5
max_requests = 1000          # restart a worker now and then, so memory can't creep up
max_requests_jitter = 100
