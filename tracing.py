"""Shows every match in LangSmith: each graph step, and each model call with its prompt and reply.

It is off unless LANGSMITH_TRACING=true and LANGSMITH_API_KEY are set, in .env or on the host's
settings page. What players say is sent too, as text.
"""

import os
from contextlib import contextmanager

import langsmith
from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("LANGSMITH_PROJECT", "fib-catcher")  # LangGraph only reads the name from here
ON = (os.environ.get("LANGSMITH_TRACING", "").lower() == "true"
      and bool(os.environ.get("LANGSMITH_API_KEY")))
# LangGraph follows this switch too, so its steps are traced without any more code.
langsmith.configure(enabled=ON)


def stop():
    """Turn it off for this run. The AI tests make hundreds of calls, and the free plan has a limit."""
    global ON
    ON = False
    langsmith.configure(enabled=False)


@contextmanager
def thread(match_id):
    """Group everything inside this block under one match."""
    if not ON:
        yield
        return
    with langsmith.tracing_context(metadata={"thread_id": match_id}):
        yield



def unfair(match_id, topic, lie, reason, note=""):
    """Record that a player found this lie unfair. `python -m evals.unfair` reads these back."""
    if ON:
        with thread(match_id), langsmith.trace("unfair", inputs={
                "topic": topic, "truth": lie["truth"], "myth": lie["text"],
                "reason": reason, "note": note}):
            pass


@contextmanager
def model_call(step, model, sent):
    """Trace one call. Yields a function that takes the finished call and the model's reply."""
    if not ON:
        yield lambda call, reply: None
        return
    kind = "tool" if step in ("speak", "listen") else "llm"
    with langsmith.trace(step, kind, inputs=sent or {},
                         metadata={"ls_provider": "sarvam", "ls_model_name": model}) as run:
        def finish(call, reply):
            details = {key: value for key, value in call.items() if key not in ("step", "model", "cost")}
            # LangSmith shows costs in dollars, so rupees go under their own name.
            run.metadata.update(details, cost_rupees=round(call["cost"], 5))
            if "input_tokens" in call:
                output = call.get("output_tokens", 0)
                run.metadata["usage_metadata"] = {
                    "input_tokens": call["input_tokens"], "output_tokens": output,
                    "total_tokens": call["input_tokens"] + output}
            if reply is not None:
                run.end(outputs=reply if isinstance(reply, dict) else {"reply": reply})
        yield finish
