"""
OrangeJudge, a competitive programming platform

Copyright (C) 2024-2026 LittleOrange666 (orangeminecraft123@gmail.com)

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import os
import secrets
import socket
from datetime import timedelta
from pathlib import Path

import redis
from flask import Flask, Response, send_file
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import current_user
from flask_session import Session
from loguru import logger
from werkzeug.exceptions import HTTPException

from . import tools, config, objs

# the backend only serves the API (modules/routers/api); the Vue frontend (OrangeJudgeFrontend) is the UI
app = Flask(__name__, static_folder=None)
if config.debug.single_secret:
    app.config['SECRET_KEY'] = '2lGU53x5P7HujHeoqk5X-IDrK1sSj4RQBeGU84CMpkGJ'
elif "FLASK_SECRET_KEY" in os.environ:
    app.config['SECRET_KEY'] = os.environ["FLASK_SECRET_KEY"]
else:
    app.config['SECRET_KEY'] = secrets.token_urlsafe(33)
redis_host = os.environ.get("REDIS_HOST", "localhost")
app.config['SESSION_TYPE'] = "redis"
app.config["SESSION_COOKIE_NAME"] = "OrangeJudgeSession"
app.config['SESSION_USE_SIGNER'] = True
app.config['SESSION_REDIS'] = redis.StrictRedis(host=redis_host)
app.config['SESSION_KEY_PREFIX'] = 'session:'
app.config['SESSION_PERMANENT'] = True
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
app.config['MAX_CONTENT_LENGTH'] = config.server.max_request_size * 1024 * 1024
# flask-restx would add str(exception) as "message" to error responses, leaking internals of unexpected errors;
# the API's handlers put what clients should see in "description" (500s: a log id, see routers/api/base.py)
app.config['ERROR_INCLUDE_MESSAGE'] = False
Session(app)
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=config.server.limits,
    storage_uri=f"redis://{redis_host}:6379",
    storage_options={"socket_connect_timeout": 30},
    strategy="fixed-window",
    key_prefix="limiter:"
)
# for password logins (POST /api/login), on top of the default limits
login_limit = limiter.shared_limit(lambda: config.server.login_limit, scope="login", methods=["POST"],
                                   override_defaults=False)
if config.server.admin_fast:
    @limiter.request_filter
    def admin_fast():
        return current_user.is_authenticated and current_user.has(objs.Permission.admin)


@app.route("/", methods=["GET"])
@limiter.exempt
def health_check():
    """Health check: the compose files of existing installs probe GET / (the UI is the Vue frontend)."""
    return {"status": "ok", "api": "/api", "docs": "/api/api-docs"}


class CustomHTTPException(HTTPException):
    """
    Custom HTTP Exception class to handle specific HTTP errors.
    """

    def __init__(self, code: int, description: str):
        super().__init__(description)
        self.code = code
        self.description = description


def custom_abort(code: int, description: str):
    raise CustomHTTPException(code, description)


def error_response(code: int, description: str) -> tuple[dict, int]:
    """The JSON body the API's own handlers (routers/api/base.py) also use."""
    return {"status": "error", "error_code": code, "description": description}, code


# requests outside the /api blueprint (unknown paths, wrong methods) get the same JSON errors
@app.errorhandler(CustomHTTPException)
def custom_http_exception(error: CustomHTTPException):
    return error_response(error.code, error.description)


@app.errorhandler(HTTPException)
def http_exception(error: HTTPException):
    return error_response(error.code, error.description)


@app.errorhandler(Exception)
def error_500(error: Exception):
    body, code = error_response(500, "500 Internal Server Error")
    body["log_uid"] = tools.save_error_log(error)
    return body, code


def check_port(ip, port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)

    try:
        result = sock.connect_ex((ip, port))
        if result == 0:
            return True
        else:
            return False
    except Exception as e:
        logger.error(f"Error: {str(e)}")
    finally:
        sock.close()


def sending_file(file: Path) -> Response:
    if not file.is_file():
        custom_abort(404, "File not found")
    return send_file(file.absolute())
