"""补全 Worker 的命令行入口，持续消费待补全文献而不阻塞采集进程。"""

from __future__ import annotations

import argparse
import logging
import time

from app.config import get_settings
from app.logging_config import configure_logging
from app.services.enrichment import run_enrichment_batch

logger = logging.getLogger(__name__)


def main() -> None:
    """按运行模式循环执行有上限的补全批次。"""

    parser = argparse.ArgumentParser(description="Enrich LIS Frontier papers")
    # --once 方便定时任务和测试只处理一个批次；--drain 用于迁移后清空积压并自动退出。
    parser.add_argument("--once", action="store_true", help="Process one bounded batch")
    parser.add_argument("--drain", action="store_true", help="Exit after the current backlog is complete")
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings)

    # 单批次内部有数据库锁，循环本身只负责调度；即使误启动多个进程，也不会重复补全。
    while True:
        try:
            processed = run_enrichment_batch(settings)
        except Exception as exc:
            # 长驻 Worker 不因单次上游故障退出；日志只记录异常类型，避免第三方响应或请求
            # URL 中的凭据被异常字符串带入日志。
            logger.error("Enrichment batch failed error=%s", type(exc).__name__)
            processed = 0
        if args.once or (args.drain and processed == 0):
            return
        # 有积压时短暂让出 CPU 后继续；队列为空则长休眠，避免对数据库进行高频空轮询。
        time.sleep(1 if processed else settings.enrichment_idle_seconds)


if __name__ == "__main__":
    main()
