# 采集集成测试：在临时 SQLite 中替换全部外部服务，验证重复窗口幂等性、
# 采集批次计数、异步补全状态，以及最近 180 天缺失字段的重新入队边界。
from datetime import date, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database import Base
from app.models import IngestionRun, Journal, Paper
from app.services import enrichment as enrichment_service
from app.services import ingestion
from app.services.sources import SourceMetrics


class FakeCrossref:
    # 可预测的 Crossref 替身：每个期刊固定返回同一 DOI，用于制造跨批次重复记录。
    def __init__(self, _settings) -> None:
        # 保留生产客户端暴露的 metrics 接口，使采集统计路径不需要测试特判。
        self.metrics = SourceMetrics()

    def fetch_journal(self, journal, _from_date, to_date):
        # 返回字段形状与归一化后的真实 Crossref 记录一致；发布日期贴合查询上界。
        return [
            {
                "doi": "10.1000/idempotent",
                "title": "Bibliometric science of science",
                "abstract": "A citation network study.",
                "authors": ["Kaiyi Chen"],
                "journal_name": journal["journal"],
                "publication_date": to_date,
                "year": to_date.year,
                "paper_type": "journal-article",
                "canonical_url": "https://doi.org/10.1000/idempotent",
                "pool": journal["pool"],
                "keywords": ["Bibliometrics"],
                "citation_count": 2,
                "primary_source": "crossref",
                "abstract_source": "crossref",
                "source_names": ["crossref"],
                "external_ids": {"crossref": "10.1000/idempotent"},
                "raw_sources": {"crossref": {"DOI": "10.1000/idempotent"}},
            }
        ]

    def close(self):
        # 替身不持有网络资源，但实现统一关闭协议供生产流程无条件调用。
        pass


class FakeEnricher:
    # OpenAlex/Semantic Scholar 共用的无副作用补全替身，隔离测试与外部 API。
    def __init__(self, _settings) -> None:
        self.metrics = SourceMetrics()

    def enrich(self, _records):
        # 本测试只关心队列和状态流转，不改写记录字段。
        pass

    def enrich_missing(self, _records):
        # 缺失字段补全同样保持空操作，以便结果仅由入队策略决定。
        pass

    def close(self):
        pass


class FakeTranslator:
    # 翻译替身避免模型调用；生产服务仍会走完整构造、调用与关闭生命周期。
    def __init__(self, _settings) -> None:
        pass

    def translate_paper(self, _session, _paper):
        # 不写入译文，防止翻译内容掩盖采集幂等性断言。
        pass

    def close(self):
        pass


class FakeMethodTagger:
    # 方法标签替身为每条记录写入稳定的高置信社会网络分析结果。
    def __init__(self, _settings) -> None:
        pass

    def tag_records(self, records):
        # 逐条更新真实服务约定的全部审计字段，覆盖标签、状态、理由、来源与模型。
        for record in records:
            record.update(
                method_tags=["social-network-analysis"],
                method_tag_status="confirmed",
                method_tag_confidence=0.99,
                method_tag_reasons=["Uses a citation network"],
                method_tag_source="test",
                method_tag_model="test-model",
            )

    def close(self):
        pass


def test_same_window_is_idempotent(tmp_path, monkeypatch) -> None:
    # 前置条件：创建独立临时库并仅启用一个期刊；固定数据源每次返回同一 DOI。
    engine = create_engine(f"sqlite:///{tmp_path / 'ingestion.db'}")
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as session:
        session.add(Journal(name="Scientometrics", issn="0138-9130", family="LIS", pool="bibliometrics-evaluation"))
        session.commit()

    monkeypatch.setattr(ingestion, "SessionLocal", factory)
    monkeypatch.setattr(ingestion, "CrossrefClient", FakeCrossref)
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'ingestion.db'}")

    # 动作一：对完全相同的日期窗口连续采集两次，模拟定时任务重复执行。
    ingestion.run_ingestion(date(2026, 8, 1), date(2026, 8, 2), settings)
    ingestion.run_ingestion(date(2026, 8, 1), date(2026, 8, 2), settings)

    # 动作二：把补全阶段的网络、翻译与方法判定服务全部换成确定性替身，再消费队列。
    monkeypatch.setattr(enrichment_service, "SessionLocal", factory)
    monkeypatch.setattr(enrichment_service, "OpenAlexClient", FakeEnricher)
    monkeypatch.setattr(enrichment_service, "SemanticScholarClient", FakeEnricher)
    monkeypatch.setattr(enrichment_service, "TranslationService", FakeTranslator)
    monkeypatch.setattr(enrichment_service, "NetworkMethodTagger", FakeMethodTagger)
    enrichment_service.run_enrichment_batch(settings)

    with factory() as session:
        # 预期：数据库只有一篇论文；首批新增 1，第二批新增 0、重复 1，且不重复入队。
        assert len(session.scalars(select(Paper)).all()) == 1
        runs = session.scalars(select(IngestionRun).order_by(IngestionRun.started_at)).all()
        assert runs[0].inserted == 1
        assert runs[1].inserted == 0
        assert runs[1].duplicates == 1
        assert runs[1].requeued_for_enrichment == 0
        # 预期：唯一论文被补全批次标记方法标签，并最终进入 complete 状态。
        paper = session.scalar(select(Paper))
        assert paper.method_tags == ["social-network-analysis"]
        assert paper.enrichment_status == "complete"


def test_requeue_recent_incomplete_enrichment(tmp_path) -> None:
    # 前置条件：以固定 as_of 日期建立临时库，精确控制 180 天窗口的包含边界。
    engine = create_engine(f"sqlite:///{tmp_path / 'requeue.db'}")
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    as_of = date(2026, 8, 2)

    def make_paper(
        fingerprint: str,
        *,
        published: date,
        tier: str = "core",
        abstract: str = "English abstract",
        title_zh: str = "中文标题",
        abstract_zh: str = "中文摘要",
        status: str = "complete",
    ) -> Paper:
        # 工厂只暴露本测试关心的缺失字段、等级和状态，其他字段保持合法最小值。
        return Paper(
            fingerprint=fingerprint,
            title=f"Paper {fingerprint}",
            journal_name="Scientometrics",
            publication_date=published,
            year=published.year,
            tier=tier,
            abstract=abstract,
            title_zh=title_zh,
            abstract_zh=abstract_zh,
            enrichment_status=status,
        )

    with factory() as session:
        # 样本覆盖：窗口边界缺摘要、缺标题译文、缺摘要译文、other 免翻译、
        # 超出窗口、已经 pending，以及字段完整这七类互斥场景。
        session.add_all(
            [
                make_paper("missing-abstract", published=as_of - timedelta(days=180), abstract=""),
                make_paper("missing-title-zh", published=as_of, title_zh=""),
                make_paper("missing-abstract-zh", published=as_of, abstract_zh=""),
                make_paper("other-no-translation", published=as_of, tier="other", title_zh="", abstract_zh=""),
                make_paper("too-old", published=as_of - timedelta(days=181), abstract=""),
                make_paper("already-pending", published=as_of, abstract="", status="pending"),
                make_paper("complete", published=as_of),
            ]
        )
        session.commit()

        # 动作：执行每日采集末尾使用的“近期未完整补全重新入队”逻辑。
        count = ingestion.requeue_incomplete_recent_papers(session, as_of, 180)
        session.commit()

        # 预期：仅三条近期 core 缺失记录从 complete 变为 pending；180 天当天计入窗口。
        assert count == 3
        statuses = {
            paper.fingerprint: paper.enrichment_status
            for paper in session.scalars(select(Paper)).all()
        }
        assert statuses["missing-abstract"] == "pending"
        assert statuses["missing-title-zh"] == "pending"
        assert statuses["missing-abstract-zh"] == "pending"
        # 预期：other 无译文不视为缺失，181 天旧记录不追补，已有 pending 不重复计数。
        assert statuses["other-no-translation"] == "complete"
        assert statuses["too-old"] == "complete"
        assert statuses["already-pending"] == "pending"
        assert statuses["complete"] == "complete"
