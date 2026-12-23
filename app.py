import os

from flask import Flask

from dash_apps import register_dash_apps
from data.loader import init_cache
from routes.analysis import analysis_bp
from routes.main import main_bp

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "ForzaFerrariSempre!")

init_cache()

app.register_blueprint(main_bp)
app.register_blueprint(analysis_bp)

register_dash_apps(app)


if __name__ == "__main__":
    app.run(debug = True, host = "0.0.0.0", port = 5000)