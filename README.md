# AI-TRAVEL-PLANNER

> A compact travel-planner memory module and example integration. This README documents the single-file project in this repository (`travel_agent_memory.py`), explains the module's responsibilities and public API in detail, and provides a ready-to-use Streamlit UI example that consumes the memory module.

---

## Table of contents

1. Project overview
2. Repository contents
3. Goals & design philosophy
4. travel\_agent\_memory.py — deep dive

   * Purpose
   * Data model
   * Public API (methods)
   * Example implementation (reference)
5. Streamlit UI — example and integration

   * App layout and UX
   * Full example `streamlit_app.py`
6. How to run locally
7. Tests & validation
8. Troubleshooting & common issues
9. Security & privacy notes
10. Roadmap & improvements
11. License

---

## 1. Project overview

This repository implements a focused *memory manager* for an AI travel-planning assistant. The module consolidates user session data (destination, dates, preferences, itineraries, saved sessions) and exposes a small API for storing, retrieving, summarizing, and forgetting context. The README explains every aspect of the provided module and shows how to plug it into a Streamlit UI to create a simple interactive travel planner.

## 2. Repository contents

* `travel_agent_memory.py` — the single source file. It contains the memory manager class and helper functions.

(If you add files later, update this list.)

## 3. Goals & design philosophy

* Keep the memory module small and well-tested.
* Store structured data that LLMs can consume safely (compact summaries rather than raw PII).
* Provide both in-memory and durable JSON persistence (easy to swap for SQLite/Redis).
* Make the API minimal: `get`, `set/update`, `forget`, `summary`, `save/load`.

## 4. `travel_agent_memory.py` — deep dive

> The following describes the recommended structure and behaviour of the memory module. If your file already matches, this README documents what each function does and how to call it.

### Purpose

* Manage per-user session memory for travel conversations.
* Provide a simple storage format that is both machine- and human-readable.
* Offer a compact summary function suitable for inclusion in LLM prompts.

### Data model

Each user (identified by `user_id`) has a memory record shaped like:

```json
{
  "created_at": 1690000000.0,      # unix timestamp
  "updated_at": 1690000200.0,      # unix timestamp
  "data": {
    "destination": {"value": "Paris, France", "updated_at": 1690000100.0},
    "dates": {"value": {"start": "2025-11-01", "end": "2025-11-05"}, "updated_at": 1690000150.0},
    "budget": {"value": "Medium", "updated_at": 1690000150.0},
    "interests": {"value": ["Food","Museums"], "updated_at": 1690000160.0},
    "saved_itineraries": {"value": [...], "updated_at": 1690000170.0}
  }
}
```

Key points:

* Values are stored under `data` with `value` and `updated_at` metadata.
* This layout makes it easy to expire individual keys while keeping the record intact.

### Public API (recommended functions)

The module should expose a class with the following methods (names may vary; README documents expected behaviour):

* `__init__(storage_path: str = "memories.json", ttl_days: int = 7)`: create instance. `ttl_days` controls default expiry for ephemeral fields.

* `_load()` and `_save()`: internal helpers to persist the `memories` dict to JSON on disk.

* `get_memory(user_id: str) -> dict`: return the user's full memory record (or `{}` if none).

* `update_memory(user_id: str, key: str, value: Any) -> None`: upsert a value for a key; update `updated_at` and persist.

* `get_value(user_id: str, key: str, default=None) -> Any`: convenience wrapper to return the `value` for a key or `default`.

* `get_summary_for_prompt(user_id: str, max_chars: int = 800) -> str`: build a compact single-paragraph summary of the user's memory suitable for LLM prompts. Format should be deterministic and human-readable (e.g., `Destination: Paris; Dates: 2025-11-01 to 2025-11-05; Interests: Food, Museums; Budget: Medium`).

* `forget(user_id: str, key: str) -> bool`: remove a single key from memory and persist. Return True if removed.

* `purge_user(user_id: str) -> bool`: delete entire user memory record.

* `cleanup_expired()`: remove or flag keys older than TTL (if TTL semantics used).

### Example implementation (reference)

Below is a compact reference implementation you can compare with your file. (If your file already implements similar methods, skip this snippet.)

```python
import json
import time
from typing import Any, Dict

class TravelMemory:
    def __init__(self, storage_path='memories.json', ttl_days=14):
        self.storage_path = storage_path
        self.ttl = ttl_days * 24 * 3600
        self.memories: Dict[str, Dict] = {}
        self._load()

    def _load(self):
        try:
            with open(self.storage_path, 'r') as f:
                self.memories = json.load(f)
        except FileNotFoundError:
            self.memories = {}

    def _save(self):
        with open(self.storage_path, 'w') as f:
            json.dump(self.memories, f, indent=2)

    def get_memory(self, user_id: str) -> Dict:
        return self.memories.get(user_id, {})

    def update_memory(self, user_id: str, key: str, value: Any):
        now = time.time()
        if user_id not in self.memories:
            self.memories[user_id] = {"created_at": now, "updated_at": now, "data": {}}
        self.memories[user_id]["updated_at"] = now
        self.memories[user_id]["data"][key] = {"value": value, "updated_at": now}
        self._save()

    def get_value(self, user_id: str, key: str, default=None):
        mem = self.get_memory(user_id).get('data', {})
        return mem.get(key, {}).get('value', default)

    def get_summary_for_prompt(self, user_id: str, max_chars=800) -> str:
        mem = self.get_memory(user_id).get('data', {})
        parts = []
        order = ['destination','dates','budget','interests']
        for k in order:
            if k in mem:
                parts.append(f"{k.capitalize()}: {mem[k]['value']}")
        # add remaining keys
        for k,v in mem.items():
            if k not in order:
                parts.append(f"{k}: {v['value']}")
        summary = '; '.join(parts)
        return summary[:max_chars]

    def forget(self, user_id: str, key: str) -> bool:
        mem = self.get_memory(user_id)
        if not mem or 'data' not in mem or key not in mem['data']:
            return False
        del mem['data'][key]
        self._save()
        return True

    def purge_user(self, user_id: str) -> bool:
        if user_id in self.memories:
            del self.memories[user_id]
            self._save()
            return True
        return False
```

> The reference code above is intentionally small and dependency-free. It is suitable for prototyping; in production prefer a proper database (SQLite/Redis) and locking to prevent concurrent-write races.

## 5. Streamlit UI — example and integration

This section shows a minimal Streamlit app that uses the memory module to manage a session and to build prompts to an LLM.

### App layout & UX

* **Sidebar:** create or load session, enter destination/dates/budget/interests, saved sessions
* **Main panel:** chat view (user + planner), quick actions (regenerate itinerary, save session), itinerary cards
* **Behaviour:** when the user clicks `Generate`, the app updates memory with the entered fields, builds a compact summary with `get_summary_for_prompt`, and calls an LLM/placeholder function to obtain an itinerary.

### Full example `streamlit_app.py`

```python
import streamlit as st
import uuid
from travel_agent_memory import TravelMemory
import datetime

# Replace with your actual LLM call
def query_llm(prompt: str) -> str:
    return f"[LLM reply placeholder]\n\nPrompt:\n{prompt}"

mem = TravelMemory(storage_path='memories.json')

st.set_page_config(page_title='AI Travel Planner', layout='wide')
st.title('AI Travel Planner')

if 'user_id' not in st.session_state:
    st.session_state.user_id = str(uuid.uuid4())

user_id = st.session_state.user_id

with st.sidebar:
    st.header('Session')
    destination = st.text_input('Destination')
    col1, col2 = st.columns(2)
    start = col1.date_input('Start', value=datetime.date.today())
    end = col2.date_input('End', value=datetime.date.today() + datetime.timedelta(days=3))
    budget = st.selectbox('Budget', ['Low','Medium','High'])
    interests = st.multiselect('Interests', ['Food','Culture','Nature','Adventure'])
    if st.button('Generate'):
        mem.update_memory(user_id, 'destination', destination)
        mem.update_memory(user_id, 'dates', {'start': str(start),'end': str(end)})
        mem.update_memory(user_id, 'budget', budget)
        mem.update_memory(user_id, 'interests', interests)
        prompt = f"Memory: {mem.get_summary_for_prompt(user_id)}\n\nGenerate a day-by-day itinerary for the trip."
        reply = query_llm(prompt)
        st.experimental_rerun()

st.subheader('Conversation')
if 'messages' not in st.session_state:
    st.session_state.messages = []

for msg in st.session_state.messages:
    if msg['role'] == 'user':
        st.markdown(f"**You:** {msg['text']}")
    else:
        st.markdown(f"**Planner:** {msg['text']}")

user_input = st.text_input('Ask something')
if st.button('Send') and user_input.strip():
    st.session_state.messages.append({'role':'user','text':user_input})
    prompt = f"Memory: {mem.get_summary_for_prompt(user_id)}\nUser: {user_input}\nAnswer concisely."
    reply = query_llm(prompt)
    st.session_state.messages.append({'role':'agent','text':reply})
```

## 6. How to run locally

1. Create a Python virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate   # macOS / Linux
.venv\Scripts\activate     # Windows
```

2. Install dependencies (Streamlit is optional but recommended):

```bash
pip install streamlit
```

3. Run the Streamlit app (if you saved `streamlit_app.py`):

```bash
streamlit run streamlit_app.py
```

4. The memory JSON file (`memories.json`) will be created in the project folder after the first write.

## 7. Tests & validation

* Unit tests to add:

  * `test_update_and_get_value()` — verify values are saved and returned.
  * `test_summary_truncation()` — ensure `get_summary_for_prompt` truncates at `max_chars`.
  * `test_forget_and_purge()` — ensure keys and user records are removed.

* Suggested test framework: `pytest`.

## 8. Troubleshooting & common issues

* **Concurrent writes**: JSON file writes may corrupt if multiple processes write simultaneously. Use a DB (SQLite/Redis) in production.
* **Encoding errors**: ensure you write JSON with `ensure_ascii=False` if you expect non-ASCII text.
* **Streamlit re-runs**: manage user IDs via `st.session_state` to persist session identity between reruns.

## 9. Security & privacy notes

* Avoid storing sensitive PII (emails, passports) in the default JSON.
* If you must store PII, encrypt at rest or protect the file with filesystem permissions.
* When sending memory to an LLM, always use `get_summary_for_prompt` and avoid sending raw `saved_itineraries` with personal details.

## 10. Roadmap & improvements

* Add a small SQLite backend with SQLAlchemy to handle concurrency and queries.
* Add TTL/expiration for ephemeral memory keys and automated cleanup.
* Add schema validation (pydantic) for incoming user values.
* Add export functionality (PDF/JSON) for user itineraries.
* Add API wrappers for places/weather/transport to enrich itineraries.

## 11. License

Add a license file (MIT recommended for open-source)..

---


This README was created to document the single-file memory module in this repository and to provide a ready-to-run Streamlit example. If you want the README to include *exact line-by-line descriptions and docstrings* that match your current `travel_agent_memory.py`, paste the file content into this chat and I will update the README to reflect the real code precisely.
