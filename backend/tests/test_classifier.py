from app.services.classifier import classify

PROFILE = {
    "core": ["bibliometric", "science of science"],
    "proxy": ["citation network", "topic modeling"],
    "eco": ["science policy", "open science", "peer review"],
}


def test_core_classification_records_reasons() -> None:
    result = classify(
        "A bibliometric science of science study",
        "Citation network evidence",
        "bibliometrics-evaluation",
        PROFILE,
    )
    assert result.tier == "core"
    assert "core:bibliometric" in result.reasons


def test_strict_pool_rejects_single_weak_signal() -> None:
    result = classify("Open science practices", "", "comprehensive-high-impact", PROFILE)
    assert result.tier == "other"
