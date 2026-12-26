"""The Teacher writes true statements. The Liar rewrites some of them as lies."""

import json
import random

import sarvam
import usage
from similar import is_repeat

MODEL = "sarvam-105b"
ATTEMPTS = 2
MAX_STATEMENT_CHARS = 250  # keeps clips short and voice cheap

LEVELS = {
    1: "a curious beginner",
    2: "someone who knows the basics",
    3: "someone who knows the topic well",
}
LIE_LEVELS = {
    1: "Someone who knows the basics should be able to spot it.",
    2: "Someone should need to think before they spot it.",
    3: "Make it subtle. Only someone who understands the topic should spot it.",
}

# Code picks areas at random, so rounds stay varied and on topic.
AREAS = {
    "AI and Tech": [
        "how language models write text", "training data and learning", "neural networks",
        "computer vision", "speech recognition", "recommendation systems", "encryption",
        "passwords and online security", "how the internet moves data", "web browsers",
        "search engines", "databases", "computer memory and storage", "processors and chips",
        "operating systems", "programming languages", "GPS and location", "wireless networks",
        "cloud computing", "robots and sensors", "data compression", "open source software",
    ],
    "Everyday Science": [
        "light and colour", "sound", "heat and temperature", "electricity", "magnets",
        "gravity and motion", "friction", "air pressure", "weather and clouds", "oceans and tides",
        "the Moon", "the Sun and planets", "stars", "rocks and volcanoes", "plants",
        "insects", "birds", "sea animals", "materials such as glass and metal",
        "cooking and kitchen chemistry", "water and ice", "sight, hearing and smell",
    ],
}

TEACHER_PROMPT = """You are a teacher giving a short spoken lesson about {topic} to {level}.

Write exactly {count} facts, one for each of these areas:
{areas}

For each fact give:
- "truth": one true, well-established sentence, under 25 words, easy to say aloud.
- "explanation": one short sentence explaining why it is true, for someone who doubts it.

Rules:
- Only use facts that experts agree on and that will not change from year to year.
- Avoid medical, legal and investment advice, politics, religion and news.
- No formulas, symbols, lists or abbreviations that are hard to say aloud.
- Do not repeat or rephrase any of these: {avoid}"""

LIAR_PROMPT = """You write lies for a game where players must spot false statements about {topic}.

Rewrite each fact below as one false sentence.

Rules:
- State a mistake that people commonly believe about this point.
- It must sound sensible, as if things could plausibly work that way.
- It must clearly contradict the fact, so an expert would say it is false.
- {level}
- Keep the same tone and a similar length to the fact, under 25 words.
- Do not just swap a word for its opposite or for something absurd.
- Do not use giveaway words such as always, never, completely, guarantees or only.

Example. Fact: "Seasons are caused by the tilt of Earth's axis."
Good lie: "Seasons are caused by Earth moving closer to and further from the Sun."
Bad lie: "Seasons are caused by the tilt of the Moon's axis."

Facts:
{facts}

Use the same id for each rewritten fact."""


def _list_schema(name, count, fields):
    """A strict schema for {name: [...]} with exactly `count` items."""
    item = {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}
    items = {"type": "array", "items": item, "minItems": count, "maxItems": count}
    return {"type": "json_schema", "json_schema": {
        "name": name,
        "strict": True,
        "schema": {"type": "object", "properties": {name: items}, "required": [name],
                   "additionalProperties": False},
    }}


def _ask(step, prompt, schema, read):
    """Call the model and pass its JSON to `read`. Try again if the reply is unusable.

    The schema fixes the shape. `read` checks what a schema cannot, such as repeats.
    """
    for attempt in range(1, ATTEMPTS + 1):
        with usage.measure(step, MODEL) as call:
            response = sarvam.get_client().chat.completions(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                reasoning_effort=None,
                response_format=schema,
                max_tokens=1500,
            )
            if response.usage:
                call.update(usage.llm(MODEL, response.usage))
        try:
            return read(json.loads(response.choices[0].message.content))
        except (ValueError, KeyError, TypeError, AttributeError):
            if attempt == ATTEMPTS:
                raise


def _sentence(value):
    text = value.strip()
    if not text or len(text) > MAX_STATEMENT_CHARS:
        raise ValueError("Empty or too long")
    return text


def _choose(facts, count, seen, recent):
    """Take `count` different facts. Never repeat this match, and prefer new to recent ones."""
    different = []
    for fact in facts:
        if not is_repeat(fact["truth"], seen + [other["truth"] for other in different]):
            different.append(fact)
    different.sort(key=lambda fact: is_repeat(fact["truth"], recent))  # new ones first
    if len(different) < count:
        raise ValueError("Not enough different facts")
    return different[:count]


def write_facts(topic, difficulty, count, seen, recent):
    """Teacher: return `count` true statements, none of them lies yet.

    `seen` are the facts already used in this match, `recent` those from earlier matches.
    """
    # Ask for twice as many as needed, so code can drop repeats without another call.
    areas = random.sample(AREAS[topic], min(count * 2, len(AREAS[topic])))
    def read(data):
        facts = [{
            "text": _sentence(fact["truth"]),
            "is_lie": False,
            "truth": _sentence(fact["truth"]),
            "explanation": _sentence(fact["explanation"]),
        } for fact in data["facts"]]
        return _choose(facts, count, seen, recent)

    prompt = TEACHER_PROMPT.format(
        topic=topic, level=LEVELS[difficulty], count=len(areas),
        areas="\n".join(f"- {area}" for area in areas),
        avoid=json.dumps(seen + recent, ensure_ascii=False) if seen or recent else "nothing yet",
    )
    schema = _list_schema("facts", len(areas), {
        "truth": {"type": "string"}, "explanation": {"type": "string"}})
    return _ask("teacher", prompt, schema, read)


def add_lies(topic, difficulty, facts):
    """Liar: code picks 1 or 2 facts, and the model rewrites only those."""
    most = max(1, min(2, len(facts) - 1))
    chosen = sorted(random.sample(range(len(facts)), random.randint(1, most)))

    def read(data):
        lies = {int(lie["id"]) - 1: _sentence(lie["text"]) for lie in data["lies"]}
        if sorted(lies) != chosen:
            raise ValueError("Wrong facts rewritten")
        if any(lies[i].lower() == facts[i]["truth"].lower() for i in chosen):
            raise ValueError("A lie is the same as the fact")
        return [{**fact, "text": lies[i], "is_lie": True} if i in lies else fact
                for i, fact in enumerate(facts)]

    prompt = LIAR_PROMPT.format(
        topic=topic, level=LIE_LEVELS[difficulty],
        facts="\n".join(f"{i + 1}. {facts[i]['truth']}" for i in chosen),
    )
    schema = _list_schema("lies", len(chosen), {
        "id": {"type": "integer", "enum": [i + 1 for i in chosen]},
        "text": {"type": "string"}})
    return _ask("liar", prompt, schema, read)
