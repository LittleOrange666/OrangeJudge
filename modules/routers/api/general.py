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

from flask import Response, request
from flask_login import login_user, logout_user, current_user
from flask_restx import Resource, fields
from pygments import lexers

from .base import get_api_user, api_response, api, marshal_with, request_parser, Args, Form, File, paging, \
    pagination, base_request_parser
from ... import submitting, datas, objs, tools, executing, tasks, contests, server, constants, login, config, pubs

ns = api.namespace("general", path="/", description="General API endpoints")

prepares = {k: lexers.get_lexer_by_name(k) for lexer in lexers.get_all_lexers() for k in lexer[1]}

# region Models
submission_post_input = request_parser(
    Form("lang", "Programming language used for submission (not needed for output-only problems)", required=False),
    Form("code", "Source code to be submitted (not needed for output-only problems)", required=False),
    Form("pid", "Problem ID for the submission"),
    Form("cid", "Contest ID if applicable", required=False),
    Form("input", "Input for test submissions", required=False),
    File("outputs", "Output files for output-only problems: output_<k>.txt files or zip archives of them "
                    "(can be given multiple times)", required=False)
)
submission_post_output = ns.model("SubmissionOutput", {
    "submission_id": fields.String(description="ID of the submission created")
})
submission_get_input = request_parser(Args("submission_id", "Id of the submission to retrieve", int))
submission_get_output = ns.model("SubmissionDetailsOutput", {
    "lang": fields.String(description="Programming language used for the submission"),
    "source_code": fields.String(description="Source code of the submission"),
    "completed": fields.Boolean(description="Whether the submission is completed"),
    "ce_msg": fields.String(description="Compilation error message if any"),
    "result": fields.Raw(description="Result of the submission, varies based on problem type"),
    "input": fields.String(description="Input for test submissions", required=False),
    "output": fields.String(description="Output for test submissions", required=False),
    "error": fields.String(description="Error output for test submissions", required=False),
    "pid": fields.String(description="Problem ID associated with the submission"),
    "simple_result": fields.String(description="Simple result string"),
    "cid": fields.String(description="Contest ID if applicable"),
    "contest": fields.String(description="Contest name if applicable"),
    "pos": fields.Integer(description="Position in the judging queue"),
    "je": fields.Boolean(description="Whether judging failed with a system error"),
    "log_uid": fields.String(description="Id of the system error's log (admins only, see /admin/log/<id>)",
                             required=False),
})

status_item_model = ns.model("StatusItem", {
    "id": fields.String(description="Submission ID"),
    "time": fields.Float(description="Submission timestamp"),
    "user_id": fields.String(description="Username of submitter"),
    "user_name": fields.String(description="Display name of submitter"),
    "problem_id": fields.String(description="Problem ID"),
    "problem_name": fields.String(description="Problem name"),
    "lang": fields.String(description="Programming language"),
    "result": fields.String(description="Submission result"),
    "can_see": fields.Boolean(description="Whether current user can see full details"),
    "can_rejudge": fields.Boolean(description="Whether current user can rejudge"),
})
status_list_output = ns.model("StatusListOutput", {
    "show_pages": fields.List(fields.Integer, description="List of page numbers to display"),
    "page_count": fields.Integer(description="Total number of pages"),
    "page": fields.Integer(description="Current page number"),
    "data": fields.List(fields.Nested(status_item_model), description="List of submission status items"),
})

rejudge_output = ns.model("RejudgeOutput", {
    "message": fields.String(default="OK", description="Status message")
})

judge_info_toolchain_item = ns.model("JudgeInfoToolchainItem", {
    "key": fields.String(description="Kind of the detail, e.g. compiler, vendor, stdlib, edition, status"),
    "value": fields.String(description="The detail"),
})
judge_info_item = ns.model("JudgeInfoItem", {
    "name": fields.String(description="Language name/branch"),
    "compile": fields.String(description="Sample compile command"),
    "run": fields.String(description="Sample execution command"),
    "ext": fields.String(description="Source file extension"),
    "ext_default": fields.Boolean(description="Whether this is the language new files with this extension get"),
    "language": fields.String(description="Language the branch belongs to, e.g. C++"),
    "version": fields.String(description="First line of the toolchain's version output, empty if unknown"),
    "version_detail": fields.String(description="Full version output of the toolchain, empty if unknown"),
    "toolchain": fields.List(fields.Nested(judge_info_toolchain_item),
                             description="Static toolchain details from the language config"),
})
judge_info_output = ns.model("JudgeInfoOutput", {
    "langs": fields.List(fields.Nested(judge_info_item), description="List of supported languages"),
})
# endregion

# region Parsers
status_get_input = request_parser(
    Args("user", type=str, required=False, help="Filter by username"),
    Args("pid", type=str, required=False, help="Filter by problem ID"),
    Args("result", type=str, required=False, help="Filter by result (e.g., AC, WA, TLE)"),
    Args("lang", type=str, required=False, help="Filter by programming language"),
    *paging()
)
rejudge_input = request_parser(
    Form("idx", "Submission ID to rejudge", type=int, required=True),
    Form("cid", "Contest ID if applicable", type=str, required=False)
)
rejudge_all_input = request_parser(
    Form("pid", "Problem ID to rejudge submissions for", type=str, required=True),
    Form("cid", "Contest ID if applicable", type=str, required=False),
    Form("result", "Filter by result (e.g., AC, WA, TLE)", type=str, required=False),
    Form("lang", "Filter by programming language", type=str, required=False),
    Form("user", "Filter by username", type=str, required=False)
)


# endregion


def can_manage_problem(user, pdat: datas.Problem | None) -> bool:
    """Admins and the problem's owners (the same users who can edit it) can rejudge its submissions."""
    return user.has(objs.Permission.admin) or (pdat is not None and user.id in pdat.new_datas.users)

@ns.route("/submission")
class Submission(Resource):
    @ns.doc("submit_code")
    @ns.expect(submission_post_input)
    @marshal_with(ns, submission_post_output)
    def post(self):
        """Submit code for a problem or test."""
        args = submission_post_input.parse_args()
        user = get_api_user(args)
        pid = args["pid"]
        cid = args.get("cid")
        pdat = datas.first(datas.Problem, pid=pid)
        if pid != "test" and pdat is not None and pdat.datas.output_only:
            idx = submitting.submit_output_only(pid, request.files.getlist("outputs"), cid, user)
            return api_response({"submission_id": idx})
        lang = args.get("lang")
        code = args.get("code")
        if not lang or code is None:
            server.custom_abort(400, "Missing lang or code")
        code = code.replace("\n\n", "\n")
        if pid == "test":
            inp = args["input"]
            if inp is None:
                inp = ""
            idx = submitting.test_submit(lang, code, inp, user)
        else:
            idx = submitting.submit(lang, pid, code, cid, user)
        return api_response({"submission_id": idx})

    @ns.doc("submission_details")
    @ns.expect(submission_get_input)
    @marshal_with(ns, submission_get_output)
    def get(self):
        """Get details of a specific submission."""
        args = submission_get_input.parse_args()
        user = get_api_user(args)
        idx = args["submission_id"]
        dat = datas.get_by_id(datas.Submission, idx)
        if dat is None:
            server.custom_abort(404, "Submission not found.")
        if not user.has(objs.Permission.admin) and dat.user_id != user.data.id:
            server.custom_abort(403, "You do not have permission to view this submission.")
        lang = dat.language
        source = tools.read(dat.path / dat.source)
        completed = dat.completed
        ce_msg = dat.ce_msg
        pdat: datas.Problem = dat.problem
        ret = {"lang": lang,
               "source_code": source,
               "completed": completed,
               "ce_msg": ce_msg,
               "pid": pdat.pid,
               "simple_result": dat.simple_result or "unknown"}
        info = dat.datas
        ret["je"] = info.JE
        if info.JE and user.has(objs.Permission.admin):
            ret["log_uid"] = info.log_uuid
        contest = ""
        cid = ""
        if pdat.pid == "test":
            ret["result"] = dat.simple_result or "unknown"
            ret["input"] = tools.read_default(dat.path / info.infile)
            ret["output"] = tools.read_default(dat.path / info.outfile)
            ret["error"] = tools.read_default(dat.path / constants.error_filename)
        else:
            testcase_path = dat.path / "testcases"
            problem_info = pdat.datas
            super_access = user.has(objs.Permission.admin) or user.id in problem_info.users
            protected = not problem_info.public_testcase or bool(dat.contest_id)
            checker_protected = not problem_info.public_checker or bool(dat.contest_id)
            if dat.contest_id:
                cdat: datas.Contest = dat.contest
                contest = cdat.name
                cid = cdat.cid
            result_data = dat.results
            group_results = {}
            result = {}
            detail = []
            for i,res in enumerate(result_data.results):
                tc_result = {
                    "result": res.result.name,
                    "time": res.time,
                    "mem": res.mem,
                    "score": res.score
                }
                if tc_result["result"] not in ("SKIP", "PASS") and (res.sample or super_access or not protected):
                    tc_result["in_txt"] = tools.read_default(testcase_path / f"{i}.in")
                    if res.has_output:
                        tc_result["out_txt"] = tools.read_default(testcase_path / f"{i}.out")
                    tc_result["ans_txt"] = tools.read_default(testcase_path / f"{i}.ans")
                if tc_result["result"] not in ("SKIP",) and (res.sample or super_access or not checker_protected):
                    tc_result["info"] = res.info
                detail.append(tc_result)
            result["detail"] = detail
            if completed and not info.JE:
                result["CE"] = result_data.CE
                gpr = result_data.group_results
                if len(gpr) > 0 and type(next(iter(gpr.values()))) is objs.GroupResult:
                    group_results = {k: {"result": v.result.name,
                                         "gained_score": v.gained_score,
                                         "time": v.time,
                                         "mem": v.mem} for k, v in gpr.items()}
                result["total_score"] = result_data.total_score
                result["group_result"] = group_results
                if result_data.summary_msg:
                    result["summary_msg"] = result_data.summary_msg  # written by the problem's summary program
                cc_mode = problem_info.codechecker_mode
                see_cc = cc_mode == objs.CodecheckerMode.public or cc_mode == objs.CodecheckerMode.private and super_access
                if see_cc and not result_data.CE:
                    result["cc"] = tools.read_default(dat.path / "codechecker_result.txt", default="INFO NOT FOUND")
            ret["result"] = result
        ret["cid"] = cid
        ret["contest"] = contest
        ret["pos"] = tasks.get_queue_position(dat)
        return api_response(ret)


@ns.route("/submission/wait")
class SubmissionWait(Resource):
    @ns.doc("wait_for_submission")
    @ns.expect(submission_get_input)
    def get(self):
        """Wait for a submission to be completed."""
        args = submission_get_input.parse_args()
        user = get_api_user(args)
        idx = args["submission_id"]
        dat = datas.get_by_id(datas.Submission, idx)
        if dat is None:
            server.custom_abort(404, "Submission not found.")
        if not user.has(objs.Permission.admin) and dat.user_id != user.data.id:
            server.custom_abort(403, "You do not have permission to view this submission.")
        pubsub = pubs.open_submission_stream(dat.id, user.id)
        if pubsub is None:
            server.custom_abort(429, "Too many open submission streams.")
        datas.db.session.refresh(dat)  # re-read after subscribing, so a completion in between is not missed
        completed = dat.completed
        # the stream may last a minute: give the database connection back before streaming
        datas.db.session.close()
        return Response(
            pubs.submission_stream(pubsub, user.id, completed),
            mimetype='text/event-stream',
            headers={'Cache-Control': 'no-cache', 'Connection': 'keep-alive', 'X-Accel-Buffering': 'no'}
        )


@ns.route("/status")
class Status(Resource):
    @ns.doc("get_global_status")
    @ns.expect(status_get_input)
    @marshal_with(ns, status_list_output)
    def get(self):
        """Get global submission status (non-contest submissions)."""
        args = status_get_input.parse_args()
        user = get_api_user(args, require_login=False)

        status_query = submitting.visible_in_status(datas.filter_by(datas.Submission, contest_id=None), user)
        if args["user"]:
            user_filter = datas.filter_by(datas.User, username=args["user"])
            if user_filter.count() == 0:
                status_query = status_query.filter_by(id=-1)
            else:
                status_query = status_query.filter_by(user=user_filter.first())
        if args["pid"]:
            status_query = status_query.filter_by(pid=args["pid"])
        if args["result"] and args["result"] in objs.TaskResult.__members__:
            status_query = status_query.filter_by(simple_result_flag=objs.TaskResult[args["result"]].name)
        if args["lang"] and args["lang"] in executing.langs:
            status_query = status_query.filter_by(language=args["lang"])

        got_data, page_cnt, page_idx, show_pages = pagination(status_query, args)
        out = []
        for obj in got_data:
            obj: datas.Submission
            problem = datas.filter_by(datas.Problem, pid=obj.pid)
            problem_name = problem.first().name if problem.count() else "unknown"
            result = obj.simple_result or "unknown"
            can_see = user.is_authenticated and (user.has(objs.Permission.admin) or
                                                 user.id == obj.user.username or
                                                 (obj.problem and obj.problem.user and
                                                  obj.problem.user.username == user.id))
            can_rejudge = can_see and (user.has(objs.Permission.admin) or (
                    obj.problem and obj.problem.user and obj.problem.user.username == user.id))
            out.append({
                "id": str(obj.id),
                "time": obj.time.timestamp(),
                "user_id": obj.user.username,
                "user_name": obj.user.display_name,
                "problem_id": obj.pid,
                "problem_name": problem_name,
                "lang": obj.language,
                "result": result,
                "can_see": can_see,
                "can_rejudge": can_rejudge
            })
        return api_response({
            "show_pages": show_pages, "page_count": page_cnt, "page": page_idx, "data": out
        })


@ns.route("/rejudge")
class Rejudge(Resource):
    @ns.doc("rejudge_submission")
    @ns.expect(rejudge_input)
    @marshal_with(ns, rejudge_output)
    def post(self):
        """Rejudge a single submission."""
        args = rejudge_input.parse_args()
        user = get_api_user(args)
        if not user.is_authenticated:
            server.custom_abort(403, "Authentication required to rejudge.")

        with datas.SessionContext():
            dat = datas.get_by_id(datas.Submission, args["idx"])
            if dat is None:
                server.custom_abort(404, "Submission not found.")
            if args["cid"]:
                if dat.contest is None or dat.contest.cid != args["cid"]:
                    server.custom_abort(400, "Submission does not belong to the specified contest.")
                cdat: datas.Contest = datas.first(datas.Contest, cid=args["cid"])
                if cdat is None:
                    server.custom_abort(404, "Contest not found.")
                if not contests.check_super_access(cdat, user):  # Assuming this is the correct permission check
                    server.custom_abort(403, "Permission denied to rejudge in this contest.")
            else:
                if dat.contest_id is not None:
                    server.custom_abort(400, "Submission is part of a contest, specify CID.")
                if not can_manage_problem(user, dat.problem):
                    server.custom_abort(403, "Permission denied to rejudge this submission.")
            if not dat.completed:
                server.custom_abort(400, "Cannot rejudge an uncompleted submission.")
            tasks.rejudge(dat, "wait for rejudge")
            datas.add(dat)
        return api_response({"message": "Submission rejudged successfully."})


@ns.route("/rejudge_all")
class RejudgeAll(Resource):
    @ns.doc("rejudge_all_submissions")
    @ns.expect(rejudge_all_input)
    @marshal_with(ns, rejudge_output)
    def post(self):
        """Rejudge multiple submissions based on filters."""
        args = rejudge_all_input.parse_args()
        user = get_api_user(args)
        if not user.is_authenticated:
            server.custom_abort(403, "Authentication required to rejudge.")

        pid = args["pid"]
        if pid == "":
            server.custom_abort(400, "Problem ID cannot be empty.")

        with datas.SessionContext():
            if args["cid"]:
                cdat: datas.Contest = datas.first(datas.Contest, cid=args["cid"])
                if cdat is None:
                    server.custom_abort(404, "Contest not found.")
                if not contests.check_super_access(cdat, user):  # Assuming this is the correct permission check
                    server.custom_abort(403, "Permission denied to rejudge in this contest.")

                probs = cdat.datas.problems
                if pid not in probs:
                    server.custom_abort(404, "Problem not found in contest.")
                the_pid = probs[pid].pid
                prob = datas.first(datas.Problem, pid=the_pid)
                if prob is None:
                    server.custom_abort(404, "Problem not found.")
                status_query = datas.filter_by(datas.Submission, problem_id=prob.id, contest_id=cdat.id, completed=True)
            else:
                if pid == "test":
                    server.custom_abort(400, "Test problem submissions cannot be rejudged en masse.")
                prob = datas.first(datas.Problem, pid=pid)
                if prob is None:
                    server.custom_abort(404, "Problem not found.")
                if not can_manage_problem(user, prob):
                    server.custom_abort(403, "Permission denied to rejudge submissions for this problem.")
                status_query = datas.filter_by(datas.Submission, problem_id=prob.id, contest_id=None, completed=True)

            if args["result"] and args["result"] in objs.TaskResult.__members__:
                status_query = status_query.filter_by(simple_result_flag=objs.TaskResult[args["result"]].name)
            if args["lang"] and args["lang"] in executing.langs:
                status_query = status_query.filter_by(language=args["lang"])
            if args["user"]:
                user_filter = datas.filter_by(datas.User, username=args["user"])
                if user_filter.count() == 0:
                    status_query = status_query.filter_by(user_id=-1)
                else:
                    status_query = status_query.filter_by(user=user_filter.first())

            for a_submit in status_query:
                tasks.rejudge(a_submit, "wait for rejudge")
                datas.add(a_submit)

        return api_response({"message": "All matching submissions rejudged successfully."})


@ns.route("/judge_info")
class JudgeInfo(Resource):
    @ns.doc("get_judge_information")
    @marshal_with(ns, judge_info_output)
    def get(self):
        """Get information about supported programming languages and judge commands."""
        out = []
        for lang in executing.langs.values():
            out.append({"name": lang.branch, "compile": " ".join(lang.sample_compile_cmd),
                        "run": " ".join(lang.sample_exec_cmd), "ext": lang.source_ext,
                        "ext_default": executing.lang_for_filename("file" + lang.source_ext) == lang.branch,
                        "language": lang.data["name"], "version": lang.version,
                        "version_detail": lang.version_detail,
                        "toolchain": [{"key": k, "value": v} for k, v in lang.info.items()]})
        return api_response({"langs": out})


server_info_output = ns.model("ServerInfoOutput", {
    "need_verify": fields.Boolean(description="Whether email verification is needed for signup"),
    "site_name": fields.String(description="Name of the server"),
    "version_info": fields.String(description="Version information of the server")
})

version_info = ""
if "ORANGEJUDGE_VERSION" in os.environ:
    version_info = "Version: " + os.environ["ORANGEJUDGE_VERSION"]


@ns.route("/server_info")
class ServerInfo(Resource):
    @ns.doc("get_server_information")
    @marshal_with(ns, server_info_output)
    def get(self):
        """Get basic server information."""
        return api_response({
            "need_verify": config.smtp.enabled,
            'site_name': config.server.server_name,
            'version_info': version_info
        })


login_status_output = ns.model("LoginStatusOutput", {
    "logged_in": fields.Boolean(description="Whether the user is logged in"),
    "username": fields.String(description="Username of the logged-in user", required=False),
    "display_name": fields.String(description="Display name of the logged-in user", required=False),
    "permissions": fields.List(fields.String, description="List of user permissions", required=False),
})

login_user_input = request_parser(
    Form("username", "Username for authentication", type=str, required=False),
    Form("password", "Password for authentication", type=str, required=False)
)


@ns.route("/login")
class Login(Resource):
    @ns.doc("login_status")
    @ns.expect(base_request_parser)
    @marshal_with(ns, login_status_output)
    def get(self):
        """Check login status."""
        user: login.User = current_user
        if user.is_authenticated:
            return api_response({"logged_in": True, "username": user.id, "display_name": user.data.display_name,
                                 "permissions": [perm for perm in user.data.permission_list()]})
        else:
            return api_response({"logged_in": False})

    @ns.doc("perform_login")
    @ns.expect(login_user_input)
    @marshal_with(ns, login_status_output)
    @server.login_limit
    def post(self):
        """Perform login using API key or username/password."""
        args = login_user_input.parse_args()
        api_key = args.get("api-key")
        username = args.get("username")
        password = args.get("password")

        if api_key:
            user_data = datas.first(datas.User, api_key=login.try_hash(api_key))
            if user_data is None:
                server.custom_abort(401, "Invalid API key.")
            user = login.User(user_data.username)
            login_user(user)
            return api_response({"logged_in": True, "username": user.id, "display_name": user.data.display_name,
                                 "permissions": [perm for perm in user.data.permission_list()]})
        elif username and password:
            user, err = login.try_login(username, password)
            if user is None:
                server.custom_abort(401, f"Login failed: {err}")
            login_user(user)
            return api_response({"logged_in": True, "username": user.id, "display_name": user.data.display_name,
                                 "permissions": [perm for perm in user.data.permission_list()]})
        else:
            server.custom_abort(400, "API key or username/password required for login.")

    @ns.doc("perform_logout")
    @ns.expect(base_request_parser)
    def delete(self):
        """Perform logout."""
        user = current_user
        if not user.is_authenticated:
            server.custom_abort(403, "User is not logged in.")
        logout_user()
        return api_response({"message": "Logged out successfully."})
