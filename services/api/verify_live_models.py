"""Verify the two default DeepSeek roles through a synthetic MORI account."""

import argparse
import base64
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx


def verify(base_url: str, meal: Path | None) -> None:
    expected = {
        "physical": {"physical"},
        "psychological": {"psychological"},
        "group": {"physical", "psychological"},
        "watch": {"physical", "psychological"},
    }
    with httpx.Client(base_url=base_url, timeout=65, trust_env=False) as client:
        def request(method: str, path: str, data: dict | None = None) -> dict:
            response = client.request(method, path, json=data)
            response.raise_for_status()
            return response.json()

        session = request("POST", "/v1/session", {"display_name": "无个人信息的模型测试"})
        client.headers["Authorization"] = f"Bearer {session['token']}"
        companions = request("GET", "/v1/companions")["items"]
        if len(companions) != 2 or any(item["provider_id"] != "deepseek" for item in companions):
            raise SystemExit("Both roles must have the server DeepSeek default.")
        for role in ("physical", "psychological"):
            probe = request("POST", f"/v1/companions/{role}/model/test")
            if probe["model_status"] != "live":
                raise SystemExit(f"{role}: provider probe did not return live.")
            print(f"{role} probe: live", flush=True)
        for mode, roles in expected.items():
            payload = {"request_id": str(uuid4())}
            if mode == "watch":
                payload["topic"] = "fiction"
            else:
                payload["text"] = "软件测试。高数考试结束了，今晚想休息一会。"
            start = perf_counter()
            turn = request("POST", f"/v1/chat/{mode}/turn", payload)
            speakers = {m["speaker"] for m in turn["messages"] if m["speaker"] != "user"}
            if turn["mode_used"] != "live" or speakers != roles:
                raise SystemExit(f"{mode}: live mode or speaker check failed.")
            print(f"{mode}: PASS ({perf_counter() - start:.2f}s)", flush=True)
        if meal:
            mime = "image/png" if meal.suffix.lower() == ".png" else "image/jpeg"
            image = base64.b64encode(meal.read_bytes()).decode("ascii")
            for text, expect_estimate in (
                ("请描述这张图中的食物。", False),
                ("测试样例：这是 100 克无油蒸制的熟白米饭。", True),
            ):
                turn = request("POST", "/v1/chat/physical/turn", {
                    "request_id": str(uuid4()), "text": text,
                    "image_base64": image, "image_mime": mime,
                })
                replies = [m["text"] for m in turn["messages"] if m["speaker"] == "physical"]
                has_estimate = any("估算热量：" in reply for reply in replies)
                if turn["mode_used"] != "live" or not replies or has_estimate != expect_estimate:
                    raise SystemExit(f"Meal with weight={expect_estimate}: expected live response missing.")
                print(f"Meal with weight={expect_estimate}: PASS", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--meal", type=Path, help="Optional JPEG/PNG test sample of plain cooked white rice")
    args = parser.parse_args()
    try:
        verify(args.url, args.meal)
    except httpx.HTTPStatusError as exc:
        raise SystemExit(f"MORI returned HTTP {exc.response.status_code}.") from None
    except httpx.RequestError as exc:
        raise SystemExit(f"MORI request failed ({type(exc).__name__}).") from None
