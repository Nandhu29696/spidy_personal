"""The backend for the web checks, with a MOCK chat model (tracker W62).

Run by `webcheck/run.py` from `backend/`, with the database, web build and
port in the environment. The MOCK model proposes adding milk and
bread to the shopping list when the message mentions shopping (an L2
proposal). Otherwise it asks for today's date with
`datetime_now`, then answers with that date (found in SPIDY's records) and an
invented one (1 January 2031, not found), so the grounding step shows.
Guardian refusals come from the real code, before any model call. Nothing
calls Gemini or any other outside service. Synthetic data only.
"""
import os

import uvicorn

from app.main import app
from app.providers.gemini import get_llm_provider
from app.providers.llm import LLMResponse, ToolCall

USAGE = {"model": "mock", "prompt_tokens": 10, "output_tokens": 5, "total_tokens": 15}


class MockModel:
    """MOCK model for the web checks only."""

    async def complete(self, *, system_prompt, history, tools):
        last = history[-1]
        if last.role == "user" and ("التسوق" in (last.text or "") or "shopping" in (last.text or "").lower()):
            items = ["حليب", "خبز"] if "التسوق" in last.text else ["Milk", "Bread"]  # an L2 proposal
            return LLMResponse(text=None, tool_calls=[ToolCall(call_id="s1", name="shopping_add", args={"items": items})],
                               usage=USAGE)
        if last.role == "user":
            return LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="datetime_now", args={})], usage=USAGE)
        today = (last.tool_response or {}).get("date", "")
        return LLMResponse(text=f"Mock reply: today is {today}. Your visa expires on 1 January 2031.",
                           tool_calls=[], usage=USAGE)


app.dependency_overrides[get_llm_provider] = lambda: MockModel()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("WEBCHECK_PORT", "8002")), log_level="warning")
