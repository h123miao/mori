from app import generation
from app.models import TurnRequest, VisionAnalyzeResponse


def test_physical_photo_is_routed_to_configured_vision_adapter(monkeypatch):
    received = []

    def analyze(payload):
        received.append(payload)
        return VisionAnalyzeResponse(ingredients=["米饭"], portion_known=True,
                                     portion="一碗", estimate_range_kcal="150–250 千卡",
                                     note="份量为估计值。", mode_used="live")

    monkeypatch.setattr(generation, "analyze_image", analyze)
    turn = TurnRequest.model_validate({
        "mode": "physical", "text": "一碗米饭", "image_base64": "dGVzdA==", "image_mime": "image/jpeg",
        "personas": [{"role": "physical", "name": "阿衡", "age": 22}],
        "provider_configs": {"physical": {"provider_id": "doubao", "model": "local-test"}}, "context": {},
    })
    response = generation.generate_turn(turn)
    assert received[0].image_base64 == turn.image_base64
    assert received[0].provider_config.provider_id.value == "doubao"
    assert "150–250 千卡" in response.messages[0].text
