from __future__ import annotations

import json

import httpx

from app.config import Settings
from app.services.method_tagging import NetworkMethodTagger


def test_deepseek_confirms_only_high_confidence_network_methods(tmp_path) -> None:
    rules = tmp_path / "network_methods.json"
    rules.write_text(
        json.dumps(
            {
                "candidate_terms": ["network"],
                "tags": {
                    "social-network-analysis": ["social network analysis"],
                    "complex-network-analysis": ["complex network"],
                },
            }
        ),
        encoding="utf-8",
    )
    requested = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal requested
        requested += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "results": [
                                        {
                                            "id": "0",
                                            "tags": ["social-network-analysis"],
                                            "confidence": 0.97,
                                            "reasons": ["Analyzes ties among authors"],
                                        },
                                        {
                                            "id": "1",
                                            "tags": ["complex-network-analysis"],
                                            "confidence": 0.62,
                                            "reasons": ["Ambiguous network mention"],
                                        },
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    settings = Settings(
        _env_file=None,
        deepseek_api_key="test-key",
        deepseek_base_url="https://example.invalid/v1",
        deepseek_model="test-model",
        method_tag_min_confidence=0.85,
        network_methods_path=rules,
    )
    tagger = NetworkMethodTagger(settings)
    tagger.client.close()
    tagger.client = httpx.Client(transport=httpx.MockTransport(handler))
    records = [
        {"title": "Social network analysis of collaboration", "abstract": "", "keywords": []},
        {"title": "A network perspective", "abstract": "", "keywords": []},
        {"title": "Open science policy", "abstract": "", "keywords": []},
    ]
    try:
        tagger.tag_records(records)
    finally:
        tagger.close()

    assert requested == 1
    assert records[0]["method_tags"] == ["social-network-analysis"]
    assert records[0]["method_tag_status"] == "confirmed"
    assert records[1]["method_tags"] == []
    assert records[1]["method_tag_status"] == "review"
    assert records[2]["method_tag_status"] == "not-applicable"
