# Tallow Scales

The Port of Tallow's weighing service: a tiny web app with no third-party packages.

    python app.py                 # serves on http://localhost:8000
    python -m unittest -v         # runs the tests

    GET /health                   {"status": "ok"}
    GET /weigh?grams=1500         {"grams": 1500.0, "kg": 1.5, "pounds": 3.31, "verdict": "fair"}

The app reads the port from `$PORT` (default 8000) and listens on all interfaces.

For the two Real Forge Trials, read TRIALS.md.
