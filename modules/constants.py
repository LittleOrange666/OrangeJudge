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
import re
from pathlib import Path
from re import Pattern

from .objs import TaskResult

signal_names = {'1': 'SIGHUP', '2': 'SIGINT', '3': 'SIGQUIT', '4': 'SIGILL', '5': 'SIGTRAP', '6': 'SIGABRT',
                '7': 'SIGBUS', '8': 'SIGFPE', '9': 'SIGKILL', '10': 'SIGUSR1', '11': 'SIGSEGV', '12': 'SIGUSR2',
                '13': 'SIGPIPE', '14': 'SIGALRM', '15': 'SIGTERM', '16': 'SIGSTKFLT', '17': 'SIGCHLD', '18': 'SIGCONT',
                '19': 'SIGSTOP', '20': 'SIGTSTP', '21': 'SIGTTIN', '22': 'SIGTTOU', '23': 'SIGURG', '24': 'SIGXCPU',
                '25': 'SIGXFSZ', '26': 'SIGVTALRM', '27': 'SIGPROF', '28': 'SIGWINCH', '29': 'SIGIO', '30': 'SIGPWR',
                '31': 'SIGSYS'}

exit_codes: dict[str, str] = {
    "1": "您的程式被監控系統中斷，可能是程式無法正常結束所導致",
    "127": "無法分配記憶體",
    "132": "執行了非法的指令",
    "134": "系統呼叫了 abort 函式！",
    "135": "嘗試定址不相符的記憶體位址。",
    "136": "溢位或者除以0的錯誤!!",
    "137": "產生立即終止訊號!!",
    "139": "記憶體區段錯誤！",
    "143": "產生程式中斷訊號！"
}

checker_exit_codes: dict[int, TaskResult] = {
    0: TaskResult.OK,
    1: TaskResult.WA,
    2: TaskResult.PE,
    3: TaskResult.FAIL,
    4: TaskResult.DIRT,
    7: TaskResult.POINTS
}

can_filter_results: list[tuple[str, str]] = [
    ("OK", "通過"),
    ("WA", "錯誤答案"),
    ("PE", "格式錯誤"),
    ("TLE", "超時"),
    ("MLE", "記憶體超限"),
    ("RE", "執行期間錯誤"),
    ("CE", "編譯錯誤"),
    ("FAIL", "評測失敗"),
    ("PARTIAL", "部分正確"),
    ("PENDING", "等待中"),
    ("JE", "系統錯誤"),
    ("RF", "評測被拒絕")
]

email_reg: Pattern = re.compile("^[\\w\\-.]+@([\\w\\-]+\\.)+[\\w-]{2,4}$")

user_id_reg: Pattern = re.compile("^[A-Za-z0-9_]{2,80}$")

problem_id_reg: Pattern = re.compile("^[A-Za-z0-9_]{1,20}$")

# input length limits (the string columns in datas.py bound most of them)
password_min_length: int = 6
password_max_length: int = 128
email_max_length: int = 120
display_name_max_length: int = 120
name_max_length: int = 120  # problem and contest names
filename_max_length: int = 100  # files a problem setter names or uploads
problem_set_description_max_length: int = 5000
problem_set_max_problems: int = 500

email_subject: str = "OrangeJudge verification code ({0})"

email_content: str = """Your verification code is: {0}
This verification code is valid within 10 minutes"""

page_size: int = 12

max_page_size: int = 30

polygon_type: dict[str, str] = {"cpp.msys2-mingw64-9-g++17": "C++17", "cpp.g++17": "C++17", "python.3": "Python3"}

polygon_statment: dict[str, str] = {"statement_main": "statement-sections/english/legend.tex",
                                    "statement_input": "statement-sections/english/input.tex",
                                    "statement_output": "statement-sections/english/output.tex",
                                    "statement_interaction": "statement-sections/english/interaction.tex",
                                    "statement_scoring": "statement-sections/english/scoring.tex"}

latex_begin = """\\documentclass[]{article}
\\usepackage{hyperref}
\\usepackage{graphicx}
\\begin{document}
"""
latex_end = "\n\\end{document}"

danger_html_tags = ("script", "style")

source_file_name = "Main"

runner_source_file_name = "Runner"
# CMS style OutputOnly task type
output_only_language = "output_only"
output_only_source = "outputs.txt"
output_only_input_name = "input_{}.txt"
output_only_output_name = "output_{}.txt"
output_only_max_size = 64 * 1024 * 1024  # total uncompressed size of one submission (bytes)
max_interact_num = 64

data_path = Path("data").absolute()

problem_path = data_path / "problems"

preparing_problem_path = data_path / "preparing_problems"

tmp_path = Path("tmp").absolute()

contest_path = data_path / "contests"

lang_path = Path("langs").absolute()

submission_path = data_path / "submissions"

log_path = data_path / "logs"

testlib = Path("testlib/testlib.h").absolute()

sandbox_path = Path("sandbox").absolute()

judger_url = os.environ.get("JUDGER_URL", "http://localhost:9132")

judge_path = Path("judge").absolute()

default_lang = "C++17"

# languages (json names in langs/) preferred, in this order, when several share a source extension (e.g. .py)
preferred_lang_order = ("cpp", "c", "python", "java")

error_filename = "stderr.txt"


def init():
    problem_path.mkdir(exist_ok=True, parents=True)
    preparing_problem_path.mkdir(exist_ok=True, parents=True)
    tmp_path.mkdir(exist_ok=True, parents=True)
    contest_path.mkdir(exist_ok=True, parents=True)
    log_path.mkdir(exist_ok=True, parents=True)
