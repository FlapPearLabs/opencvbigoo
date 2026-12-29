"""离线回归。使用仓库的两个权重，不访问抖音。"""
from pathlib import Path
import json

import cv2
import numpy as np
from fastapi.testclient import TestClient
from src.local_api.app import create_app, _match_chest

def test_extension_package():
    folder = Path(__file__).resolve().parents[1] / "extension"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for path in [*manifest.get("icons", {}).values(), *manifest["content_scripts"][0]["js"],
                 *manifest["content_scripts"][0]["css"], manifest["background"]["service_worker"]]:
        assert (folder / path).is_file()

def test_portable_inference(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with TestClient(create_app()) as client:
        assert client.get("/health").json()["breast_model_loaded"] is True
        import base64
        frame = cv2.imencode(".jpg", np.zeros((240,320,3), np.uint8))[1]
        data = client.post("/infer", json={"image_base64":base64.b64encode(frame).decode()}).json()
        assert not data["breast_detected"] and not data["should_like"]
        assert data["size_score"] == 0

def test_match_same_subject_and_scale():
    people = [{"box":[0,0,100,300]}, {"box":[100,0,300,400]}]
    chest = {"chest_roi":dict(x1=140,y1=70,x2=260,y2=150),"confidence":0.9}
    assert _match_chest(people, [chest], 0.5)["chest_to_body_ratio"] == 0.6
    assert _match_chest(people[:1], [chest], 0.5) is None
    assert _match_chest(people, [chest], 0.95) is None
    assert _match_chest(people + [people[-1]], [chest], 0.5) is None
