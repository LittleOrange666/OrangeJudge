# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

OrangeJudge 是自製的 competitive programming 平台（Flask 後端）。完整文件在同層的 wiki repo `../OrangeJudge.wiki/`（Architecture、Backend-Code-Structure、Judging-Pipeline、Data-Model、API、Development-Guide 等），改功能前先讀對應頁面；README 只有一行指向 wiki。

## 相關 repo（同層資料夾）

- `../OrangeJudgeJudger`：`judge_server` 映像的原始碼（HTTP 沙盒評測服務，image `littleorange666/judge_server`）
- `C:\Users\User\Rick\apps\orange-judge-frontend`：Vue 前端，唯一的網頁介面（後端沒有內建網頁；新增或改功能時，API 與前端頁面要一起做）
- `../OrangeJudgeLangs`：安裝額外語言到 `langs/` 的腳本
- `../OrangeJudgeDeployNew`：一鍵安裝／更新腳本（使用者端的 `docker-compose.yml`）

## 開發指令

後端只能在 Linux 跑（`main.py` 遇到非 Linux 會直接 raise）；這台是 Windows，要經由 WSL。`testlib` 是 git submodule（`git submodule update --init`）。

```bash
pip3 install -r tools/requirements.txt
mkdir -p sandbox && docker-compose -f docker-compose-nobackend.yml up -d   # judge_server + MariaDB(3307)
MYSQL_DB=orangejudge MYSQL_USER=orangejudgeuser MYSQL_PASSWORD=orangejudgepassword MYSQL_HOST=localhost:3307 python3 main.py
```

- 不設 MySQL／Postgres 環境變數時會用 SQLite（`data/data.sqlite`）。Redis 不在時 `main.py` 會自己 `redis-server`。
- `tools/server_runner.py`（Windows 用 `server_runner.bat` 經 WSL + sudo）：重啟 nobackend compose、殺掉佔 8080 的行程、跑 `main.py` 並提供 kill/restart 選單。
- `docker-compose-nobackend.yml` 把本機 `./sandbox` 掛進 judge_server，後端也用 `./sandbox`，路徑才對得上。
- 開發時可在 `data/config.yaml` 設 `debug.single_secret: true`（重啟不用重新登入）。
- 前端：`.claude/launch.json` 的 `frontend-dev`（`npm run serve`，port 8090）；其 devServer 把 `/api` 代理到 `localhost:8781`，所以後端要把 `data/config.yaml` 的 `server.port` 設成 8781。
- DB migration（Flask-Migrate，檔案在 `migrations/versions/`）：`export FLASK_APP=main:app; flask db migrate -m "..."; flask db upgrade`。正式部署啟動時 `datas.upgrade_schema()` 會自動升級（沒有 `alembic_version` 的舊 DB 先 stamp 成 `LEGACY_BASELINE_REVISION`），所以 migration 要能在 SQLite 與 MariaDB 上執行；設定 `ORANGEJUDGE_TEST_MYSQL_URL` 時，`tests/test_datas.py` 的升級測試也會在 MariaDB 上跑。
- 單元測試（pytest，只能在 Linux／WSL 跑）：`tools/run_tests.sh`，參數會轉給 pytest，例如 `tools/run_tests.sh tests/test_scoring.py -k dependency`。在 Windows 上用 `wsl.exe -d Ubuntu -- bash /mnt/c/.../OrangeJudge/tools/run_tests.sh`。venv 預設在 WSL 的 `~/.venvs/orangejudge`（缺套件時自動安裝 `tools/requirements-dev.txt`），不要放進 OneDrive 上的 repo。沒有 linter。
- `tests/conftest.py` 在 session 開始時切到暫存工作目錄（modules 在 import 時就會讀寫 `data/`、`langs/`、`testlib/`），把 Redis 換成 fakeredis、把 SMTP（`login.py` import 時就會連線）換成 stub，所以不需要 Redis、judge_server 或網路。API 測試用 `app`、`users`（root／admin／maker／maker2／user，各有 API key）、`api`（帶 `api-key` header 的 test client）這幾個 fixture，共用一個 SQLite DB，名稱要用 `unique` fixture 避免衝突。rate limiter 在測試中是關閉的。
- 比賽時間相關的測試用 `test_contest_access.py` 的 `clock` fixture 凍結 `datas.datetime.now()`。
- 已知但未修的問題以 `xfail(strict=True)` 標記，修好後要拿掉 xfail。
- 端對端測試（`tests/e2e/`，一般執行時會略過）：`tools/run_e2e.sh`（需要 docker，約 20 秒），只跑 E2E 用 `tools/run_e2e.sh tests/e2e`。它啟動 `docker-compose-e2e.yml`（compose 專案 `orangejudge-e2e`，不對外開 port，跑完會 `down -v`），裡面有一個全新的 judge_server，以及一個以 root 執行 pytest 的測試容器，兩者共用 sandbox volume。後端必須以 root 執行，因為沙盒靠 chown／chmod 隔離，所以 E2E 不能直接在 WSL 用一般使用者跑。測試映像以 `orange_judge` 映像為底（`tests/e2e/Dockerfile` 的 `BASE_IMAGE`），只提供依賴套件，程式碼以唯讀方式掛進容器；`requirements.txt` 有改時要換成新的底層映像。judge_server 的版本用 `JUDGE_SERVER_VERSION` 指定，預設值要和 `docker-compose.yml` 保持一致。
- E2E 的題目透過 API 建立（`make_problem`），建立版本由真的 background action runner 執行（在測試程序裡用執行緒跑）；提交用 `judge_code`（output-only 用 `judge_outputs`）送出後，同步呼叫 `tasks.runner` 評測。`make_problem` 的 `files` 上傳私有檔（checker、interactor、runner…），`setup` 依序送出 `/problem/<pid>/manage` 底下的設定請求。已涵蓋 special checker、codechecker、runner、library、subtask、output-only、互動題（單程序與 communication）。
- 其他語言（`tests/e2e/test_languages.py`，沒有安裝時略過）：先用 `tools/setup_e2e_langs.sh` 以 `../OrangeJudgeLangs` 把每個語言的最新版裝到 `~/.cache/orangejudge-e2e/langs`（約 3GB，放在 OneDrive 外；Python／Rust 在 builder 容器內以 root 建置，刪除要透過容器），再用 `E2E_LANGS_DIR=~/.cache/orangejudge-e2e/langs tools/run_e2e.sh` 跑；judge_server 與測試容器都會掛這個資料夾到 `/langs`。
- judge_server 的 cpu_time 只算 user time（不含 system time），測 CPU 時間的程式要用不經過系統呼叫的忙迴圈（例如輪詢 `CLOCK_MONOTONIC`），不要用 `clock()`。
- 計分和 verdict 規則放在 `modules/scoring.py`（純函式，`tasks.run_problem` 呼叫它），改計分時一併改 `tests/test_scoring.py`。

## 發佈

- Commit 訊息慣例：`v<x.y.z> <說明>`。
- `./build_release.ps1 <version>`：建置並推送 `littleorange666/orange_judge:<version>` 與 `latest`（會 push 到 Docker Hub，要先問）。
- 版本更新時同步改 `docker-compose.yml` 的 image tag 與 `ORANGEJUDGE_VERSION`（judge_server 的 tag 也一起）。

## 架構

**程序結構**：`main.py` 依序呼叫各 module 的 `init()`（`judge.init()` 與 judge_server 交換 token；需要 DB 的 init 包在 `app.app_context()` 內），然後用 gunicorn 跑 `server.app`。`modules/server.py` 建立 Flask app、Redis session、flask-limiter 與錯誤處理（一律回 JSON `{status, error_code, description}`）；500 錯誤會把 traceback 寫到 `data/logs/<uid>.log` 並回傳 `log_uid`。

**只有 API**：舊的 Jinja 網頁（`routers/*.py`、`templates/`、`static/`）已移除，所有路由都在 `modules/routers/api/*`（flask-restx 的 `/api` blueprint，Swagger 在 `/api/api-docs`），`/api` 以外只剩 `GET /` 健康檢查（舊安裝的 compose healthcheck 會打它，不要拿掉）。路由裡只放參數與權限檢查，邏輯放 `modules/*.py`（例如管理功能在 `modules/admin.py`）。題敘中的檔案連結是 `/api/problem/<pid>/file/<name>`（`createhtml.py`），舊題敘的 `/problem_file/...` 由前端 `sanitizeStatement` 改寫。API 寫法：`request_parser(Form/Args/File)` 定義參數、`get_api_user(args, required=Permission.x)` 檢查權限、`@marshal_with(ns, model)` + `api_response({...})` 回傳、錯誤用 `server.custom_abort(code, msg)`。

**資料存放分兩層**：
- `modules/datas.py`：SQLAlchemy 模型（User、Submission、Problem、Contest、Period、Announcement），結構化細節放在 JSON 欄位。
- `modules/objs.py`：JSON 欄位對應的 dataclass（`ProblemInfo`、`ContestData`、`SubmissionData`…）。在 dataclass 加有預設值的欄位，舊資料讀取時自動補預設值，**不需要 migration**；只有改 DB 欄位才需要 migration。
- 檔案在 `data/`：`problems/<pid>`（已發佈版本）、`preparing_problems/<pid>`（出題中的工作區）、`contests/`、`submissions/`、`logs/`；系統設定在 `data/config.yaml`（`modules/config.py`，用 `ConfigProperty` 宣告，管理頁自動產生表單）。
- 非 request context（背景執行緒）存取 DB 一律包在 `with datas.SessionContext():`；`datas.add()`/`delete()` 只能在其中使用，巢狀共用同一個 session。

**評測流程**（`judge.py` → `executing.py` → `tasks.py`）：
- `judge.py` 是 judge_server 的 HTTP client（`/call`、`/judge`、`/interact_judge`、`/communicate_judge`），由 `JUDGER_URL` 指定。`chmod/chgrp/chown` 透過 `lazy_call()` 放進 ContextVar 佇列，跟下一次請求一起送出，所以每個評測執行緒開頭要重設佇列。
- `SandboxPath` 區分 `.full`（後端看到的路徑）、`.sandbox`（judge_server 內的 `/sandbox/...`）、`.inner`。`executing.Environment` 是一次評測的隨機沙盒資料夾，被回收時刪除；不同步驟用不同 Linux 使用者（root / judge 1500 / compile 1600 / running 1700）並以權限隔離測資與答案。
- `executing.Language` 讀 `langs/<name>.json`（compile/exec 指令、branches、`seccomp_rule`）；新增語言只需 json + judge_server 內有編譯器。
- `tasks.queue_receiver()` 是 daemon 執行緒，輪詢 DB 中 `completed=False, running=False` 的提交，交給 `ThreadPoolExecutor`；`tasks.run_problem()` 負責編譯、跑測資、checker（testlib 退出碼對應見 `constants.checker_exit_codes`）、subtask 計分。`tasks.rejudge()` 重新排隊。

**出題與比賽的 action 模式**：
- `modules/problemsetting.py`：出題操作是 `@actions.bind` 註冊的函式 `(form, dat: Problem) -> str`（函式名即 action 名，回傳前端要重整的分頁），修改 `dat` 後自動存回；長時間佔用題目的加 `@make_important`。需要背景跑的工作（產生測資、建立版本、Polygon 匯入）用 `@background_actions.bind` + `add_background_action(...)`，以 `log()`/`end()` 回報。API 端在 `routers/api/actions.py` 用 `do_action(pid, "name", parser)` 暴露。
- `modules/contests.py` 同樣模式：`@actions.bind` 的 `(form, cdat, dat: ContestData) -> str`，API 在 `routers/api/contest_actions.py`；`contest_worker()` 處理賽後 system test 等背景工作。
- `modules/locks.py`：檔案路徑層級的 `Locker` 與跨行程 `Counter`（gunicorn 有多個 worker）。

## 已知問題

`dev_note.md` 與 wiki Development-Guide 末段列出已知問題（缺 DoS 防護與輸入長度限制等），改到相關區域時留意。
