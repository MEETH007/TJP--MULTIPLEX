"""TJP Cinema Flask application factory and WSGI entrypoint."""

from flask import Flask

from config import Config
from routes.admin import admin_bp
from routes.api import api_bp
from routes.customer import customer_bp
from services.ai_service import init_gemini_client
from services.security import csrf_protect_before_request, get_csrf_token


def create_app(test_config=None, supabase_client=None, gemini_client=None):
    """Build and configure the Flask application instance."""
    app = Flask(__name__)

    cfg = Config.from_env()
    if test_config:
        cfg.update(test_config)
    else:
        Config.validate(cfg)

    app.config.update(cfg)
    app.secret_key = app.config["SECRET_KEY"]

    # Initialize Supabase client (injectable for tests)
    if supabase_client is None:
        from supabase import create_client
        supabase_client = create_client(app.config["SUPABASE_URL"], app.config["SUPABASE_KEY"])
    app.extensions["supabase"] = supabase_client

    # Initialize Gemini client (injectable for tests)
    if gemini_client is None and not test_config:
        gemini_client, models = init_gemini_client(app.config.get("GEMINI_API_KEY", ""))
    else:
        models = []
    app.extensions["gemini_client"] = gemini_client
    app.extensions["gemini_models"] = models

    # Security hooks & template globals
    app.before_request(csrf_protect_before_request)
    app.jinja_env.globals["csrf_token"] = get_csrf_token

    # Register blueprints
    app.register_blueprint(customer_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    return app


import os

app = create_app() if (
    __name__ != "__main__" and os.environ.get("TJP_SKIP_AUTO_CREATE") != "1"
) else None

if __name__ == "__main__":
    application = create_app()
    application.run(
        host="0.0.0.0",
        port=application.config["PORT"],
        debug=application.config.get("DEBUG", False),
    )
