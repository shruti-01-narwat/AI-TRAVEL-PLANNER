

import os
import json
import sqlite3
from datetime import datetime
from typing import List, Dict, Any

import streamlit as st
import requests

# ---------- Optional SDK imports (wrapped so app still runs if not installed) ----------
try:
    from exa_py import Exa
    EXA_SDK_AVAILABLE = True
except Exception:
    EXA_SDK_AVAILABLE = False

try:
    # google-genai primary import pattern per Google docs
    from google import genai
    GENAI_SDK_AVAILABLE = True
except Exception:
    GENAI_SDK_AVAILABLE = False

# ---------- DB ----------
DB_PATH = "plans.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT,
            goal TEXT,
            options TEXT,
            plan_json TEXT
        );
        """
    )
    conn.commit()
    conn.close()

def save_plan(goal: str, options: Dict[str, Any], plan: Dict[str, Any]):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO plans (created_at, goal, options, plan_json) VALUES (?, ?, ?, ?)",
        (datetime.utcnow().isoformat(), goal, json.dumps(options), json.dumps(plan)),
    )
    conn.commit()
    conn.close()

def load_history(limit: int = 50):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT id, created_at, goal, options, plan_json FROM plans ORDER BY id DESC LIMIT ?", (limit,))
    rows = cur.fetchall()
    conn.close()
    results = []
    for r in rows:
        results.append({
            "id": r[0],
            "created_at": r[1],
            "goal": r[2],
            "options": json.loads(r[3]),
            "plan": json.loads(r[4]),
        })
    return results

# ---------- API wrappers (use keys from session_state) ----------

def call_exa_search(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
   
    EXA_API_KEY = st.session_state.get("EXA_API_KEY", "").strip()
    if not EXA_API_KEY:
        st.warning("EXA_API_KEY not set in UI — skipping Exa web search.")
        return []

    if EXA_SDK_AVAILABLE:
        try:
            exa = Exa(api_key=EXA_API_KEY)
            # use search_and_contents for more useful snippets (text=True)
            resp = exa.search_and_contents(query, text=True, num_results=top_k)
            # The SDK returns an object (with .results). Normalize to list of dicts.
            results = []
            if hasattr(resp, "results"):
                for r in resp.results[:top_k]:
                    results.append({
                        "title": getattr(r, "title", None) or getattr(r, "url", None) or "",
                        "url": getattr(r, "url", None) or getattr(r, "id", None) or "",
                        "snippet": (getattr(r, "text", None) or "")[:500],
                        "raw": r,
                    })
            else:
                # defensive
                for r in resp[:top_k]:
                    results.append({
                        "title": r.get("title") or r.get("url") or "",
                        "url": r.get("url") or r.get("id") or "",
                        "snippet": (r.get("text") or r.get("snippet") or "")[:500],
                        "raw": r,
                    })
            return results
        except Exception as e:
            st.error(f"Exa SDK error: {e}")
            return []
    else:
        # Fallback: call documented REST endpoint. Make sure header name is x-api-key (per docs) to avoid invalid header errors.
        try:
            url = "https://api.exa.ai/search"
            headers = {
                "x-api-key": EXA_API_KEY,
                "Content-Type": "application/json",
            }
            payload = {"query": query, "num_results": top_k, "text": True}
            r = requests.post(url, headers=headers, json=payload, timeout=20)
            if r.status_code != 200:
                st.error(f"Exa search failed: {r.status_code} {r.text}")
                return []
            data = r.json()
            results = []
            for item in data.get("results", [])[:top_k]:
                results.append({
                    "title": item.get("title") or item.get("url") or "",
                    "url": item.get("url") or item.get("id") or "",
                    "snippet": (item.get("text") or item.get("snippet") or "")[:500],
                    "raw": item
                })
            return results
        except Exception as e:
            st.error(f"Exa REST error: {e}")
            return []

def call_openweather(city: str) -> Dict[str, Any]:
    OPENWEATHER_KEY = st.session_state.get("OPENWEATHER_KEY", "").strip()
    if not OPENWEATHER_KEY:
        return {}
    try:
        url = "https://api.openweathermap.org/data/2.5/weather"
        params = {"q": city, "appid": OPENWEATHER_KEY, "units": "metric"}
        r = requests.get(url, params=params, timeout=10)
        if r.status_code == 200:
            return r.json()
        else:
            # OpenWeather returns 401 if key invalid: mirror that to UI
            return {"error": r.text, "status_code": r.status_code}
    except Exception as e:
        return {"error": str(e)}

def call_gemini_llm(prompt: str, model: str = "gemini-2.5-flash", max_tokens: int = 1200) -> str:
   
    GEMINI_API_KEY = st.session_state.get("GEMINI_API_KEY", "").strip()
    if not GEMINI_API_KEY:
        # graceful fallback so UI still works for demos
        return (
            "AUTO-PLACEHOLDER: GEMINI_API_KEY not set. "
            "Paste your Gemini key in the sidebar and click 'Load keys into session'."
        )

    if not GENAI_SDK_AVAILABLE:
        raise ImportError(
            "Google Gen AI SDK (google-genai) not installed. Run: pip install google-genai"
        )

    try:
        # create client with API key (client takes key explicitly per docs)
        client = genai.Client(api_key=GEMINI_API_KEY)
        # generate content; contents accepts a single string or list
        resp = client.models.generate_content(model=model, contents=prompt, max_output_tokens=max_tokens)
        # SDK provides `.text` on responses in examples; fall back to candidate extraction
        if hasattr(resp, "text") and resp.text:
            return resp.text
        # try common alternate fields
        text_out = None
        # resp may have .candidates or .output etc.
        if getattr(resp, "candidates", None):
            parts = getattr(resp, "candidates")[0].get("content", {}).get("parts", [])
            if parts:
                text_out = "".join(p.get("text","") for p in parts)
        # fallback to raw json
        if not text_out:
            return json.dumps(resp.__dict__, default=str) if not isinstance(resp, (str, bytes)) else str(resp)
        return text_out
    except Exception as e:
        # Surface real SDK errors (like invalid key) to the UI
        st.error(f"Gemini (GenAI SDK) error: {e}")
        return f"Gemini error: {e}"

# ---------- Prompt builder ----------
def build_prompt(goal: str, exa_results: List[Dict[str, Any]], weather_info: Dict[str, Any], days: int) -> str:
    prompt = f"Goal: {goal}\nDays: {days}\n\n"
    prompt += "You are an expert planning assistant. Break it into a clear day-by-day plan.\n\n"
    if exa_results:
        prompt += "Web research findings (top sources):\n"
        for idx, r in enumerate(exa_results, 1):
            prompt += f"{idx}. {r.get('title')} - {r.get('url')}\n   Snippet: {r.get('snippet')[:300]}\n"
    if weather_info:
        prompt += f"\nWeather notes: {json.dumps(weather_info)[:500]}\n"
    prompt += "\nProduce a JSON object with keys: title, overview, days -> list of {day_number, summary, activities: [{title, time_estimate, notes}]}, tips, sources (list of urls). Keep json parsable.\n"
    return prompt

# ---------- UI ----------
def main():
    st.set_page_config(page_title="AI Planner — Exa+Gemini (fixed)", layout="wide")
    st.title("AI Planner — Fixed (Exa SDK + Gemini SDK + OpenWeather)")

    # Sidebar: API keys
    st.sidebar.header("API Keys (paste here)")
    exa_key = st.sidebar.text_input("EXA API Key", type="password", value=st.session_state.get("EXA_API_KEY", ""))
    gemini_key = st.sidebar.text_input("GEMINI API Key", type="password", value=st.session_state.get("GEMINI_API_KEY", ""))
    weather_key = st.sidebar.text_input("OpenWeather API Key", type="password", value=st.session_state.get("OPENWEATHER_KEY", ""))

    if st.sidebar.button("Load keys into session"):
        st.session_state["EXA_API_KEY"] = exa_key.strip()
        st.session_state["GEMINI_API_KEY"] = gemini_key.strip()
        st.session_state["OPENWEATHER_KEY"] = weather_key.strip()
        st.sidebar.success("Keys loaded into session.")

    st.sidebar.markdown("Package status:")
    st.sidebar.write(f"exa_py installed: {EXA_SDK_AVAILABLE}")
    st.sidebar.write(f"google-genai installed: {GENAI_SDK_AVAILABLE}")

    st.sidebar.markdown("---")
    st.sidebar.markdown("Security: do not paste sensitive keys on shared machines. For production use a secrets manager.")

    # Main
    init_db()
    col1, col2 = st.columns([1, 2])
    with col1:
        st.header("Create a new plan")
        goal = st.text_area("Enter your goal (natural language)", height=140, value="Plan a 3-day trip to Jaipur with cultural highlights.")
        days = st.number_input("Number of days", min_value=1, max_value=14, value=3)
        top_k = st.slider("How many web results to gather (Exa)", 0, 10, 3)
        include_weather = st.checkbox("Include local weather suggestions (OpenWeather)", value=False)
        city_for_weather = ""
        if include_weather:
            city_for_weather = st.text_input("City name for weather (e.g., Jaipur)", value="Jaipur")
        gemini_model = st.text_input("Gemini model (optional)", value="gemini-2.5-flash")
        generate_btn = st.button("Generate plan")

    with col2:
        st.header("Generated / Preview")
        if generate_btn and goal.strip():
            # ensure session_state keys are used if sidebar Load wasn't clicked
            if not st.session_state.get("EXA_API_KEY") and exa_key:
                st.session_state["EXA_API_KEY"] = exa_key.strip()
            if not st.session_state.get("GEMINI_API_KEY") and gemini_key:
                st.session_state["GEMINI_API_KEY"] = gemini_key.strip()
            if not st.session_state.get("OPENWEATHER_KEY") and weather_key:
                st.session_state["OPENWEATHER_KEY"] = weather_key.strip()

            # EXA
            exa_results = []
            if top_k > 0:
                with st.spinner("Querying Exa (web search)..."):
                    exa_results = call_exa_search(goal, top_k=top_k)
                st.write(f"Found {len(exa_results)} Exa results")
                for r in exa_results:
                    st.markdown(f"- [{r.get('title')}]({r.get('url')}) — {r.get('snippet')[:200]}")

            # OpenWeather
            weather_info = {}
            if include_weather and city_for_weather:
                with st.spinner("Fetching weather..."):
                    weather_info = call_openweather(city_for_weather)
                st.write("Weather:", weather_info)

            # Build prompt & call Gemini
            with st.spinner("Building prompt and calling Gemini..."):
                prompt = build_prompt(goal, exa_results, weather_info, days)
                st.code(prompt[:2000])
                llm_output = call_gemini_llm(prompt, model=gemini_model)
                st.subheader("Raw LLM output (first 2000 chars)")
                st.text(llm_output[:2000])

                # Try parse JSON part if model returned structured JSON
                plan_json = {}
                try:
                    if "{" in llm_output:
                        first = llm_output[llm_output.index("{"):]
                        plan_json = json.loads(first)
                    else:
                        plan_json = {"text": llm_output}
                except Exception as e:
                    plan_json = {"text": llm_output, "parse_error": str(e)}
                    st.warning("Could not parse LLM output as JSON; saved raw text.")

                options = {"days": days, "top_k": top_k, "include_weather": include_weather, "city": city_for_weather}
                save_plan(goal, options, plan_json)
                st.success("Plan saved to local DB (plans.db)")

                # Render if structured
                st.subheader("Structured Plan (render)")
                if isinstance(plan_json, dict) and plan_json.get("days"):
                    for day in plan_json["days"]:
                        st.markdown(f"### Day {day.get('day_number')}: {day.get('summary','')}")
                        for act in day.get("activities", []):
                            st.markdown(f"- **{act.get('title')}** — {act.get('time_estimate','')}  \n  {act.get('notes','')}")
                else:
                    st.json(plan_json)

        else:
            st.info("Use the left panel to enter a goal and generate a plan.")

    # History on sidebar
    st.sidebar.header("History")
    history = load_history(20)
    for item in history:
        st.sidebar.markdown(f"**{item['goal'][:60]}**  \n{item['created_at']}")
        if st.sidebar.button(f"View #{item['id']}", key=f"view_{item['id']}"):
            st.write("### Saved plan")
            st.write(item)

if __name__ == "__main__":
    main()
