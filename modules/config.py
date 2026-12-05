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

from copy import deepcopy
from dataclasses import fields, field
from pathlib import Path
from typing import TypeVar, Type

import yaml
from loguru import logger

from .objs import as_dict, DataMeta, my_dataclass

T = TypeVar('T')


class ConfigError(Exception):
    pass


config_file = Path("data/config.yaml").absolute()

if config_file.is_file():
    with config_file.open() as f:
        config_data = yaml.load(f, yaml.loader.SafeLoader)
else:
    config_data = {}

logger.info("config=" + str(config_data))


def save_config():
    with config_file.open("w") as file:
        yaml.dump(as_dict(config), file)


def ConfigProperty(name: str, _type: Type[T], _default_val: T, _type_info: str = None):
    if _type_info is None:
        _type_info = _type.__name__

    def factory():
        return _type(deepcopy(_default_val))

    return field(default_factory=factory, metadata={"name": name, "type": _type, "type_info": _type_info})


def ConfigCategory(name: str, _type: Type[T]):
    def factory():
        return _type()

    return field(default_factory=factory, metadata={"name": name, "type": _type})


@my_dataclass
class SmtpConfig(metaclass=DataMeta):
    """
    Configuration class for SMTP settings.

    Attributes:
        host (str): The SMTP server address.
        port (int): The port number for the SMTP server.
        user (str): The username for the SMTP server.
        password (str): The password for the SMTP server.
        enabled (bool): Whether the SMTP is enabled.
        limit (str): The rate limit for verification codes.
    """
    host: str = ConfigProperty("SMTP伺服器", str, "smtp.gmail.com")
    port: int = ConfigProperty("SMTP伺服器連接埠", int, 587)
    user: str = ConfigProperty("SMTP使用者名稱(email)", str, "user@gmail.com")
    password: str = ConfigProperty("SMTP使用者密碼", str, "password")
    enabled: bool = ConfigProperty("SMTP是否啟用", bool, False)
    limit: str = ConfigProperty("驗證碼頻率限制", str, "1 per 20 second", "limit")


@my_dataclass
class ServerConfig(metaclass=DataMeta):
    """
    Configuration class for server settings.

    Attributes:
        port (int): The port number for the server.
        workers (int): The number of WSGI workers.
        threads (int): The number of threads per worker (gthread); long requests such as SSE hold one each.
        timeout (int): The WSGI timeout duration.
        limits (list[str]): The list of request rate limits.
        file_limit (str): The rate limit for file downloads.
        login_limit (str): The rate limit for password logins, per IP.
        max_request_size (int): The largest request body accepted, in MB.
        max_unzipped_size (int): The largest total uncompressed size of an uploaded zip, in MB.
    """
    port: int = ConfigProperty("此伺服器的連接埠", int, 8080)
    workers: int = ConfigProperty("WSGI並行數量", int, 4)
    threads: int = ConfigProperty("每個WSGI行程的執行緒數量", int, 16)
    timeout: int = ConfigProperty("WSGI超時時間", int, 120)
    limits: list[str] = ConfigProperty("請求頻率限制列表", list, ("30 per 30 second", "3 per 1 second"), "limits")
    file_limit: str = ConfigProperty("檔案下載頻率限制", str, "30 per 5 second", "limit")
    admin_fast: bool = ConfigProperty("管理員可無視請求頻率限制", bool, False)
    login_limit: str = ConfigProperty("登入頻率限制", str, "10 per minute", "limit")
    max_request_size: int = ConfigProperty("單次請求大小上限(MB，重啟後生效)", int, 512)
    max_unzipped_size: int = ConfigProperty("上傳zip解壓後大小上限(MB)", int, 2048)
    server_name: str = ConfigProperty("伺服器名稱", str, "OrangeJudge")


@my_dataclass
class JudgeConfig(metaclass=DataMeta):
    """
    Configuration class for judge system settings.

    Attributes:
        workers (int): The number of concurrent workers.
        period (int): The scan period for the judge system.
        limit (str): The submission rate limit.
        pending_limit (int): The limit for pending submissions.
        file_size (int): The file size limit in KB.
        save_period (int): The save period for the judge system.
        test_langs (bool): Whether to check language environments.
    """
    workers: int = ConfigProperty("評測系統並行數量", int, 1)
    period: int = ConfigProperty("評測系統掃描週期(s)", int, 3)
    limit: str = ConfigProperty("提交頻率限制", str, "1 per 10 second", "limit")
    pending_limit: int = ConfigProperty("等待中提交數量限制", int, 1)
    file_size: int = ConfigProperty("檔案大小限制(KB)", int, 100)
    save_period: int = ConfigProperty("評測系統儲存週期(每完成幾筆測資更新狀態)", int, 3)
    test_langs: bool = ConfigProperty("是否檢查各語言環境", bool, True)


@my_dataclass
class DebugConfig(metaclass=DataMeta):
    """
    Configuration class for debug settings.

    Attributes:
        disable_csrf (bool): Whether to disable CSRF protection.
        single_secret (bool): Whether to use a fixed SECRET_KEY.
    """
    disable_csrf: bool = ConfigProperty("關閉CSRF保護", bool, True)
    single_secret: bool = ConfigProperty("使用固定的SECRET_KEY", bool, False)


@my_dataclass
class AccountConfig(metaclass=DataMeta):
    """
    Configuration class for account settings.

    Attributes:
        signup (bool): Whether to allow user registration.
    """
    signup: bool = ConfigProperty("是否開放註冊", bool, True)


@my_dataclass
class Config(metaclass=DataMeta):
    """
    Configuration class that aggregates all configuration categories.

    Attributes:
        smtp (SmtpConfig): The SMTP configuration settings.
        server (ServerConfig): The server configuration settings.
        judge (JudgeConfig): The judge system configuration settings.
        debug (DebugConfig): The debug configuration settings.
        account (AccountConfig): The account system configuration settings.
    """
    smtp: SmtpConfig = ConfigCategory("SMTP設定", SmtpConfig)
    server: ServerConfig = ConfigCategory("伺服器設定", ServerConfig)
    judge: JudgeConfig = ConfigCategory("評測系統設定", JudgeConfig)
    debug: DebugConfig = ConfigCategory("除錯設定", DebugConfig)
    account: AccountConfig = ConfigCategory("帳號系統設定", AccountConfig)


config = Config(**config_data)
smtp = config.smtp
server = config.server
judge = config.judge
debug = config.debug
account = config.account
save_config()


def init():
    pass


# types: bool, int, limit, limits, str


def get_fields():
    categories = fields(config)
    ret = []
    with config_file.open() as f:
        _config_data = yaml.load(f, yaml.loader.SafeLoader)
    _config = Config(**_config_data)
    for category in categories:
        cat_val = getattr(_config, category.name)
        slots = []
        for slot in fields(category.type):
            slot_info = {
                "name": slot.name,
                "title": slot.metadata["name"],
                "type": slot.metadata["type_info"],
                "value": getattr(cat_val, slot.name),
            }
            slots.append(slot_info)
        cur = {
            "name": category.name,
            "title": category.metadata["name"],
            "slots": slots
        }
        ret.append(cur)
    return ret
