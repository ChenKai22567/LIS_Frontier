"""集中定义后端运行参数，并把环境变量转换为经过约束校验的配置对象。

配置只描述“系统允许怎样运行”，不在这里执行网络请求或创建数据库连接。这样 API、
采集 Worker 与补全 Worker 能共享完全相同的参数解释，避免不同进程各自读取环境变量后
产生边界不一致的问题。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# 使用模块文件反推后端根目录，而不是依赖进程当前工作目录；systemd、测试和本地命令
# 可能从不同目录启动，若使用相对路径会出现“同一份配置在不同入口下读取不同文件”。
BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """LIS Frontier 的强类型运行配置。

    字段默认值保证开发环境可启动；生产环境中的密钥、邮箱和数据库地址由 ``.env`` 或
    系统环境变量覆盖。数值型参数在入口处限制范围，可让错误配置在启动阶段失败，而不是
    在长时间采集后才表现为限流、内存占用或任务饿死。
    """

    # 同时兼容仓库根目录与 backend 目录中的 .env，前者适合整站部署，后者方便仅运行
    # Python 后端。环境变量仍具有更高优先级，便于服务器在不修改文件的情况下覆盖配置。
    model_config = SettingsConfigDict(
        env_file=(BACKEND_ROOT.parent / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 基础运行参数决定数据库位置、日志可见度和开发专用功能是否开启。
    app_env: str = "development"
    app_timezone: str = "Asia/Shanghai"
    database_url: str = "sqlite:///./lis_frontier.db"
    log_level: str = "INFO"
    public_site_url: str = "http://localhost:3000"

    # 外部服务凭据仅保存于 Settings 实例；日志模块会把这些值注册为脱敏目标。
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_starttls: bool = True
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    mail_daily_limit: int = Field(default=100, ge=1)
    auth_code_secret: str = ""

    crossref_mailto: str = ""
    openalex_api_key: str = ""
    semantic_scholar_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = ""

    # 采集与补全的所有批量参数都设置上下限，既防止误配造成无界请求，也保留按服务器
    # 性能调优的空间。重叠窗口用于容纳上游元数据迟到或修订，并依赖入库去重保证幂等。
    initial_backfill_days: int = Field(default=730, ge=1, le=3650)
    ingestion_overlap_days: int = Field(default=14, ge=1, le=90)
    max_results_per_journal: int = Field(default=1000, ge=1, le=10000)
    crossref_page_size: int = Field(default=100, ge=20, le=1000)
    request_timeout_seconds: float = Field(default=30.0, ge=3, le=120)
    request_max_attempts: int = Field(default=4, ge=1, le=8)
    method_tag_min_confidence: float = Field(default=0.85, ge=0.5, le=1.0)
    method_tag_batch_size: int = Field(default=10, ge=1, le=25)
    enrichment_batch_size: int = Field(default=100, ge=10, le=500)
    enrichment_idle_seconds: int = Field(default=300, ge=10, le=3600)
    enrichment_requeue_days: int = Field(default=180, ge=1, le=730)
    # 周报上下文需要把本期全部相关文献一次性交给用户侧 AI。安全上限不是静默截断器：
    # 超过阈值时接口会返回明确错误，防止在响应过大时悄悄遗漏论文并生成失真的周报。
    briefing_max_papers: int = Field(default=500, ge=10, le=2000)
    auto_backfill_on_empty: bool = True
    run_scheduled_ingestion: bool = True

    # 业务规则放在可版本管理的 JSON 中而非写死在代码里，便于审阅期刊池、分类词表与
    # 专业术语的变化，同时让代码只负责稳定的规则执行机制。
    journals_path: Path = BACKEND_ROOT / "app" / "config" / "journals.json"
    profile_path: Path = BACKEND_ROOT / "app" / "config" / "profile.json"
    glossary_path: Path = BACKEND_ROOT / "app" / "config" / "glossary.json"
    network_methods_path: Path = BACKEND_ROOT / "app" / "config" / "network_methods.json"
    # 完整生成规则由只读接口按需返回；标准调用语和 Skill README 只保留一行入口。
    briefing_prompt_path: Path = BACKEND_ROOT / "app" / "config" / "briefing_prompt.md"
    paper_briefing_prompt_path: Path = (
        BACKEND_ROOT / "app" / "config" / "paper_briefing_prompt.md"
    )


@lru_cache
def get_settings() -> Settings:
    """返回进程内唯一的配置快照，避免重复解析环境文件并保持组件参数一致。"""

    return Settings()
