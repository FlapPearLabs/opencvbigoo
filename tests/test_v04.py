"""v0.4 关键决策回归，构造检测框，实际经过 FastAPI 和保守决策引擎。"""
import base64
from dataclasses import replace

import cv2
import numpy as np
from fastapi.testclient import TestClient

from src.local_api.app import create_app, build_default_deps, _match_chest
from src.local_api.exposure_score import ExposureScorer


class Boxes:
    def __init__(self, boxes):
        self.boxes = boxes

    def detect_array(self, _img):
        return self.boxes


def region(x, width, conf):
    return dict(chest_roi=dict(x1=x, y1=30, x2=x+width, y2=80), confidence=conf)


def test_conservative_and_multi(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.setenv("BIGO_AUX","0")
    people = Boxes([{"box":[0,0,100,240]}, {"box":[110,0,210,240]}])
    regions = Boxes([region(12,61,0.61),region(130,20,0.95)])
    deps = replace(build_default_deps(), detector=people,breast_detector=regions)
    image = cv2.imencode(".jpg",np.full((250,220,3),[145,178,219],np.uint8))[1]
    with TestClient(create_app(deps)) as c:
        body = {"image_base64":base64.b64encode(image).decode(),"conf_threshold":.6,
                "near_large_threshold":.60,"exposure_threshold":0}
        r = c.post("/infer",json=body).json()
        assert r["decision"]=="manual" and not r["should_like"] and r["ratio"]==.61
        regions.boxes[0]=region(12,61,.92)
        r=c.post("/infer",json=body).json()
        assert r["should_like"] and r["decision"]=="auto_like" and r["ratio"]==.61
        assert c.get("/health").json()["exposure_max"]==.30
        assert c.post("/infer",json={**body,"exposure_threshold":.35}).status_code==422
        assert c.post("/infer",json={"image_base64":body["image_base64"]}).json()["should_like"]


def test_aux_box_must_overlap():
    scores=ExposureScorer.match_aux([(2,2,16,16,.95,3),(55,55,80,80,.82,16)],(50,50,90,90))
    assert scores==(0.,.82)
    assert ExposureScorer.match_aux([(50,50,70,90,.76,3)],(50,50,90,90))==(.76,0.)
    assert ExposureScorer.match_aux([(3,3,10,10,.75,3)],(50,50,90,90))==(0.,0.)


def test_invalid_vertical_extent():
    large=region(10,80,.90)
    large["chest_roi"]["y2"]=490
    assert _match_chest([{"box":[0,0,100,400]}],[large],.6) is None
