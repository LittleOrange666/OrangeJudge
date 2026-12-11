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

from flask_restx import Resource, fields

from ...constants import log_path
from .base import get_api_user, api_response, api, marshal_with, base_request_parser, request_parser, Form, paging, \
    pagination, Args, File
from ... import admin
from ... import objs, server, config, datas

ns = api.namespace("admin", path="/admin", description="admin API endpoints")

config_slot = ns.model("ConfigSlot", {
    "name": fields.String(description="Configuration name"),
    "title": fields.String(description="Configuration title"),
    "type": fields.String(description="Configuration type info"),
    "value": fields.Raw(description="Configuration value"),
})

config_field = ns.model("ConfigField", {
    "name": fields.String(description="Configuration name"),
    "title": fields.String(description="Configuration title"),
    "slots": fields.List(fields.Nested(config_slot), description="Configuration slots"),
})

config_get_output = ns.model("ConfigGetOutput", {
    "config": fields.List(fields.Nested(config_field), description="Server configuration"),
})

config_save_input = request_parser(
    Form("config", type=str, required=True, help="Configuration data in JSON format")
)

get_user_input = request_parser(
    Args("username", type=str, required=False, help="Filter by username"),
    *paging()
)

get_user_output = ns.model("GetUserOutput", {
    "show_pages": fields.List(fields.Integer, description="Pages to show"),
    "page_count": fields.Integer(description="Total page count"),
    "page": fields.Integer(description="Current page index"),
    "data": fields.List(fields.Nested(ns.model("UserData", {
        "id": fields.Integer(description="User ID"),
        "username": fields.String(description="Username"),
        "display_name": fields.String(description="Display name"),
        "email": fields.String(description="Email address"),
        "permissions": fields.List(fields.String, description="List of permissions"),
    })), description="List of users"),
})

update_user_input = request_parser(
    Form("username", "Username of the user to update", str, required=True),
    Form("display_name", "New display name", str, required=True),
    Form("password", "New password (leave empty to keep the current one)", str, required=False, default=""),
    Form("permissions", "Semicolon-separated permissions, only 'admin' and 'make_problems' are applied", str,
         required=False, default="")
)

create_users_input = request_parser(
    Form("users", "JSON list of [username, password, email?, display_name?]", str, required=True)
)

create_users_output = ns.model("CreateUsersOutput", {
    "created": fields.Integer(description="Number of created users"),
})

parse_users_input = request_parser(
    File("file", "A .csv or .xlsx file with columns username,password[,email][,display_name]", required=True)
)

parse_users_output = ns.model("ParseUsersOutput", {
    "users": fields.List(fields.List(fields.String),
                         description="Users that can be created: [username, password, email, display_name]"),
    "existed": fields.List(fields.List(fields.String),
                           description="Users skipped because username or email exists: [username, email]"),
})


@ns.route("/config")
class ServerConfig(Resource):
    @ns.doc("get_server_config")
    @ns.expect(base_request_parser)
    @marshal_with(ns, config_get_output)
    def get(self):
        """Get server configuration"""
        user = get_api_user(base_request_parser.parse_args())
        if not user.has(objs.Permission.root):
            server.custom_abort(403, "Forbidden: Root access required")
        config_fields = config.get_fields()
        return api_response({"config": config_fields})

    @ns.doc("update_server_config")
    @ns.expect(config_save_input)
    def put(self):
        """Update server configuration"""
        args = config_save_input.parse_args()
        user = get_api_user(args)
        if not user.has(objs.Permission.root):
            server.custom_abort(403, "Forbidden: Root access required")
        res, code = admin.update_config()
        if code != 200:
            server.custom_abort(code, res)
        return api_response({
            "message": "Configuration updated successfully"
        })


@ns.route("/stop")
class StopServer(Resource):
    @ns.doc("stop_server")
    @ns.expect(base_request_parser)
    def post(self):
        """Stop the server"""
        user = get_api_user(base_request_parser.parse_args())
        if not user.has(objs.Permission.root):
            server.custom_abort(403, "Forbidden: Root access required")
        admin.stop_server()
        return api_response({
            "message": "Server is stopping"
        })


@ns.route("/users")
class AdminUsers(Resource):
    @ns.doc("get_all_users")
    @ns.expect(get_user_input)
    def get(self):
        """Get all users"""
        args = get_user_input.parse_args()
        user = get_api_user(args)
        if not user.has(objs.Permission.root):
            server.custom_abort(403, "Forbidden: Root access required")
        qry = datas.query(datas.User)
        if args.get("username"):
            qry = qry.filter(datas.User.username.like(f"%{args['username']}%"))
        got_data, page_cnt, page_idx, show_pages = pagination(qry, args)
        out = []
        for obj in got_data:
            obj: datas.User
            out.append({
                "id": obj.id,
                "username": obj.username,
                "display_name": obj.display_name,
                "email": obj.email or "",
                "permissions": [perm for perm in (obj.permissions or "").split(";") if perm]
            })
        return api_response({
            "show_pages": show_pages, "page_count": page_cnt, "page": page_idx, "data": out
        })

    @ns.doc("update_user")
    @ns.expect(update_user_input)
    def put(self):
        """Update a user's display name, password and permissions"""
        args = update_user_input.parse_args()
        user = get_api_user(args)
        if not user.has(objs.Permission.root):
            server.custom_abort(403, "Forbidden: Root access required")
        admin.update_user()
        return api_response({"message": "OK"})

    @ns.doc("create_users")
    @ns.expect(create_users_input)
    @marshal_with(ns, create_users_output)
    def post(self):
        """Create users in batch"""
        args = create_users_input.parse_args()
        user = get_api_user(args)
        if not user.has(objs.Permission.root):
            server.custom_abort(403, "Forbidden: Root access required")
        created = admin.create_users()
        return api_response({"created": created})


@ns.route("/users/parse")
class AdminParseUsers(Resource):
    @ns.doc("parse_users_file")
    @ns.expect(parse_users_input)
    @marshal_with(ns, parse_users_output)
    def post(self):
        """Parse a .csv/.xlsx file into a list of users to create (nothing is created)"""
        args = parse_users_input.parse_args()
        user = get_api_user(args)
        if not user.has(objs.Permission.root):
            server.custom_abort(403, "Forbidden: Root access required")
        return api_response(admin.parse_user())

@ns.route("/log/<log_id>")
class AdminLog(Resource):
    @ns.doc("get_log")
    @ns.expect(base_request_parser)
    def get(self, log_id):
        """Get a specific log entry by ID"""
        user = get_api_user(base_request_parser.parse_args())
        if not user.has(objs.Permission.admin):
            server.custom_abort(403, "Forbidden: Admin access required")
        path = log_path / f"{log_id}.log"
        if not path.exists():
            server.custom_abort(404, "Log entry not found")
        return api_response({
            "id": log_id,
            "content": path.read_text(encoding="utf-8")
        })