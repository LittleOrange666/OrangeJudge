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

import json
import math
import queue
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from loguru import logger

from . import executing, constants, tools, locks, datas, config, judge, objs, pubs, scoring
from .judge import SandboxUser
from .objs import TaskResult
from .server import app

last_judged = locks.Counter()

queue_position = locks.Counter()

executor = ThreadPoolExecutor(max_workers=config.judge.workers)


def run(lang: executing.Language, file: Path, env: executing.Environment, stdin: Path, stdout: Path,
        dat: datas.Submission) -> str:
    """
    Execute and evaluate a submitted program.

    This function compiles the submitted code, runs it with the provided input,
    and evaluates the output. It handles various execution scenarios including
    compilation errors, runtime errors, time limit exceeded, and successful runs.

    Parameters:
    lang (executing.Language): The programming language of the submission.
    file (Path): Path to the submitted source code file.
    env (executing.Environment): The execution environment.
    stdin (Path): Path to the input file.
    stdout (Path): Path to the output file.
    dat (datas.Submission): The submission data object.

    Returns:
    str: A string indicating the result of the execution. Possible values include:
         "CE" for Compilation Error,
         "TLE" for Time Limit Exceeded,
         "OLE" for Output Limit Exceeded,
         "RE" for Runtime Error (with additional details),
         "OK" for successful execution (with time and memory usage).
    """
    filename = env.send_file(file)
    filename, ce_msg = lang.compile(filename, env)
    if ce_msg:
        dat.ce_msg = ce_msg
        return "CE"
    exec_cmd = lang.get_execmd(filename)
    Path(stdout).touch()
    in_file = env.send_rand_file(stdin)
    out_file = env.send_rand_file(stdout)
    err_file = env.path(constants.error_filename)
    SandboxUser.running.readable(in_file)
    SandboxUser.running.writeable(out_file)
    res = env.run(exec_cmd, 10 * 1000, 1000, in_file, out_file, err_file, user=SandboxUser.running,
                  seccomp_rule=lang.seccomp_rule, save_seccomp_info=True,
                  memory_limit_check_only=lang.memory_limit_check_only)
    logger.debug(res)
    if res.result == "JE":
        return "JE: " + res.error
    if res.result == "TLE":
        return "TLE: The custom test execution time exceeded the 10 second limit"
    tools.copy(err_file.full, Path(file).parent / constants.error_filename)
    if res.result == "RE":
        exit_code = str(res.exit_code)
        msg = constants.exit_codes.get(exit_code, exit_code)
        if res.signal == 31:
            return "RF: Violation of seccomp rules: " + res.seccomp_info
        if res.signal == 25:
            return "OLE: Output limit exceeded"
        sig_name = str(res.signal)
        if sig_name in constants.signal_names:
            sig_name = f"{sig_name} ({constants.signal_names[sig_name]})"
        return f"RE: {msg}: signal {sig_name}"
    if res.result == "MLE":
        return "MLE: The custom test execution memory exceeded the 1GB limit"
    env.get_file(stdout, out_file)
    time_usage = max(0.0, res.cpu_time - lang.base_time)
    memusage = max(0.0, res.memory - lang.base_memory)
    return f"OK: {time_usage}ms, {memusage}B"


def run_test(dat_id: int) -> None:
    with datas.SessionContext():
        dat = datas.get_by_id(datas.Submission, dat_id)
        lang = executing.langs[dat.language]
        env = executing.Environment()
        idx = str(dat.id)
        logger.info("run test", idx)
        source = dat.path / dat.source
        info = dat.datas
        in_file = dat.path / info.infile
        out_file = dat.path / info.outfile
        result = run(lang, source, env, in_file, out_file, dat)
        tools.create_truncated(out_file, out_file)
        dat.results = objs.SubmissionResult()
        dat.simple_result = result
        dat.simple_result_flag = result.split(":")[0]
        dat.completed = True
        datas.add(dat)
        pubs.pub_submission_info(dat_id, pubs.PROGRESS_MSG)


def run_problem(pid: str, dat_id: int) -> None:
    with datas.SessionContext():
        dat = datas.get_by_id(datas.Submission, dat_id)
        pdat = datas.first(datas.Problem, pid=pid)
        lang = executing.langs.get(dat.language)
        env = executing.Environment()
        dat_path = dat.path
        source = dat_path / dat.source
        just_pretest: bool = dat.just_pretest
        p_path = pdat.path
        problem_info = pdat.datas
        output_only = problem_info.output_only
        protected = ((not problem_info.public_testcase or bool(dat.period_id))
                     and dat.user.username not in problem_info.users)
        language = dat.language
        sent_source_other = env.send_rand_file(source, SandboxUser.judge.readable)
        info_file = dat_path / "info.yml"
        info_data = {"source": sent_source_other.inner.name, "language": dat.language, "problem": pdat.pid, "username": dat.user.username}
        with open(info_file, "w") as f:
            yaml.dump(info_data, f)
        env.send_file(info_file, SandboxUser.judge.readable)
    for fn in problem_info.library:
        env.send_file(p_path / "file" / fn, env.executable)
    sent_source = env.send_file(source)
    filename = sent_source
    if output_only:
        ce_msg = ""
    elif lang is None:
        ce_msg = f"Language {language!r} is not supported by this problem"
    elif problem_info.runner_enabled:
        judge_runner = env.send_file(p_path / "file" / problem_info.runner_source.get(language))
        judge_runner = env.rename(judge_runner, constants.runner_source_file_name + lang.source_ext)
        filename, ce_msg = lang.compile(sent_source, env, judge_runner)
    else:
        filename, ce_msg = lang.compile(sent_source, env)
    out_info = objs.SubmissionResult()
    results: list[objs.TestcaseResult] = []
    simple_result = "pretest passed" if just_pretest else "AC"
    top_score = problem_info.top_score
    total_score = 0
    appeared_result = set()
    codechecker_msg = ""
    out_info.protected = protected
    if ce_msg:
        with datas.SessionContext():
            dat = datas.get_by_id(datas.Submission, dat_id)
            dat.ce_msg = ce_msg
            out_info.CE = True
            dat.results = out_info
            dat.simple_result = "CE"
            dat.simple_result_flag = objs.TaskResult.CE.name
            dat.completed = True
            datas.add(dat)
            return
    tl = int(problem_info.timelimit) * problem_info.language_multipliers.get(language, 1)
    ml = int(problem_info.memorylimit)
    int_exec = []
    interact_num = max(1, int(problem_info.interact_num))
    if problem_info.is_interact and not output_only:
        int_file = env.send_file(p_path / problem_info.interactor.name, SandboxUser.judge.executable)
        int_lang = executing.langs[problem_info.interactor.lang]
        int_exec = int_lang.get_execmd(int_file)
    codechecker_score = top_score
    codechecker_name = TaskResult.OK
    if problem_info.codechecker_mode != objs.CodecheckerMode.disabled and not output_only:
        cc_file = env.send_file(p_path / problem_info.codechecker.name, SandboxUser.judge.executable)
        cc_lang = executing.langs[problem_info.codechecker.lang]
        cc_exec = cc_lang.get_execmd(cc_file)
        # sent_source is only readable by the compile user, sent_source_other is the judge user's copy
        res = env.call(cc_exec + [str(sent_source_other.sandbox), lang.branch],
                       user=SandboxUser.judge)  # here should resolve errors
        env.path("codechecker_result.txt").full.write_text(res.stdout)
        (dat_path / "codechecker_result.txt").write_text(res.stdout)
        codechecker_msg = res.stderr
        codechecker_name, codechecker_score = scoring.codechecker_verdict(res.return_code, res.stderr, top_score)
    out_info.codechecker_msg = codechecker_msg
    checker = env.send_file(p_path / problem_info.checker.name, SandboxUser.judge.executable)
    checker_cmd = executing.langs[problem_info.checker.lang].get_execmd(checker)
    exec_cmd = [] if output_only else lang.get_execmd(filename)
    outputs_path = dat_path / "outputs"
    testcase_path = dat_path / "testcases"
    testcase_path.mkdir(parents=True, exist_ok=True)
    testcases = problem_info.ordered_testcases()
    groups = scoring.init_groups(problem_info.groups, testcases, top_score)
    results = [objs.TestcaseResult(completed=False, result=TaskResult.PENDING, info="Waiting for judge")
               for _ in range(len(testcases))]

    summary_result: tuple[str, str] | None = None  # (simple_result, flag) decided by the custom summary program

    def default_simple_result(completed: bool) -> tuple[str, str]:
        if simple_result != "NA":
            return simple_result, objs.TaskResult.OK.name
        simple_result_ = "/".join(sorted(appeared_result))
        if len(appeared_result) == 1:
            simple_result_flag_ = list(appeared_result)[0]
        else:
            simple_result_flag_ = objs.TaskResult.PARTIAL.name
        if completed:
            simple_result_ += f" {total_score}%"
        return simple_result_, simple_result_flag_

    def save_result(completed: bool):
        out_info.results = results
        out_info.group_results = {k: v.to_result() for k, v in groups.items() if v.target_cnt > 0}
        out_info.total_score = total_score
        with datas.SessionContext():
            dat = datas.get_by_id(datas.Submission, dat_id)
            dat.results = out_info
            if completed and summary_result is not None:
                simple_result_, simple_result_flag = summary_result
            else:
                simple_result_, simple_result_flag = default_simple_result(completed)
            dat.simple_result = simple_result_
            dat.simple_result_flag = simple_result_flag
            dat.completed = completed
            datas.add(dat)
            pubs.pub_submission_info(dat.id, pubs.PROGRESS_MSG)

    def check_output(in_file_: Path, ans_file_: Path, out_file_: Path) -> tuple[TaskResult, str, float]:
        """Run the checker on (input, contestant output, answer) and return (result, message, score)."""
        in_path_ = env.send_rand_file(in_file_)
        out_path_ = env.send_rand_file(out_file_)
        ans_path_ = env.send_rand_file(ans_file_)
        env.readable(ans_path_, in_path_, out_path_, user=SandboxUser.judge)
        checker_out = env.call(checker_cmd + [in_path_, out_path_, ans_path_], user=SandboxUser.judge)
        env.protected(ans_path_, in_path_, out_path_)
        if judge.is_tle(checker_out):
            return TaskResult.FAIL, "Checker 執行時間過長", 0
        name_, score_ = scoring.checker_verdict(checker_out.return_code, checker_out.stderr, top_score)
        return name_, checker_out.stderr, score_

    unsaved_count = 0
    save_period = config.judge.save_period
    for i, testcase in enumerate(testcases):
        gp = testcase.group
        is_sample = testcase.sample
        if scoring.should_skip(groups, gp):
            scoring.record_skip(groups[gp])
            results[i] = objs.TestcaseResult(result=TaskResult.SKIP, info="Skipped")
            unsaved_count += 1
            continue
        if unsaved_count >= save_period:
            save_result(False)
            unsaved_count = 0
        time_usage = 0
        memusage = 0
        has_output = False
        score = 0
        tt = "testcases_gen" if testcase.gen else "testcases"
        in_file = p_path / tt / testcase.in_file
        ans_file = p_path / tt / testcase.out_file
        out_file = testcase_path / f"{i}.out"
        tools.create_truncated(Path(in_file), testcase_path / f"{i}.in")
        tools.create_truncated(Path(ans_file), testcase_path / f"{i}.ans")
        ret: tuple[TaskResult, str] = (TaskResult.OK, "")
        if just_pretest and not testcase.pretest:
            ret = (TaskResult.OK, "因為只執行預測測試，所以跳過")
            score = top_score
        elif output_only:
            # CMS "OutputOnly": the contestant's output of testcase k is stored as outputs/output_<k>.txt
            submitted = outputs_path / constants.output_only_output_name.format(i + 1)
            if submitted.is_file():
                tools.copy(submitted, out_file)
                has_output = True
                name, info, score = check_output(in_file, ans_file, out_file)
                ret = (name, info)
                tools.create_truncated(Path(out_file), Path(out_file))
            else:
                ret = (TaskResult.WA, "Output file not submitted")
        else:
            in_path = env.send_rand_file(in_file)
            out_path = env.send_rand_file(out_file)
            SandboxUser.judge.readable(in_path)
            SandboxUser.judge.writeable(out_path)
            if problem_info.is_interact:
                interr = env.path("interr.txt")
                all_res = env.communicate_run(exec_cmd, int_exec, interact_num, tl, ml, in_path, out_path,
                                              user=SandboxUser.running,
                                              interact_user=SandboxUser.judge,
                                              seccomp_rule=lang.seccomp_rule, interact_err_file=interr,
                                              memory_limit_check_only=lang.memory_limit_check_only)
                res = all_res.result
                decided = scoring.interactive_verdict(res, all_res.interact_result, interr.full.read_text)
                if decided is not None:
                    ret = decided
                if interact_num > 1 and res.result == "AC" and res.cpu_time - lang.base_time * interact_num > tl:
                    # CMS: with N > 1 the time limit applies to the total CPU time of all user processes
                    res.result = "TLE"
            else:
                res = env.run(exec_cmd, tl, ml, in_path, out_path, user=SandboxUser.running,
                              seccomp_rule=lang.seccomp_rule, memory_limit_check_only=lang.memory_limit_check_only)
            if ret[0] is not TaskResult.OK:
                pass  # verdict already decided by the interactor
            elif (failed := scoring.run_verdict(res)) is not None:
                ret = failed
            else:
                process_cnt = interact_num if problem_info.is_interact else 1
                time_usage = max(0, math.ceil(res.cpu_time - lang.base_time * process_cnt))
                memusage = math.ceil(max(0.0, res.memory - lang.base_memory * process_cnt) / 1024)
                groups[gp].time = max(groups[gp].time, time_usage)
                groups[gp].mem = max(groups[gp].mem, memusage)
                has_output = True
                env.get_file(out_file, out_path)
                name, info, score = check_output(in_file, ans_file, out_file)
                ret = (name, info)
                tools.create_truncated(Path(out_file), Path(out_file))
        ret, score = scoring.apply_codechecker(ret, score, codechecker_name, codechecker_score, top_score)
        if ret[0] == TaskResult.TLE:
            time_usage = tl
        result_tp = TaskResult.PASS if just_pretest and not testcase.pretest else ret[0]
        results[i] = objs.TestcaseResult(time=time_usage, mem=memusage, result=result_tp, info=ret[1],
                                         has_output=has_output, score=score, sample=is_sample)
        if ret[0] is not TaskResult.OK:
            appeared_result.add(ret[0].name)
            simple_result = "NA"
        scoring.record_testcase(groups[gp], ret[0], score)
        unsaved_count += 1
    total_score = scoring.finalize_groups(groups, top_score)
    if problem_info.summary_source and not just_pretest:
        default_flag = TaskResult[default_simple_result(True)[1]]
        meta = scoring.summary_meta(pid, dat_id, info_data["username"], language, str(sent_source_other.sandbox),
                                    top_score, default_flag, total_score, testcases, results, groups)
        verdict, total_score, out_info.summary_msg = run_summary(env, p_path, problem_info, meta, default_flag)
        summary_result = scoring.summary_simple_result(verdict, total_score)
    save_result(True)


SUMMARY_TIMEOUT_SECONDS = 10


def run_summary(env: executing.Environment, p_path: Path, problem_info: objs.ProblemInfo, meta: dict,
                default_flag: TaskResult) -> tuple[TaskResult, float, str]:
    """Run the problem's custom summary program on the judged results; raises scoring.SummaryError if it fails."""
    summary_file = env.send_file(p_path / problem_info.summary.name, SandboxUser.judge.executable)
    summary_cmd = executing.langs[problem_info.summary.lang].get_execmd(summary_file)
    meta_path = env.path("summary_meta.json")
    meta_path.full.write_text(json.dumps(meta))
    env.readable(meta_path, user=SandboxUser.judge)
    res = env.call(summary_cmd + [meta_path], user=SandboxUser.judge, timeout=SUMMARY_TIMEOUT_SECONDS)
    if judge.is_tle(res):
        raise scoring.SummaryError(f"summary program ran longer than {SUMMARY_TIMEOUT_SECONDS} s")
    if res.return_code:
        raise scoring.SummaryError(f"summary program exited with code {res.return_code}: "
                                   f"{res.stderr[:scoring.SUMMARY_SHOWN_OUTPUT_CHARS]}")
    return scoring.summary_verdict(res.stdout, problem_info.top_score, default_flag, meta["default_score"])


def get_queue_position(dat: datas.Submission) -> int:
    return max((dat.queue_position or 0) - queue_position.value, 0)


def runner(dat_id: int, pid: str):
    with app.app_context():
        logger.info(f"get {dat_id} with problem {pid!r}")
        judge.lazy_queue.set(queue.Queue())
        try:
            if pid == "test":
                run_test(dat_id)
            else:
                run_problem(pid, dat_id)
            pubs.pub_submission_info(dat_id, pubs.COMPLETED_MSG)
        except Exception as e:
            log_uuid = tools.save_error_log(e)
            with datas.SessionContext():
                dat = datas.get_by_id(datas.Submission, dat_id)
                info = dat.datas
                info.JE = True
                info.log_uuid = log_uuid
                dat.datas = info
                dat.simple_result = objs.TaskResult.JE.value
                dat.simple_result_flag = objs.TaskResult.JE.name
                dat.completed = True
                dat.running = False
                datas.add(dat)
            pubs.pub_submission_info(dat_id, pubs.COMPLETED_MSG)


def queue_receiver():
    with app.app_context():
        while True:
            try:
                dat_id = None
                pid = None
                with datas.SessionContext():
                    dat = datas.first(datas.Submission, completed=False, running=False)
                    if dat is not None:
                        dat.running = True
                        dat_id = dat.id
                        pid = dat.pid
                        datas.add(dat)
                        last_judged.inc()
                if dat_id is None:
                    time.sleep(config.judge.period)
                else:
                    executor.submit(runner, dat_id, pid)
            except Exception as e:
                logger.error(f"Error in queue receiver: {e}")
                logger.debug(traceback.format_exc())
                time.sleep(30)


def enqueue(idx: int) -> int:
    logger.info(f"enqueue {idx}")
    return queue_position.inc()


def rejudge(dat: datas.Submission, msg: str = "wait system test"):
    dat.simple_result = msg
    dat.simple_result_flag = objs.TaskResult.PENDING.name
    dat.completed = False
    dat.running = False
    dat.queue_position = enqueue(dat.id)


def init():
    with datas.SessionContext():
        for submission in datas.get_all(datas.Submission, completed=False, running=True):
            submission.running = False
            datas.add(submission)
            enqueue(submission.id)
    threading.Thread(target=queue_receiver, daemon=True).start()
