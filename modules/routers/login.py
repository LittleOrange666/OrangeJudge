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

import random
import time
from urllib.parse import urlparse

import flask
from flask import render_template, redirect, request, Response
from flask_login import login_required, current_user, login_user, logout_user
from werkzeug.utils import secure_filename

from .. import tools, server, login, constants, datas, locks, config
from ..constants import log_path
from ..objs import Permission

app = server.app


@app.route("/log/<uid>", methods=["GET"])
@login_required
def log(uid):
    if not current_user.has(Permission.admin):
        server.custom_abort(403, "無權限查看日誌")
    uid = secure_filename(uid)
    path = log_path / f"{uid}.log"
    if not path.exists():
        server.custom_abort(404, "日誌不存在")
    return render_template("log.html", content=tools.read(path))


def bad_url(url):
    o = urlparse(url)
    return o.path.startswith("/login") or o.path.startswith("/signup") or o.netloc != request.host


@app.route('/login', methods=['GET', 'POST'])
@server.login_limit
def do_login():
    if request.method == 'GET':
        link = request.referrer
        if current_user.is_authenticated:
            if "referrer" in flask.session:
                link = flask.session["referrer"]
                del flask.session["referrer"]
            if bad_url(link):
                return redirect("/")
            return redirect(link)
        if not bad_url(link) and "referrer" not in flask.session:
            flask.session["referrer"] = request.referrer
        return render_template("login.html")
    name = request.form.get('user_id')
    user, msg = login.try_login(name, request.form.get('password'))
    if user is not None:
        login_user(user)
        return msg, 200
    return msg, 403


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if not config.account.signup:
        server.custom_abort(503, "註冊功能已被關閉")
    need_verify = config.smtp.enabled
    if request.method == 'GET':
        link = request.referrer
        if current_user.is_authenticated:
            if "referrer" in flask.session:
                link = flask.session["referrer"]
                del flask.session["referrer"]
            if bad_url(link):
                return redirect("/")
            return redirect(link)
        if not bad_url(link) and "referrer" not in flask.session:
            flask.session["referrer"] = request.referrer
        return render_template("signup.html", need_verify=need_verify)
    email = request.form["email"]
    verify = request.form["verify"] if need_verify else ""
    user_id = request.form["user_id"]
    password = request.form["password"]
    password_again = request.form["password_again"]
    if constants.user_id_reg.match(user_id) is None:
        return "ID不合法", 400
    if login.exist(user_id):
        return "ID已被使用", 400
    if datas.count(datas.User, email=email) > 0:
        return "email已被使用", 400
    if login.password_error(password):
        return f"密碼長度應介於{constants.password_min_length}到{constants.password_max_length}個字元之間", 400
    if login.profile_error(email=email):
        return "email過長", 400
    if password != password_again:
        return "重複密碼不一致", 400
    if need_verify and not use_code(email, verify):
        return "驗證碼錯誤", 400
    login.create_account(email, user_id, password)
    with datas.SessionContext():
        user, msg = login.try_login(user_id, password)
        if user is None:
            return "註冊失敗: " + msg, 400
        login_user(user)
    return "OK", 200


verify_codes = locks.manager.dict()


@app.route('/get_code', methods=['POST'])
@server.limiter.limit(config.smtp.limit, override_defaults=False)
def get_code():
    email = request.form["email"]
    if constants.email_reg.match(email) is None:
        server.custom_abort(400, "Email格式不正確")
    if email in verify_codes and verify_codes[email][1] > time.time() - 60:
        server.custom_abort(409, "請勿頻繁獲取驗證碼")
    idx = "".join(str(random.randint(0, 9)) for _ in range(6))
    verify_codes[email] = (idx, time.time())
    if not config.smtp.enabled:
        server.custom_abort(503, "伺服器未啟用郵件驗證功能")
    if not login.send_code(email, idx):
        server.custom_abort(503, "無法發送驗證碼，請稍後再試")
    return Response(status=200)


def use_code(email: str, verify: str) -> bool:
    if email not in verify_codes:
        return False
    dat = verify_codes[email]
    if dat[1] < time.time() - 600:
        del verify_codes[email]
        return False
    if dat[0] != verify[:6]:
        return False
    del verify_codes[email]
    return True


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(request.referrer)


@app.route("/user/<name>", methods=["GET"])
def user_page(name):
    name = name.lower()
    if not login.exist(name):
        server.custom_abort(404, "使用者不存在")
    return render_template("user.html", name=name, data=login.get_user(name).data)


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    _data: datas.User = current_user.data
    if request.method == "GET":
        perms = [(perm.name, perm.value) for perm in Permission if current_user.has(perm) and
                 perm not in (Permission.admin, Permission.root)]
        return render_template("settings.html", data=_data, perms=perms)
    with login.SafeModify(current_user) as data:
        if request.form["action"] == "general_info":
            display_name = request.form["DisplayName"]
            if len(display_name) > 120 or len(display_name) < 1:
                server.custom_abort(400, "顯示名稱長度應介於1到120個字元之間")
            data.display_name = display_name
        elif request.form["action"] == "change_password":
            old_password = request.form.get("old_password", "")
            new_password = request.form.get("new_password", "")
            if not login.check_password(data, old_password):
                server.custom_abort(403, "舊密碼錯誤")
            if login.password_error(new_password):
                server.custom_abort(400, f"密碼長度應介於{constants.password_min_length}到"
                                         f"{constants.password_max_length}個字元之間")
            login.set_password(data, new_password)
    return "", 200


@app.route("/gen_key", methods=["POST"])
@login_required
def gen_key():
    with login.SafeModify(current_user) as data:
        key = login.gen_key()
        data.api_key = login.try_hash(key)
    return key, 200


@app.route("/forget_password", methods=["GET", "POST"])
def forget_password():
    if not config.smtp.enabled:
        server.custom_abort(503, "伺服器未啟用郵件驗證功能，無法使用此功能")
    if current_user.is_authenticated:
        server.custom_abort(409, "已登入狀態無法使用此功能")
    if request.method == "GET":
        return render_template("forget_password.html")
    email = request.form["email"]
    verify = request.form["verify"]
    password = request.form["password"]
    user = login.get_user(email)
    if user is None:
        server.custom_abort(404, "使用者不存在")
    if not use_code(email, verify):
        server.custom_abort(403, "驗證碼錯誤")
    if login.password_error(password):
        server.custom_abort(400, f"密碼長度應介於{constants.password_min_length}到{constants.password_max_length}個字元之間")
    with login.SafeModify(user) as data:
        login.set_password(data, password)
    return "", 200
