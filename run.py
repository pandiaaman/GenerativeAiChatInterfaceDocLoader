"""Convenience launcher: `python run.py`."""
from src.backend.api.app import app
from src.config.settings import Config

if __name__ == '__main__':
    import logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(name)s: %(message)s',
    )
    app.run(host='0.0.0.0', port=5001, debug=Config.DEBUG, use_reloader=Config.DEBUG)
