
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.models import Persona, TurnContext, TurnRequest

def personas():
    return [Persona(role='physical',name='阿衡',age=22,keywords=['运动','睡眠']),
            Persona(role='psychological',name='小栖',age=21,keywords=['阅读','研究'])]

def single_persona():
    return personas()[:1]

def make_turn(mode, *, personas_=None, facts=None, candidates=None, summary=None,
              interest_keywords=None, memory_items=None, memory_access=None, **kwargs):
    context=TurnContext(facts=facts or [], topic_candidates=candidates or [],
        authorized_summary=summary, interest_keywords=interest_keywords or [],
        memory_items=memory_items or [], memory_access=memory_access or [])
    return TurnRequest(mode=mode, personas=personas_ or personas(), context=context, **kwargs)

@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client
