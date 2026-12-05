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
import re

from flask_restx import Resource, fields

from .base import get_api_user, api_response, api, marshal_with, request_parser, Form
from ... import objs, datas, constants, tools, server

ns = api.namespace("problem_set", path="/problem_set", description="Problem sets: public problems grouped by admins")

# region Models
problem_set_summary = ns.model("ProblemSetSummary", {
    "id": fields.Integer(description="Problem set ID"),
    "name": fields.String(description="Problem set name"),
    "description": fields.String(description="Problem set description"),
    "problem_count": fields.Integer(description="Number of problems shown (public ones)"),
})
problem_set_list_output = ns.model("ProblemSetListOutput", {
    "data": fields.List(fields.Nested(problem_set_summary), description="All problem sets, oldest first"),
})
problem_set_problem = ns.model("ProblemSetProblem", {
    "pid": fields.String(description="Problem ID"),
    "name": fields.String(description="Problem name"),
})
problem_set_detail = ns.model("ProblemSetDetail", {
    "id": fields.Integer(description="Problem set ID"),
    "name": fields.String(description="Problem set name"),
    "description": fields.String(description="Problem set description"),
    "problems": fields.List(fields.Nested(problem_set_problem), description="The public problems, in order"),
    "pids": fields.List(fields.String, required=False,
                        description="Admins only: every stored pid, including problems no longer public"),
})
problem_set_created = ns.model("ProblemSetCreated", {
    "id": fields.Integer(description="ID of the problem set created"),
})
# endregion

problem_set_input = request_parser(
    Form("name", "Name of the problem set", required=True),
    Form("description", "Description of the problem set", required=False, default=""),
    Form("problems", "Problem IDs in order, separated by spaces, commas or new lines", required=False, default=""),
)


def parse_problem_list(text: str) -> list[str]:
    """Split the submitted pids and check each one is a public problem; duplicates keep their first place."""
    pids = list(dict.fromkeys(p for p in re.split(r"[\s,]+", text) if p))
    if len(pids) > constants.problem_set_max_problems:
        server.custom_abort(400, f"A problem set holds at most {constants.problem_set_max_problems} problems")
    public = {p.pid for p in datas.Problem.query.filter(datas.Problem.pid.in_(pids), datas.Problem.is_public)}
    missing = [pid for pid in pids if pid not in public]
    if missing:
        server.custom_abort(400, f"Not public problems: {', '.join(missing[:10])}")
    return pids


def read_problem_set_input() -> tuple[str, str, list[str]]:
    args = problem_set_input.parse_args()
    get_api_user(args, objs.Permission.admin)
    name = args["name"]
    tools.check_name(name, "Problem set")
    description = args.get("description") or ""
    if len(description) > constants.problem_set_description_max_length:
        server.custom_abort(400, f"Description must be at most {constants.problem_set_description_max_length} "
                                 f"characters")
    return name, description, parse_problem_list(args.get("problems") or "")


def public_problems(pids: list[str]) -> list[datas.Problem]:
    """The problems of the list that exist and are public, in the list's order."""
    found = {p.pid: p for p in datas.Problem.query.filter(datas.Problem.pid.in_(pids), datas.Problem.is_public)}
    return [found[pid] for pid in pids if pid in found]


def problem_set_or_404(set_id: int) -> datas.ProblemSet:
    dat = datas.get_by_id(datas.ProblemSet, set_id)
    if dat is None:
        server.custom_abort(404, "Problem set not found.")
    return dat


@ns.route("")
class ProblemSetIndex(Resource):
    @ns.doc("list_problem_sets")
    @marshal_with(ns, problem_set_list_output)
    def get(self):
        """Lists every problem set."""
        get_api_user(request_parser().parse_args(), require_login=False)
        sets = datas.ProblemSet.query.order_by(datas.ProblemSet.id).all()
        return api_response({"data": [{"id": s.id, "name": s.name, "description": s.description,
                                       "problem_count": len(public_problems(s.problems))} for s in sets]})

    @ns.doc("create_problem_set")
    @ns.expect(problem_set_input)
    @marshal_with(ns, problem_set_created)
    def post(self):
        """Creates a problem set (admins only)."""
        name, description, pids = read_problem_set_input()
        with datas.SessionContext():
            dat = datas.ProblemSet(name=name, description=description, problems=pids)
            datas.add(dat)
            datas.flush()
            set_id = dat.id
        return api_response({"id": set_id})


@ns.route("/<int:set_id>")
class ProblemSetDetail(Resource):
    @ns.doc("get_problem_set")
    @marshal_with(ns, problem_set_detail)
    def get(self, set_id: int):
        """Gets a problem set with its public problems."""
        user = get_api_user(request_parser().parse_args(), require_login=False)
        dat = problem_set_or_404(set_id)
        ret = {"id": dat.id, "name": dat.name, "description": dat.description,
               "problems": [{"pid": p.pid, "name": p.name} for p in public_problems(dat.problems)]}
        if user.is_authenticated and user.has(objs.Permission.admin):
            ret["pids"] = list(dat.problems)
        return api_response(ret)

    @ns.doc("update_problem_set")
    @ns.expect(problem_set_input)
    def put(self, set_id: int):
        """Replaces a problem set's name, description and problems (admins only)."""
        name, description, pids = read_problem_set_input()
        with datas.SessionContext():
            dat = problem_set_or_404(set_id)
            dat.name, dat.description, dat.problems = name, description, pids
            datas.add(dat)
        return api_response({})

    @ns.doc("delete_problem_set")
    def delete(self, set_id: int):
        """Deletes a problem set (admins only); its problems are not touched."""
        get_api_user(request_parser().parse_args(), objs.Permission.admin)
        with datas.SessionContext():
            datas.delete(problem_set_or_404(set_id))
        return api_response({})
