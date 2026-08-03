# 分类器测试：用最小关键词配置验证等级决策与可解释理由。
# 共同约束是分类结果不仅要给出 tier，还必须保留触发该等级的具体规则证据。
from app.services.classifier import classify

# 测试配置刻意让三个等级的词表互不重叠，便于精确定位优先级与弱信号门槛。
PROFILE = {
    "core": ["bibliometric", "science of science"],
    "proxy": ["citation network", "topic modeling"],
    "eco": ["science policy", "open science", "peer review"],
}


def test_core_classification_records_reasons() -> None:
    # 前置条件：标题同时命中 core 词，摘要另含 proxy 词，期刊池为文献计量与评价。
    # 动作：将标题、摘要、期刊池和规则配置交给分类器统一判断。
    result = classify(
        "A bibliometric science of science study",
        "Citation network evidence",
        "bibliometrics-evaluation",
        PROFILE,
    )
    # 预期：core 信号优先胜出，且 reasons 精确记录命中的 bibliometric 规则。
    assert result.tier == "core"
    assert "core:bibliometric" in result.reasons


def test_strict_pool_rejects_single_weak_signal() -> None:
    # 前置条件：严格期刊池中的记录只有一个 eco 弱信号，缺少摘要与交叉佐证。
    # 动作：执行与真实采集相同的分类入口。
    result = classify("Open science practices", "", "comprehensive-high-impact", PROFILE)
    # 预期：单一弱信号不足以升级相关性，记录保持 other，避免扩大误报范围。
    assert result.tier == "other"
