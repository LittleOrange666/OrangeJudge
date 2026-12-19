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

import shutil
from pathlib import Path
from typing import Callable

from loguru import logger

from . import constants, tools, judge, objs, config
from .constants import lang_path
from .judge import SandboxPath, SandboxUser


class Environment:
    __slots__ = ("dirname", "cwd")

    def __init__(self):
        """
        Initialize the Environment class.

        This method sets up the environment by creating a directory with a random name,
        and initializing command prefixes for different execution contexts.
        """
        self.dirname: str = tools.random_string()
        self.cwd: SandboxPath = self.path("")
        self.cwd.full.mkdir(parents=True, exist_ok=True)
        judge.chown(self.cwd, SandboxUser.judge.name)
        judge.chgrp(self.cwd, SandboxUser.compile.name)
        judge.chmod(self.cwd, 0o731)

    def path(self, path: str) -> SandboxPath:
        """
        Create a SandboxPath object for the given path.

        Args:
            path (str): The path to create a SandboxPath for.

        Returns:
            SandboxPath: A SandboxPath object representing the given path within the sandbox.
        """
        return SandboxPath(self.dirname, path)

    def rand_path(self, suffix: str = "") -> SandboxPath:
        """
        Create a SandboxPath object for a random path within the sandbox.

        Args:
            suffix (str): The suffix to append to the random path.

        Returns:
            SandboxPath: A SandboxPath object representing the random path within the sandbox.
        """
        return self.path(tools.random_string() + suffix)

    def send_file(self, filepath: Path, nxt: Callable[[SandboxPath], None] | None = None) -> SandboxPath:
        """
        Send a file to the sandbox environment.

        Args:
            filepath (Path): The path of the file to send.
            nxt (Callable[[SandboxPath], None] | None, optional): A function to call on the created SandboxPath. Defaults to None.

        Returns:
            SandboxPath: A SandboxPath object representing the file sent in the sandbox.
        """
        logger.debug(f"send {filepath}")
        out = self.path(filepath.name)
        if not filepath.is_file():
            filepath.touch()
        tools.copy(filepath, out.full)
        if nxt is None:
            self.protected(out)
        else:
            nxt(out)
        return out

    def send_rand_file(self, filepath: Path, nxt: Callable[[SandboxPath], None] | None = None) -> SandboxPath:
        """
            Send a file to a random location in the sandbox environment.

            This function copies a file to a random path within the sandbox, optionally applies
            a custom function to the new file, and returns the new SandboxPath.

            Args:
                filepath (Path): The path of the file to send to the sandbox.
                nxt (Callable[[SandboxPath], None] | None, optional): A function to call on the
                    created SandboxPath. If None, the file will be protected. Defaults to None.

            Returns:
                SandboxPath: A SandboxPath object representing the randomly named file in the sandbox.
        """
        out = self.rand_path(filepath.suffix)
        logger.debug(f"send {filepath} to {out.sandbox}")
        if not filepath.is_file():
            filepath.touch()
        tools.copy(filepath, out.full)
        if nxt is None:
            self.protected(out)
        else:
            nxt(out)
        return out

    def rename(self, filename: SandboxPath, newname: str) -> SandboxPath:
        """
        Rename a file in the sandbox environment.

        Args:
            filename (SandboxPath): The current SandboxPath of the file.
            newname (str): The new name for the file.

        Returns:
            SandboxPath: A new SandboxPath object representing the renamed file.
        """
        ret = self.path(newname)
        tools.move(filename.full, ret.full)
        return ret

    def get_file(self, filepath: Path, source: None | SandboxPath = None) -> None:
        """
        Retrieve a file from the sandbox environment.

        Args:
            filepath (Path): The destination path for the retrieved file.
            source (None | SandboxPath, optional): The source SandboxPath. If None, it's derived from filepath. Defaults to None.
        """
        if source is None:
            source = self.path(filepath.name)
        judge.call(["chown", "root:root", str(source.sandbox)])
        tools.move(source.full, filepath.absolute())

    def simple_path(self, filepath: SandboxPath) -> SandboxPath:
        """
        Simplify a SandboxPath by moving it to the root of the sandbox environment if necessary.

        Args:
            filepath (SandboxPath): The SandboxPath to simplify.

        Returns:
            SandboxPath: A simplified SandboxPath.
        """
        target = self.path(filepath.inner.name)
        if target.inner != filepath.inner:
            tools.move(filepath.full, target.full)
        return target

    def rm_file(self, filepath: Path) -> None:
        """
        Remove a file from the sandbox environment.

        Args:
            filepath (Path): The path of the file to remove.
        """
        tools.delete(self.path(filepath.name).full)

    @staticmethod
    def writeable(*filenames: SandboxPath, user: SandboxUser | None = None) -> None:
        """
        Make files writable by all users in the sandbox environment.

        Args:
            *filenames (SandboxPath): The SandboxPaths to make writable.
            user (SandboxUser | None, optional): The user to make the files writable. Defaults to None (all_user).
        """
        for filename in filenames:
            if not filename.full.parent.exists():
                filename.full.parent.mkdir(parents=True, exist_ok=True)
                judge.chmod(filename.parent, 0o777)
            if not filename.exists():
                filename.full.touch()
            if user is None:
                judge.chmod(filename, 0o766)
            else:
                user.writeable(filename)

    @staticmethod
    def executable(*filenames: SandboxPath, user: SandboxUser | None = None) -> None:
        """
        Make files executable by all users in the sandbox environment.

        Args:
            *filenames (SandboxPath): The SandboxPaths to make executable.
            user (SandboxUser | None, optional): The user to make the files executable. Defaults to None (all_user).
        """
        for filename in filenames:
            if user is None:
                judge.chmod(filename, 0o755)
            else:
                user.executable(filename)

    @staticmethod
    def readable(*filenames: SandboxPath, user: SandboxUser | None = None) -> None:
        """
        Make files readable by all users in the sandbox environment.

        Args:
            *filenames (SandboxPath): The SandboxPaths to make readable.
            user (SandboxUser | None, optional): The user to make the files readable. Defaults to None (all_user).
        """
        for filename in filenames:
            if user is None:
                judge.chmod(filename, 0o744)
            else:
                user.executable(filename)

    @staticmethod
    def protected(*filenames: SandboxPath) -> None:
        """
        Make files accessible only by the owner in the sandbox environment.

        Args:
            *filenames (SandboxPath): The SandboxPaths to protect.
        """
        for filename in filenames:
            judge.chmod(filename, 0o700)

    def call(self, cmd: list[str], user: SandboxUser = SandboxUser.root, stdin: str = "",
             timeout: float | None = None) -> objs.CallResult:
        return judge.call(cmd, user, stdin, timeout, str(self.cwd))

    def run(self, cmd: list[str], tl: int = 1000, ml: int = 128, in_file: SandboxPath | None = None,
            out_file: SandboxPath | None = None,
            err_file: SandboxPath | None = None, seccomp_rule: judge.SeccompRule | None = judge.SeccompRule.general,
            user: SandboxUser = SandboxUser.nobody, save_seccomp_info: bool = False,
            memory_limit_check_only: bool = False) -> objs.Result:
        return judge.run(cmd, tl, ml, in_file, out_file, err_file, seccomp_rule, user, str(self.cwd), save_seccomp_info,
                         memory_limit_check_only)

    def interact_run(self, cmd: list[str], interact_cmd: list[str], tl: int = 1000, ml: int = 128,
                     in_file: SandboxPath | None = None,
                     out_file: SandboxPath | None = None,
                     err_file: SandboxPath | None = None, interact_err_file: SandboxPath | None = None,
                     seccomp_rule: judge.SeccompRule | None = judge.SeccompRule.general,
                     user: SandboxUser = SandboxUser.nobody, interact_user: SandboxUser = SandboxUser.nobody,
                     memory_limit_check_only: bool = False) -> objs.InteractResult:
        return judge.interact_run(cmd, interact_cmd, tl, ml, in_file, out_file, err_file, interact_err_file,
                                  seccomp_rule, user, interact_user, str(self.cwd), memory_limit_check_only)

    def communicate_run(self, cmd: list[str], interact_cmd: list[str], num_processes: int = 1, tl: int = 1000,
                        ml: int = 128, in_file: SandboxPath | None = None, out_file: SandboxPath | None = None,
                        err_file: SandboxPath | None = None, interact_err_file: SandboxPath | None = None,
                        seccomp_rule: judge.SeccompRule | None = judge.SeccompRule.general,
                        user: SandboxUser = SandboxUser.nobody, interact_user: SandboxUser = SandboxUser.nobody,
                        memory_limit_check_only: bool = False) -> objs.InteractResult:
        """
        Run an interactive (CMS "Communication") judge with ``num_processes`` user processes.

        With one process this is the classic testlib interaction (the interactor talks to the user program through
        its stdin/stdout). With more processes, see :func:`judge.communicate_run`; the results of all user
        processes are merged (total CPU time, total memory, as in CMS).
        """
        if num_processes <= 1:
            return self.interact_run(cmd, interact_cmd, tl, ml, in_file, out_file, err_file, interact_err_file,
                                     seccomp_rule, user, interact_user, memory_limit_check_only)
        res = judge.communicate_run(cmd, interact_cmd, num_processes, tl, ml, in_file, out_file, err_file,
                                    interact_err_file, seccomp_rule, user, interact_user,
                                    interact_tl=tl * num_processes, cwd=str(self.cwd),
                                    memory_limit_check_only=memory_limit_check_only)
        return res.merged()

    def __del__(self):
        """
        Clean up the environment when the object is deleted.

        This method removes the directory created for this environment in the sandbox.
        """
        shutil.rmtree(self.cwd.full)


class Language:
    def __init__(self, name: str, branch: str | None = None):
        """
        Initialize the Language class.

        This method reads the language configuration from a JSON file and sets up
        various attributes such as the branch, source extension, base executable name,
        and seccomp rule.

        Args:
            name (str): The name of the language.
            branch (str | None, optional): The branch of the language configuration. Defaults to None.
        """
        self.name = name
        self.data = tools.read_json(lang_path / f"{name}.json")
        self.branch: str = self.data["default_branch"] if branch is None else branch
        branch_data: dict = self.data["branches"][self.branch]
        self.kwargs: dict[str, str] = {k: v for k, v in branch_data.items() if k != "info"}
        # toolchain details for the about page: the language's "info" overridden by the branch's,
        # values may use the branch parameters (e.g. "{arg}")
        info = {**self.data.get("info", {}), **branch_data.get("info", {})}
        self.info: dict[str, str] = {str(k): _format_safe(str(v), self.kwargs) for k, v in info.items()}
        # command printing the toolchain version, run once at startup (see detect_version)
        self.version_cmd: list[str] | None = None
        if "version_cmd" in self.data:
            self.version_cmd = [_format_safe(s, self.kwargs) for s in self.data["version_cmd"]]
        self.version: str = ""
        self.version_detail: str = ""
        base_name = "base_" + self.name
        if "base_name" in self.data:
            base_name = self.data["base_name"].format(**self.kwargs)
        self.source_ext: str = self.data["source_ext"]
        self.base_exec_name: str = base_name + self.source_ext
        self.base_time: float = 0
        self.base_memory: float = 0
        self.seccomp_rule: judge.SeccompRule
        if "seccomp_rule" in self.data:
            self.seccomp_rule = judge.SeccompRule[self.data["seccomp_rule"]]
        else:
            self.seccomp_rule = judge.SeccompRule.general
        # runtimes reserving lots of virtual memory (Go, Node.js, JVM) cannot run under RLIMIT_AS,
        # for them only the peak RSS is compared against the memory limit
        self.memory_limit_check_only: bool = bool(self.data.get("memory_limit_check_only", False))
        sample_comp_cmd = []
        if self.data["require_compile"]:
            sample_comp_cmd = self.data["compile_cmd"][:]
            for i in range(len(sample_comp_cmd)):
                sample_comp_cmd[i] = sample_comp_cmd[i].format("{src_path}", "{exe_path}", **self.kwargs)
        self.sample_compile_cmd: list[str] = sample_comp_cmd
        sample_exec_cmd = self.data["exec_cmd"][:]
        for i in range(len(sample_exec_cmd)):
            sample_exec_cmd[i] = sample_exec_cmd[i].format("{exe_path}", "{exe_stem}", folder="{exe_dir}",
                                                           **self.kwargs)
        self.sample_exec_cmd: list[str] = sample_exec_cmd

    def compile(self, filename: SandboxPath, env: Environment, runner_filename: SandboxPath | None = None) -> \
            tuple[SandboxPath, str]:
        """
        Compile the source file in the sandbox environment.

        This method compiles the given source file using the specified environment. If a runner file is provided,
        it compiles both the source and runner files. It returns the path to the compiled file and any compilation errors.

        Args:
            filename (SandboxPath): The path to the source file to compile.
            env (Environment): The sandbox environment to use for compilation.
            runner_filename (SandboxPath | None, optional): The path to the runner file. Defaults to None.

        Returns:
            tuple[SandboxPath, str]: A tuple containing the path to the compiled file and any compilation errors.
        """
        if self.data["require_compile"]:
            if runner_filename is not None:
                if not self.supports_runner():
                    return filename, "Runner not supported"
            new_filename = env.path(self.data["exec_name"].format(filename.stem, **self.kwargs))
            other_file = None
            SandboxUser.compile.executable(filename)
            if runner_filename is not None:
                compile_cmd = self.data["compile_runner_cmd"][:]
                if not self.supports_runner():
                    return filename, "Runner not supported"
                new_runner_filename = env.path(self.data["exec_name"].format(runner_filename.stem, **self.kwargs))
                for i in range(len(compile_cmd)):
                    compile_cmd[i] = compile_cmd[i].format(filename, new_filename, runner_filename, new_runner_filename,
                                                           **self.kwargs)
                SandboxUser.compile.executable(runner_filename)
                other_file = new_filename
                new_filename = new_runner_filename
            else:
                compile_cmd = self.data["compile_cmd"][:]
                for i in range(len(compile_cmd)):
                    compile_cmd[i] = compile_cmd[i].format(filename, new_filename, **self.kwargs)
            SandboxUser.compile.writeable(new_filename)
            out = env.call(compile_cmd, user=SandboxUser.compile)
            if judge.is_tle(out):
                logger.warning("Compiling TLE")
                return new_filename, "Compiling TLE"
            if other_file is not None:
                other_file = env.simple_path(other_file)
                env.executable(other_file)
            new_filename = env.simple_path(new_filename)
            env.executable(new_filename)
            if out.stderr and out.return_code != 0:
                logger.warning(out.stderr)
                return new_filename, out.stderr
            return new_filename, ""
        env.executable(filename)
        return filename, ""

    def get_execmd(self, filename: SandboxPath) -> list[str]:
        """
        Get the execution command for the compiled file.

        This method generates the command to execute the compiled file based on the language configuration.

        Args:
            filename (SandboxPath): The path to the compiled file.

        Returns:
            list[str]: The command to execute the compiled file.
        """
        exec_cmd = self.data["exec_cmd"][:]
        for i in range(len(exec_cmd)):
            exec_cmd[i] = exec_cmd[i].format(filename.sandbox, filename.stem, folder=filename.sandbox.parent,
                                             **self.kwargs)
        return exec_cmd

    def supports_runner(self) -> bool:
        """
        Check if the language supports a runner file.

        This method checks if the language configuration includes a command to compile a runner file.

        Returns:
            bool: True if the language supports a runner file, False otherwise.
        """
        return "compile_runner_cmd" in self.data

    def update_base_resource_usage(self, env: Environment):
        """
        Update the base resource usage for the language.

        This method updates the base CPU time and memory usage for the language by running a base executable
        in the sandbox environment.

        Args:
            env (Environment): The sandbox environment to use for running the base executable.
        """
        logger.info(f"Updating base resource usage for {self.branch}")
        source_path = constants.lang_path / self.name / self.base_exec_name
        if not source_path.exists():
            logger.warning(f"Base resource usage for {self.branch} failed: File not found")
            return
        filename = env.send_file(source_path)
        exec_filename, ce_msg = self.compile(filename, env)
        if ce_msg:
            logger.warning(f"Base resource usage for {self.branch} failed: CE")
        exec_cmd = self.get_execmd(exec_filename)
        res = env.run(exec_cmd, seccomp_rule=self.seccomp_rule, memory_limit_check_only=self.memory_limit_check_only)
        if res.result != "AC":
            logger.warning(f"Base resource usage for {self.branch} failed: {res.result}")
        else:
            self.base_time = res.cpu_time * 9 // 10
            self.base_memory = res.memory
            logger.info(f"Base resource usage for {self.branch}: {self.base_time} ms, {self.base_memory} B")

    def set_version_output(self, output: str):
        """Store the output of ``version_cmd``: its first line as the version, the rest (shortened) as detail."""
        lines = [line.rstrip() for line in output.strip().splitlines() if line.strip()]
        self.version = lines[0][:200] if lines else ""
        self.version_detail = "\n".join(lines)[:2000]


def _format_safe(s: str, kwargs: dict) -> str:
    """``s.format(**kwargs)``, or ``s`` unchanged when it has unknown fields or stray braces."""
    try:
        return s.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return s


def detect_versions(env: Environment):
    """
    Run each language's ``version_cmd`` once (branches with the same command share the result).
    A failing command leaves the version empty; the about page then shows only the static info.
    """
    outputs: dict[tuple[str, ...], str] = {}
    for lang in langs.values():
        if not lang.version_cmd:
            continue
        key = tuple(lang.version_cmd)
        if key not in outputs:
            try:
                res = env.call(lang.version_cmd, timeout=10)
                # java -version prints to stderr
                outputs[key] = res.stdout if res.stdout.strip() else res.stderr
                if res.return_code != 0:
                    logger.warning(f"Version command of {lang.branch} exited with {res.return_code}")
            except Exception as e:
                logger.warning(f"Version command of {lang.branch} failed: {e}")
                outputs[key] = ""
        lang.set_version_output(outputs[key])
        if lang.version:
            logger.info(f"Version of {lang.branch}: {lang.version}")


langs: dict[str, Language] = {}

# put her to let langs be initialized when importing executing
for lang_file in lang_path.iterdir():
    if lang_file.suffix != ".json":
        continue
    lang_name = lang_file.stem
    dat = tools.read_json(lang_file)
    keys = dat["branches"].keys()
    for key in keys:
        langs[key] = Language(lang_name, key)


def lang_for_filename(filename: str) -> str:
    """
    The language branch a problem file gets by default, chosen by its extension.

    Only default branches are considered; when several languages share the extension (Python / PyPy)
    ``constants.preferred_lang_order`` decides. Unknown extensions fall back to ``constants.default_lang``.
    """
    ext = Path(filename).suffix.lower()
    candidates = [lang for lang in langs.values()
                  if ext and lang.source_ext.lower() == ext and lang.branch == lang.data["default_branch"]]
    if not candidates:
        return constants.default_lang
    if any(lang.branch == constants.default_lang for lang in candidates):
        return constants.default_lang
    order = constants.preferred_lang_order
    candidates.sort(key=lambda lang: (order.index(lang.name) if lang.name in order else len(order), lang.name))
    return candidates[0].branch


def init():
    try:
        detect_versions(Environment())
    except Exception as e:
        logger.warning(f"Detecting language versions failed: {e}")
    if config.judge.test_langs:
        env = Environment()
        for lang in langs.values():
            lang.update_base_resource_usage(env)
