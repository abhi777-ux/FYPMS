"""Start the FYPMS web server:  python run.py   (then open http://127.0.0.1:5000)"""
import os

from fypms import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("FYPMS_HOST", "127.0.0.1"), port=int(os.environ.get("FYPMS_PORT", "5000")),
            debug=os.environ.get("FYPMS_DEBUG") == "1")
