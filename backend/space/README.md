---
title: Zuri_V API
sdk: docker
app_port: 7860
pinned: false
short_description: Backend API for Zuri_V, an image-to-video web app
---

# Zuri_V API

FastAPI backend for [Zuri_V](https://github.com/Malwandla21-ict/Zuri_V). It turns an image and a motion
prompt into a short video using a Wan 2.2 image-to-video Space.

- Interactive API docs: `/docs`
- Health check: `/api/health`

This Space is deployed from the `backend/` folder of the GitHub repo. Edit the code there, not here.

Storage on a free Space is temporary: job history and videos are wiped when the Space restarts.
