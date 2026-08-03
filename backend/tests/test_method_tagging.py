from __future__ import annotations

# 网络分析方法判定测试：用内存 HTTP 传输模拟 DeepSeek 响应，验证候选预筛、
# 高置信确认、低置信人工复核与非候选跳过，且整个批次只发起一次模型请求。
import json

import httpx

from app.config import Settings
from app.services.method_tagging import NetworkMethodTagger


def test_deepseek_confirms_only_high_confidence_network_methods(tmp_path) -> None:
    # 前置条件：临时规则把含 network 的记录选为候选，并定义两种允许输出的方法标签。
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
        # 模拟兼容接口一次返回两个候选结果：一个超过阈值，一个低于阈值。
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
    # 用 MockTransport 替换构造阶段的真实客户端，保证测试离线且请求内容可控。
    tagger = NetworkMethodTagger(settings)
    tagger.client.close()
    tagger.client = httpx.Client(transport=httpx.MockTransport(handler))
    records = [
        # 明确方法候选：模型确认社会网络分析。
        {"title": "Social network analysis of collaboration", "abstract": "", "keywords": []},
        # 模糊候选：模型置信度不足，必须进入 review 而不能自动贴标签。
        {"title": "A network perspective", "abstract": "", "keywords": []},
        # 非候选：规则预筛直接跳过，不应发送给模型。
        {"title": "Open science policy", "abstract": "", "keywords": []},
    ]
    try:
        # 动作：对整个记录批次执行候选筛选与模型判定。
        tagger.tag_records(records)
    finally:
        tagger.close()

    # 预期：候选被批量为一次请求；高置信记录确认，低置信记录留待复核，非候选跳过。
    assert requested == 1
    assert records[0]["method_tags"] == ["social-network-analysis"]
    assert records[0]["method_tag_status"] == "confirmed"
    assert records[1]["method_tags"] == []
    assert records[1]["method_tag_status"] == "review"
    assert records[2]["method_tag_status"] == "not-applicable"
