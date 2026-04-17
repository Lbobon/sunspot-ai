import json
import random
import os
import sys
import time
import urllib.parse
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components


def _try_get_lts_proxy() -> Optional[object]:
    """
    Returns an instance of the LTS Proxy if available, else None.
    """
    try:
        _ = st.secrets.lts_secret  # type: ignore[attr-defined]
    except Exception:
        return None

    repo_root = os.path.join(os.path.dirname(__file__), "ai_everywhere-webapp")
    if os.path.isdir(repo_root) and repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    try:
        from proxy import lts_proxy  # type: ignore

        return lts_proxy.Proxy()
    except Exception:
        return None


def _try_get_openai_client():
    try:
        api_key = st.secrets.get("OPENAI_API_KEY")  # type: ignore[attr-defined]
    except Exception:
        api_key = None

    if not api_key:
        return None

    try:
        from openai import OpenAI

        return OpenAI(api_key=api_key)
    except Exception:
        return None


def _parse_time_today(t: str) -> Optional[datetime]:
    """
    Best-effort parse of times like '06:30 AM' or '18:45'.
    """
    t = (t or "").strip()
    if not t:
        return None
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M"):
        try:
            parsed = datetime.strptime(t, fmt)
            now = datetime.now()
            return parsed.replace(year=now.year, month=now.month, day=now.day)
        except Exception:
            continue
    return None


def _ensure_arrival_time(event_time: str, arrival_time: Optional[str]) -> str:
    if arrival_time and arrival_time.strip():
        return arrival_time

    dt = _parse_time_today(event_time)
    if not dt:
        return ""
    arrive = dt - timedelta(minutes=30)
    return arrive.strftime("%I:%M %p").lstrip("0")


def get_sun_locations(user_location: str, event_type: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    Returns (data, provider_used). data is expected to be {"locations": [...]}.
    """
    event_type_clean = "Sunrise" if "sunrise" in event_type.lower() else "Sunset"

    system_role = (
        "You are a helpful assistant that produces STRICT RFC8259 JSON only. "
        "Return an object with key 'locations' which is an array of 3 items. "
        "Each item MUST include: name (string), description (string), lat (number), lon (number), "
        "event_time (string like '06:30 AM'), arrival_time (string)."
    )

    prompt = f"""
The user is currently in: {user_location}
They want to watch the: {event_type_clean}

Provide 3 amazing, specific spots near "{user_location}" to watch the {event_type_clean}.
For each spot, provide:
- name
- description (why it's good)
- lat (approx)
- lon (approx)
- event_time (the {event_type_clean.lower()} time today, local to that place; use a time like "06:30 AM")
- arrival_time (30 minutes before event_time)

Return ONLY JSON in this shape:
{{
  "locations": [
    {{
      "name": "Location Name",
      "description": "Why it is beautiful...",
      "lat": 0.0,
      "lon": 0.0,
      "event_time": "06:30 AM",
      "arrival_time": "06:00 AM"
    }}
  ]
}}
""".strip()

    lts_proxy = _try_get_lts_proxy()
    if lts_proxy is not None:
        try:
            raw = lts_proxy.get_answer(system_role, prompt)
            data = json.loads(raw) if isinstance(raw, str) else raw
            return data, "LTS proxy"
        except Exception as e:
            st.warning(f"Proxy request failed, falling back if possible. ({e})")

    client = _try_get_openai_client()
    if client is None:
        return None, "No provider configured"

    try:
        resp = client.chat.completions.create(
            model=st.secrets.get("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": system_role},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = resp.choices[0].message.content or "{}"
        return json.loads(content), "OpenAI"
    except Exception as e:
        st.error(f"OpenAI request failed: {e}")
        return None, "OpenAI (failed)"


def _load_lottie_json(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _render_lottie(animation_data: Dict[str, Any], height: int = 360) -> None:
    # Render with lottie-web so it works from local JSON.
    payload = json.dumps(animation_data)
    components.html(
        f"""
        <div id="lottie-wrap" style="width:100%; display:flex; justify-content:center; align-items:center;">
          <div id="lottie" style="width:min(980px, 100%); height:{height}px;"></div>
        </div>
        <script src="https://unpkg.com/lottie-web/build/player/lottie.min.js"></script>
        <script>
          const animationData = {payload};
          lottie.loadAnimation({{
            container: document.getElementById('lottie'),
            renderer: 'svg',
            loop: true,
            autoplay: true,
            animationData
          }});
        </script>
        """,
        height=height + 10,
    )


# --- PAGE / STYLE ---
st.set_page_config(page_title="SunSpot", page_icon="🌅", layout="wide")

_GLOBAL_CSS = """
<style>
/* ===== RESET ===== */
#MainMenu, footer, header { visibility: hidden; }
html, body, [class*="css"] {
  font-family: Inter, system-ui, -apple-system, sans-serif !important;
}

/* ===== WARM GRADIENT BG ===== */
[data-testid="stAppViewContainer"] {
  background: linear-gradient(145deg, #fefcf9 0%, #fef7f0 20%, #fdf0ea 45%, #f7f2fd 70%, #f2f5ff 100%);
  background-size: 300% 300%;
  animation: bgDrift 20s ease infinite;
  overflow-x: hidden;
}
@keyframes bgDrift {
  0%,100% { background-position: 0% 50%; }
  33% { background-position: 100% 30%; }
  66% { background-position: 50% 100%; }
}

/* ===== AURORA GLOW ===== */
[data-testid="stAppViewContainer"]::before {
  content: ""; position: fixed; inset: 0; z-index: 0; pointer-events: none;
  background:
    radial-gradient(ellipse 600px 300px at 15% 20%, rgba(0,89,163,0.12) 0%, transparent 70%),
    radial-gradient(ellipse 500px 400px at 85% 60%, rgba(255,140,50,0.10) 0%, transparent 70%),
    radial-gradient(ellipse 400px 250px at 50% 90%, rgba(120,80,220,0.09) 0%, transparent 70%);
  animation: auroraPulse 12s ease-in-out infinite alternate;
}
@keyframes auroraPulse {
  0% { opacity: 0.5; }
  50% { opacity: 1; }
  100% { opacity: 0.6; }
}

[data-testid="stAppViewBlockContainer"] {
  padding-top: 1rem; padding-bottom: 3rem; max-width: 1100px;
}

/* ===== TEXT ===== */
[data-testid="stAppViewContainer"],
[data-testid="stAppViewContainer"] p,
[data-testid="stAppViewContainer"] span,
[data-testid="stAppViewContainer"] label,
[data-testid="stAppViewContainer"] li,
[data-testid="stAppViewContainer"] h1,
[data-testid="stAppViewContainer"] h2,
[data-testid="stAppViewContainer"] h3 {
  color: #1a1a2e;
}
input, textarea, select {
  color: #1a1a2e !important;
  caret-color: #1a1a2e !important;
  -webkit-text-fill-color: #1a1a2e !important;
}
::placeholder { color: rgba(26,26,46,0.35) !important; }

/* ===== UTILITY ===== */
.sunchaser-wrap { max-width: 1100px; margin: 0 auto; position: relative; z-index: 1; }
.muted { color: rgba(26,26,46,0.50); font-weight: 500; }
.smallcaps {
  letter-spacing: 0.15em; text-transform: uppercase; font-size: 0.65rem;
  color: rgba(26,26,46,0.42); font-weight: 800;
}
.section-title {
  font-size: 1.3rem; font-weight: 900; color: #1a1a2e;
  margin: 1.8rem 0 0.8rem 0;
  display: flex; align-items: center; gap: 8px;
}

/* ===== CARD (glassmorphism + shine) ===== */
.card {
  border-radius: 22px;
  background: rgba(255,255,255,0.62);
  backdrop-filter: blur(28px) saturate(1.5); -webkit-backdrop-filter: blur(28px) saturate(1.5);
  border: 1px solid rgba(255,255,255,0.60);
  box-shadow:
    0 1px 1px rgba(26,26,46,0.02),
    0 4px 8px rgba(26,26,46,0.03),
    0 16px 48px rgba(26,26,46,0.06);
  padding: 20px;
  position: relative; overflow: hidden;
  transition: transform 400ms cubic-bezier(.22,1,.36,1), box-shadow 400ms ease;
}
.card::before {
  content: ""; position: absolute; top: -50%; left: -50%;
  width: 200%; height: 200%;
  background: linear-gradient(
    135deg,
    transparent 40%,
    rgba(255,255,255,0.25) 50%,
    transparent 60%
  );
  transform: rotate(0deg);
  animation: cardShine 8s ease-in-out infinite;
  pointer-events: none;
}
@keyframes cardShine {
  0%, 100% { transform: translateX(-100%) rotate(25deg); }
  50% { transform: translateX(100%) rotate(25deg); }
}
.card:hover {
  transform: translateY(-4px);
  box-shadow: 0 1px 1px rgba(26,26,46,0.02), 0 8px 16px rgba(26,26,46,0.05), 0 24px 64px rgba(26,26,46,0.10);
}

/* ===== FORM CARD ===== */
.form-card {
  margin-top: 1.2rem; border-radius: 24px; padding: 24px 22px 16px;
  background: rgba(255,255,255,0.68);
  backdrop-filter: blur(30px) saturate(1.4); -webkit-backdrop-filter: blur(30px) saturate(1.4);
  border: 1px solid rgba(255,255,255,0.65);
  box-shadow:
    0 1px 2px rgba(26,26,46,0.02),
    0 20px 60px rgba(26,26,46,0.07),
    inset 0 1px 0 rgba(255,255,255,0.9);
}

/* ===== STREAMLIT WIDGETS ===== */
div[data-testid="stForm"] { border: 0 !important; padding: 0 !important; background: transparent !important; }

div[data-testid="stTextInput"] input {
  border-radius: 14px !important;
  border: 1.5px solid rgba(26,26,46,0.08) !important;
  padding: 0.85rem 1rem !important;
  background: rgba(255,255,255,0.75) !important;
  backdrop-filter: blur(8px);
  transition: all 220ms ease;
  font-size: 0.92rem !important; font-weight: 500 !important;
}
div[data-testid="stTextInput"] input:focus {
  border-color: rgba(0,89,163,0.45) !important;
  box-shadow: 0 0 0 3px rgba(0,89,163,0.10) !important;
}

div[data-testid="stRadio"] {
  padding: 0.25rem; border-radius: 14px;
  background: rgba(255,255,255,0.45);
  border: 1px solid rgba(26,26,46,0.05);
}
div[data-testid="stRadio"] [role="radiogroup"] {
  display: flex; gap: 5px; padding: 4px; border-radius: 12px;
  background: rgba(255,255,255,0.40);
  border: 1px solid rgba(26,26,46,0.04);
}
div[data-testid="stRadio"] [role="radiogroup"] label {
  flex: 1; display: flex !important; align-items: center; justify-content: center;
  padding: 10px 8px !important; border-radius: 10px; cursor: pointer;
  font-weight: 700 !important; font-size: 0.82rem !important;
  color: rgba(26,26,46,0.65) !important;
  background: transparent; transition: all 220ms ease;
}
div[data-testid="stRadio"] [role="radiogroup"] label:hover { background: rgba(255,255,255,0.80); }
div[data-testid="stRadio"] [role="radiogroup"] label > div:first-child { display: none !important; }
div[data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
  background: rgba(0,89,163,0.08);
  color: #0059A3 !important;
  box-shadow: inset 0 0 0 1.5px rgba(0,89,163,0.30);
}

div[data-testid="stTextInput"] label,
div[data-testid="stRadio"] > label,
div[data-testid="stCameraInput"] label {
  color: rgba(26,26,46,0.62) !important; font-weight: 800 !important;
}

/* ===== BUTTONS ===== */
button[kind="primary"] {
  border-radius: 14px !important; font-weight: 800 !important; font-size: 0.90rem !important;
  background: linear-gradient(135deg, #0059A3 0%, #007AFF 55%, #40AFFF 110%) !important;
  border: 0 !important;
  box-shadow: 0 6px 20px rgba(0,89,163,0.22), 0 2px 6px rgba(0,89,163,0.12) !important;
  transition: all 280ms cubic-bezier(.22,1,.36,1) !important;
  letter-spacing: 0.02em;
}
button[kind="primary"]:hover {
  transform: translateY(-2px) !important;
  box-shadow: 0 10px 30px rgba(0,89,163,0.28), 0 4px 12px rgba(0,89,163,0.16) !important;
}
button[kind="primary"], button[kind="primary"] *,
button[kind="primary"] p, button[kind="primary"] span {
  color: #ffffff !important;
}
button[kind="secondary"] {
  color: #1a1a2e !important;
  border-radius: 12px !important;
  border: 1.5px solid rgba(26,26,46,0.08) !important;
  background: rgba(255,255,255,0.65) !important;
  backdrop-filter: blur(8px);
  transition: all 250ms ease !important;
  font-weight: 700 !important; font-size: 0.82rem !important;
}
button[kind="secondary"]:hover {
  background: rgba(255,255,255,0.88) !important;
  transform: translateY(-1px) !important;
  box-shadow: 0 4px 16px rgba(26,26,46,0.06) !important;
}

[data-testid="stLinkButton"] a {
  background: rgba(255,255,255,0.65) !important;
  color: #1a1a2e !important;
  border: 1.5px solid rgba(26,26,46,0.08) !important;
  border-radius: 12px !important; font-weight: 700 !important;
  backdrop-filter: blur(8px); transition: all 250ms ease;
}
[data-testid="stLinkButton"] a:hover {
  background: rgba(255,255,255,0.88) !important; transform: translateY(-1px);
}
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary * { color: #1a1a2e !important; }
[data-testid="stExpander"] {
  border-radius: 14px !important;
  border: 1px solid rgba(26,26,46,0.06) !important;
  background: rgba(255,255,255,0.50) !important;
  backdrop-filter: blur(8px);
}
.stAlert { border-radius: 14px; }

/* ===== PAGE HEADER ===== */
.page-header {
  text-align: center; padding: 24px 12px 8px;
  animation: fadeUp 650ms cubic-bezier(.22,1,.36,1);
}
.page-header .ph-icon {
  width: 52px; height: 52px; border-radius: 16px; margin: 0 auto 12px;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(135deg, rgba(0,89,163,0.10), rgba(0,122,255,0.08));
  border: 1px solid rgba(0,89,163,0.12);
  font-size: 1.5rem;
  color: #0059A3;
}
.page-header .ph-title {
  font-family: 'Playfair Display', Georgia, serif;
  font-size: clamp(2rem, 4vw, 3.2rem); font-weight: 800;
  line-height: 1.1; margin-top: 4px;
  color: #1a1a2e;
}
.page-header .ph-sub {
  margin-top: 8px; color: rgba(26,26,46,0.50); font-size: 0.98rem; font-weight: 500;
  max-width: 440px; margin-left: auto; margin-right: auto;
}

/* ===== ANIMATIONS ===== */
@keyframes fadeUp {
  from { opacity: 0; transform: translateY(20px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes scaleIn {
  from { opacity: 0; transform: scale(0.94); }
  to   { opacity: 1; transform: scale(1); }
}

/* ===== ACCENT DIVIDER ===== */
.accent-divider {
  height: 3px; border: none; border-radius: 4px; margin: 16px auto;
  max-width: 48px;
  background: linear-gradient(90deg, #0059A3, #007AFF);
}

/* ===== NAV BAR ===== */
.nav-bar { margin: -4px 0 18px 0; }
.nav-bar button {
  border-radius: 12px !important; font-size: 0.80rem !important;
}

/* ===== WEATHER / STATS / SURPRISE BANNER ===== */
@keyframes shimmer {
  0% { background-position: -200% 50%; }
  100% { background-position: 200% 50%; }
}
@keyframes popIn {
  0% { transform: scale(0.85); opacity: 0; }
  100% { transform: scale(1); opacity: 1; }
}
@keyframes fadeSlideIn {
  0% { opacity: 0; transform: translateY(18px); }
  100% { opacity: 1; transform: translateY(0); }
}
@keyframes pulse {
  0%, 100% { opacity: 0.7; }
  50% { opacity: 1; }
}

/* Surprise-me button */
div[data-testid="stHorizontalBlock"] button[kind="secondary"] {
  transition: all 0.25s cubic-bezier(0.34,1.56,0.64,1);
}
div[data-testid="stHorizontalBlock"] button[kind="secondary"]:hover {
  transform: translateY(-2px);
  box-shadow: 0 4px 20px rgba(0,89,163,0.12);
}

/* weather cards */
.weather-vis {
  animation: popIn 0.4s ease;
}

/* saved page remove button hover */
button:has(span:contains("Remove")) {
  transition: all 0.2s ease;
}

/* share code block styling */
div[data-testid="stCode"] {
  border-radius: 12px !important;
  border: 1px solid rgba(0,89,163,0.08) !important;
  background: rgba(0,89,163,0.03) !important;
}

/* stats banner animation */
.card {
  animation: fadeSlideIn 0.45s ease;
}

/* link buttons in 3-col grid */
div[data-testid="stLinkButton"] a {
  border-radius: 12px !important;
  font-size: 0.78rem !important;
  font-weight: 700 !important;
  border: 1px solid rgba(0,89,163,0.10) !important;
  background: rgba(0,89,163,0.04) !important;
  color: #0059A3 !important;
  transition: all 0.25s ease;
}
div[data-testid="stLinkButton"] a:hover {
  background: rgba(0,89,163,0.08) !important;
  transform: translateY(-1px);
  box-shadow: 0 4px 14px rgba(0,89,163,0.08);
}
</style>
"""

# Inject CSS + fonts into the page (st.html is NOT iframed in Streamlit 1.33+)
_FONTS_CSS = (
    '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/lucide-static@0.542.0/font/lucide.css">'
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900'
    '&family=Playfair+Display:wght@600;700;800&family=Pacifico&display=swap" rel="stylesheet">'
)
st.html(_FONTS_CSS + _GLOBAL_CSS)

# Animated background: orbs + wave via components.html with parent-document injection.
# The script escapes the iframe and injects elements into the Streamlit parent page.
components.html("""
<script>
(function(){
  var doc = window.parent.document;
  if(doc.getElementById('ss-orb-container')) return;

  // Keyframe animations
  var css = doc.createElement('style');
  css.textContent = `
    @keyframes ssO1{0%,100%{transform:translate(0,0) scale(1);opacity:.5}25%{transform:translate(30px,-40px) scale(1.2);opacity:1}50%{transform:translate(-20px,-80px) scale(.9);opacity:.7}75%{transform:translate(40px,-30px) scale(1.1);opacity:.9}}
    @keyframes ssO2{0%,100%{transform:translate(0,0) scale(1);opacity:.6}33%{transform:translate(-50px,30px) scale(1.3);opacity:1}66%{transform:translate(20px,-50px) scale(.8);opacity:.5}}
    @keyframes ssO3{0%,100%{transform:translate(0,0) scale(1);opacity:.4}20%{transform:translate(40px,20px) scale(1.15);opacity:.9}60%{transform:translate(-30px,-60px) scale(.85);opacity:.6}80%{transform:translate(10px,30px) scale(1.1);opacity:1}}
    @keyframes ssO4{0%,100%{transform:translate(0,0) scale(1);opacity:.5}50%{transform:translate(-40px,-40px) scale(1.25);opacity:1}}
    @keyframes ssO5{0%,100%{transform:translate(0,0) scale(1);opacity:.6}30%{transform:translate(25px,50px) scale(.9);opacity:.4}70%{transform:translate(-35px,-20px) scale(1.2);opacity:1}}
    @keyframes ssO6{0%,100%{transform:translate(0,0) scale(1);opacity:.3}40%{transform:translate(50px,-30px) scale(1.1);opacity:.8}80%{transform:translate(-20px,40px) scale(.95);opacity:.6}}
    @keyframes ssWM{0%{transform:translateX(0)}100%{transform:translateX(-50%)}}
  `;
  doc.head.appendChild(css);

  // Container
  var box = doc.createElement('div');
  box.id = 'ss-orb-container';
  box.style.cssText = 'position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden;';

  // Orbs
  var orbs = [
    {w:28,l:8,t:15,bg:'rgba(0,89,163,0.12)',   anim:'ssO1 22s ease-in-out infinite'},
    {w:20,l:22,t:70,bg:'rgba(255,140,50,0.11)', anim:'ssO2 28s ease-in-out infinite'},
    {w:34,l:75,t:20,bg:'rgba(120,80,220,0.10)', anim:'ssO3 25s ease-in-out infinite'},
    {w:16,l:60,t:80,bg:'rgba(0,89,163,0.09)',   anim:'ssO4 30s ease-in-out infinite'},
    {w:24,l:90,t:50,bg:'rgba(255,180,80,0.10)', anim:'ssO5 20s ease-in-out infinite'},
    {w:18,l:40,t:40,bg:'rgba(0,89,163,0.08)',   anim:'ssO6 35s ease-in-out infinite'},
    {w:30,l:15,t:45,bg:'rgba(255,140,50,0.09)', anim:'ssO1 26s ease-in-out infinite reverse'},
    {w:22,l:50,t:10,bg:'rgba(120,80,220,0.11)', anim:'ssO3 32s ease-in-out infinite reverse'},
    {w:14,l:85,t:85,bg:'rgba(0,89,163,0.10)',   anim:'ssO5 24s ease-in-out infinite reverse'},
    {w:26,l:35,t:90,bg:'rgba(255,180,80,0.08)', anim:'ssO2 29s ease-in-out infinite reverse'},
    {w:20,l:5,t:60, bg:'rgba(120,80,220,0.09)', anim:'ssO4 27s ease-in-out infinite'},
    {w:32,l:65,t:55,bg:'rgba(0,89,163,0.07)',   anim:'ssO6 33s ease-in-out infinite reverse'}
  ];
  orbs.forEach(function(o){
    var d = doc.createElement('div');
    d.style.cssText = 'position:fixed;border-radius:50%;pointer-events:none;z-index:0;'
      +'width:'+o.w+'px;height:'+o.w+'px;left:'+o.l+'%;top:'+o.t+'%;'
      +'background:'+o.bg+';animation:'+o.anim+';';
    box.appendChild(d);
  });

  // Wave
  var wave = doc.createElement('div');
  wave.style.cssText = 'position:fixed;bottom:0;left:0;width:100%;height:70px;z-index:0;pointer-events:none;overflow:hidden;';
  wave.innerHTML = '<svg style="position:absolute;bottom:0;width:200%;height:100%;animation:ssWM 16s linear infinite;" viewBox="0 0 2400 60" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">'
    +'<path d="M0,30 C200,10 400,50 600,30 C800,10 1000,50 1200,30 C1400,10 1600,50 1800,30 C2000,10 2200,50 2400,30 L2400,60 L0,60 Z" fill="rgba(0,89,163,0.06)"/>'
    +'<path d="M0,38 C200,22 400,52 600,38 C800,22 1000,52 1200,38 C1400,22 1600,52 1800,38 C2000,22 2200,52 2400,38 L2400,60 L0,60 Z" fill="rgba(0,89,163,0.035)"/>'
    +'</svg>';
  box.appendChild(wave);

  doc.body.appendChild(box);
})();
</script>
""", height=0)

LOTTIE_PATH = os.path.join(os.path.dirname(__file__), "Travel is fun.json")


# --- STATE ---
if "bookmarks" not in st.session_state:
    st.session_state.bookmarks = []  # list[dict]

if "page" not in st.session_state:
    st.session_state.page = "landing"


def render_landing() -> None:
    st.markdown(
        """<style>
[data-testid="stAppViewBlockContainer"]{ padding: 0 !important; max-width: 100% !important; }
</style>""",
        unsafe_allow_html=True,
    )
    _lottie = _load_lottie_json(LOTTIE_PATH)
    if "landing_cta_ready" not in st.session_state:
        st.session_state.landing_cta_ready = False

    components.html("""
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/lucide-static@0.542.0/font/lucide.css">
    <link href="https://fonts.googleapis.com/css2?family=Pacifico&family=Inter:wght@500;700;800&display=swap" rel="stylesheet">
    <style>
    *{box-sizing:border-box;margin:0;padding:0;}
    body{background:transparent;font-family:Inter,system-ui,sans-serif;overflow:hidden;}
    .lp{
      display:flex;flex-direction:column;align-items:center;justify-content:center;
      min-height:140px;text-align:center;padding:28px 20px 12px;
      animation:lpFade 800ms ease;
    }
    @keyframes lpFade{from{opacity:0;transform:translateY(20px);}to{opacity:1;transform:translateY(0);}}
    .lp-badge{
      display:inline-flex;align-items:center;gap:6px;
      padding:7px 16px;border-radius:999px;
      background:rgba(0,89,163,0.08);
      border:1px solid rgba(0,89,163,0.18);
      font-weight:700;font-size:0.72rem;letter-spacing:0.12em;text-transform:uppercase;
      color:#0059A3;margin-bottom:16px;
    }
    .lp-badge i{font-size:13px;}
    .lp-title{
      font-family:Pacifico,serif;font-size:clamp(3.2rem,7vw,5.8rem);line-height:1.0;
      background:linear-gradient(135deg,#1a1a2e 0%,#3d2b1f 40%,#1a1a2e 100%);
      -webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;
    }
    .lp-sub{
      margin-top:10px;color:rgba(20,20,30,0.55);font-size:1.08rem;font-weight:500;
      max-width:440px;
    }
    .lp-features{
      display:flex;gap:10px;margin-top:20px;flex-wrap:wrap;justify-content:center;
    }
    .lp-feat{
      display:inline-flex;align-items:center;gap:6px;
      padding:8px 14px;border-radius:14px;
      background:rgba(255,255,255,0.55);backdrop-filter:blur(12px);
      border:1px solid rgba(255,255,255,0.50);
      font-weight:700;font-size:0.78rem;color:rgba(20,20,30,0.65);
      box-shadow:0 4px 16px rgba(12,12,20,0.04);
      transition:all 250ms ease;
    }
    .lp-feat:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(12,12,20,0.08);}
    .lp-feat i{font-size:15px;color:#0059A3;}
    </style>
    <div class="lp">
      <div class="lp-badge"><i class="lucide lucide-sparkles"></i> AI-Powered Travel</div>
      <div class="lp-title">SunSpot</div>
      <div class="lp-sub">Discover the perfect sunrise or sunset spot near you, powered by AI.</div>
      <div class="lp-features">
        <div class="lp-feat"><i class="lucide lucide-map-pin"></i> 3 Curated Spots</div>
        <div class="lp-feat"><i class="lucide lucide-camera"></i> Photo Gallery</div>
        <div class="lp-feat"><i class="lucide lucide-brain"></i> AI Extras</div>
        <div class="lp-feat"><i class="lucide lucide-calendar"></i> Calendar Sync</div>
      </div>
    </div>
    """, height=260)

    if _lottie:
        _render_lottie(_lottie, height=720)
    else:
        st.info("Place `Travel is fun.json` in the project root for the landing animation.")

    _l, cta_center, _r = st.columns([1, 2.2, 1])
    with cta_center:
        st.markdown('<div class="form-card" style="text-align:center;">', unsafe_allow_html=True)

        components.html("""
        <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/lucide-static@0.542.0/font/lucide.css">
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@600;700&display=swap" rel="stylesheet">
        <style>
        *{margin:0;padding:0;box-sizing:border-box;}
        body{background:transparent;font-family:Inter,sans-serif;}
        .cta-inner{text-align:center;padding:6px 0;}
        .cta-row{display:flex;gap:8px;justify-content:center;margin-bottom:12px;flex-wrap:wrap;}
        .cta-chip{
          display:inline-flex;align-items:center;gap:6px;
          padding:8px 14px;border-radius:12px;
          background:rgba(255,255,255,0.60);backdrop-filter:blur(8px);
          border:1px solid rgba(20,20,30,0.08);
          font-weight:700;font-size:0.78rem;color:rgba(20,20,30,0.62);
        }
        .cta-chip i{font-size:14px;color:#0059A3;}
        .cta-text{color:rgba(20,20,30,0.50);font-size:0.88rem;font-weight:500;}
        </style>
        <div class="cta-inner">
          <div class="cta-row">
            <div class="cta-chip"><i class="lucide lucide-globe"></i> Enter your city</div>
            <div class="cta-chip"><i class="lucide lucide-sunrise"></i> Pick an event</div>
            <div class="cta-chip"><i class="lucide lucide-heart"></i> Choose your vibe</div>
          </div>
          <div class="cta-text">Ready when you are</div>
        </div>
        """, height=80)

        if st.session_state.landing_cta_ready:
            if st.button("Find your spot", type="primary", use_container_width=True):
                st.session_state.page = "find"
                st.rerun()
        else:
            time.sleep(5)
            st.session_state.landing_cta_ready = True
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)


_WM_UA = {"User-Agent": "SunSpotApp/1.0 (student project)"}
_WIKI_API = "https://en.wikipedia.org/w/api.php"
_COMMONS_API = "https://commons.wikimedia.org/w/api.php"

_IMG_BLACKLIST = {"svg", "icon", "logo", "flag", "commons-logo", "ambox", "padlock",
                  "edit-clear", "question_book", "wiki", "symbol", "stub", "disambig"}


def _is_real_photo(title: str) -> bool:
    low = title.lower()
    return (
        low.endswith((".jpg", ".jpeg", ".png", ".webp"))
        and not any(bl in low for bl in _IMG_BLACKLIST)
    )


def _wiki_page_images(page_title: str, limit: int = 12) -> List[str]:
    """Get photo URLs from a Wikipedia article's image list."""
    try:
        r = requests.get(_WIKI_API, params={
            "action": "query", "titles": page_title,
            "prop": "images", "imlimit": 50, "format": "json"
        }, headers=_WM_UA, timeout=8)
        pages = r.json().get("query", {}).get("pages", {})
        files = []
        for p in pages.values():
            for im in p.get("images", []):
                t = im.get("title", "")
                if _is_real_photo(t):
                    files.append(t)
        if not files:
            return []
        r2 = requests.get(_WIKI_API, params={
            "action": "query", "titles": "|".join(files[:limit]),
            "prop": "imageinfo", "iiprop": "url|mime",
            "iiurlwidth": 800, "format": "json"
        }, headers=_WM_UA, timeout=8)
        urls = []
        for p in r2.json().get("query", {}).get("pages", {}).values():
            for info in p.get("imageinfo", []):
                mime = info.get("mime", "")
                if mime.startswith("image/") and "svg" not in mime:
                    urls.append(info.get("thumburl") or info.get("url"))
        return urls[:limit]
    except Exception:
        return []


def _commons_search(query: str, limit: int = 10) -> List[str]:
    """Search Wikimedia Commons for photos matching a query."""
    try:
        r = requests.get(_COMMONS_API, params={
            "action": "query", "generator": "search", "gsrnamespace": 6,
            "gsrsearch": query, "gsrlimit": limit,
            "prop": "imageinfo", "iiprop": "url|mime",
            "iiurlwidth": 800, "format": "json"
        }, headers=_WM_UA, timeout=10)
        pages = r.json().get("query", {}).get("pages", {})
        urls = []
        for p in pages.values():
            title = p.get("title", "")
            if not _is_real_photo(title):
                continue
            for info in p.get("imageinfo", []):
                mime = info.get("mime", "")
                if mime.startswith("image/") and "svg" not in mime:
                    urls.append(info.get("thumburl") or info.get("url"))
        return urls[:limit]
    except Exception:
        return []


def _wiki_search_page_images(query: str, limit: int = 12) -> List[str]:
    """Search Wikipedia for the best matching article, then grab its images."""
    try:
        r = requests.get(_WIKI_API, params={
            "action": "query", "list": "search",
            "srsearch": query, "srlimit": 3, "format": "json"
        }, headers=_WM_UA, timeout=8)
        titles = [s["title"] for s in r.json().get("query", {}).get("search", [])]
        for t in titles:
            imgs = _wiki_page_images(t, limit)
            if imgs:
                return imgs
    except Exception:
        pass
    return []


def _short_name(spot_name: str) -> str:
    """Extract the core place name by stripping parenthetical and generic suffixes."""
    name = spot_name.split("(")[0].split("/")[0].strip()
    for suffix in ("Viewing Platform", "Viewpoint", "Overlook", "Lookout",
                   "Observation Deck", "Rooftop", "Panoramic", "Platform",
                   "Trail Head", "Trailhead", "Parking"):
        if name.lower().endswith(suffix.lower()):
            name = name[:len(name) - len(suffix)].strip().rstrip("-–—")
    return name.strip()


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def get_spot_gallery(spot_name: str, location: str, event_type: str, limit: int = 6) -> List[str]:
    """Fetch real photos from Wikipedia + Wikimedia Commons using multiple query strategies."""
    urls: List[str] = []
    seen: set = set()
    short = _short_name(spot_name)

    def _add(results):
        if isinstance(results, str):
            results = [results]
        for u in results:
            if u and u not in seen:
                seen.add(u)
                urls.append(u)

    def _enough():
        return len(urls) >= limit

    strategies = [
        lambda: _wiki_page_images(spot_name),
        lambda: _commons_search(spot_name),
        lambda: _wiki_search_page_images(f"{spot_name} {location}"),
        lambda: _commons_search(f"{short} {location}") if short != spot_name else [],
        lambda: _wiki_page_images(short) if short != spot_name else [],
        lambda: _commons_search(short) if short != spot_name else [],
        lambda: _wiki_search_page_images(short) if short != spot_name else [],
        lambda: _wiki_page_images(location),
        lambda: _commons_search(location),
    ]

    for strategy in strategies:
        if _enough():
            break
        _add(strategy())

    return urls[:limit]


# ---------- Weather (Open-Meteo, free, no API key) ----------
@st.cache_data(ttl=3600, show_spinner=False)
def get_weather(lat: float, lon: float) -> Optional[Dict[str, Any]]:
    """Fetch current weather from Open-Meteo for a coordinate pair."""
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat, "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,cloud_cover",
                "timezone": "auto",
                "forecast_days": 1,
            },
            timeout=6,
        )
        if r.status_code == 200:
            data = r.json().get("current", {})
            return {
                "temp": data.get("temperature_2m"),
                "humidity": data.get("relative_humidity_2m"),
                "wind": data.get("wind_speed_10m"),
                "clouds": data.get("cloud_cover"),
                "code": data.get("weather_code", 0),
            }
    except Exception:
        pass
    return None


_WMO_ICONS = {
    0: ("Clear sky", "\u2600\ufe0f"),
    1: ("Mainly clear", "\U0001f324\ufe0f"),
    2: ("Partly cloudy", "\u26c5"),
    3: ("Overcast", "\u2601\ufe0f"),
    45: ("Foggy", "\U0001f32b\ufe0f"),
    48: ("Fog", "\U0001f32b\ufe0f"),
    51: ("Light drizzle", "\U0001f326\ufe0f"),
    53: ("Drizzle", "\U0001f326\ufe0f"),
    55: ("Dense drizzle", "\U0001f326\ufe0f"),
    61: ("Light rain", "\U0001f327\ufe0f"),
    63: ("Rain", "\U0001f327\ufe0f"),
    65: ("Heavy rain", "\U0001f327\ufe0f"),
    71: ("Light snow", "\u2744\ufe0f"),
    73: ("Snow", "\u2744\ufe0f"),
    75: ("Heavy snow", "\u2744\ufe0f"),
    80: ("Showers", "\U0001f326\ufe0f"),
    81: ("Showers", "\U0001f326\ufe0f"),
    82: ("Heavy showers", "\u26c8\ufe0f"),
    95: ("Thunderstorm", "\u26a1"),
    96: ("Thunderstorm + hail", "\u26a1"),
    99: ("Severe storm", "\u26a1"),
}


def _weather_label(code: int) -> Tuple[str, str]:
    return _WMO_ICONS.get(code, ("Unknown", "\U0001f321\ufe0f"))


def _weather_card_html(w: Dict[str, Any]) -> str:
    """Render a compact weather widget as HTML."""
    label, icon = _weather_label(w.get("code", 0))
    temp = w.get("temp", "?")
    humidity = w.get("humidity", "?")
    wind = w.get("wind", "?")
    clouds = w.get("clouds", "?")
    return f"""<div style="display:flex;align-items:center;gap:12px;padding:10px 14px;
        border-radius:14px;background:rgba(255,255,255,0.55);
        border:1px solid rgba(26,26,46,0.06);margin-top:8px;
        backdrop-filter:blur(8px);">
        <div style="font-size:1.8rem;line-height:1;">{icon}</div>
        <div style="flex:1;">
            <div style="font-weight:800;font-size:0.85rem;color:#1a1a2e;">{temp}\u00b0C \u00b7 {label}</div>
            <div style="font-size:0.72rem;color:rgba(26,26,46,0.50);font-weight:600;margin-top:2px;">
                \U0001f4a7 {humidity}% \u00b7 \U0001f32c\ufe0f {wind} km/h \u00b7 \u2601\ufe0f {clouds}%
            </div>
        </div>
    </div>"""


def _directions_url(lat: float, lon: float, name: str) -> str:
    """Build a Google Maps directions URL."""
    return f"https://www.google.com/maps/dir/?api=1&destination={lat},{lon}&travelmode=driving"


# ---------- Sunrise/Sunset visibility score ----------
def _visibility_score(w: Optional[Dict[str, Any]]) -> str:
    """Rate how good conditions are for viewing sunrise/sunset."""
    if not w:
        return "\u2753 Unknown"
    clouds = w.get("clouds", 50)
    code = w.get("code", 0)
    if code >= 61:
        return "\u274c Poor (rain expected)"
    if clouds <= 15:
        return "\u2b50 Perfect (clear sky)"
    if clouds <= 40:
        return "\u2705 Great (few clouds)"
    if clouds <= 65:
        return "\U0001f44d Good (partly cloudy)"
    return "\u26a0\ufe0f Fair (overcast)"


# ---------- Random "Surprise Me" locations ----------
_SURPRISE_CITIES = [
    "Santorini, Greece", "Bali, Indonesia", "Tromso, Norway",
    "Cape Town, South Africa", "Kyoto, Japan", "Reykjavik, Iceland",
    "Rio de Janeiro, Brazil", "Dubrovnik, Croatia", "Marrakech, Morocco",
    "Queenstown, New Zealand", "Havana, Cuba", "Edinburgh, Scotland",
    "Lisbon, Portugal", "Bruges, Belgium", "Hallstatt, Austria",
    "Cinque Terre, Italy", "Petra, Jordan", "Banff, Canada",
]


# ---------- Journey Planner (crucial new element) ----------
def generate_journey_plan(locations: List[Dict], event_type: str, user_loc: str, vibe: str) -> Optional[str]:
    """Use AI to create a full journey plan combining all found spots into one optimized itinerary."""
    spot_summaries = []
    for i, loc in enumerate(locations[:3]):
        name = loc.get("name", f"Spot {i+1}")
        ev_time = loc.get("event_time", "unknown")
        lat, lon = loc.get("lat"), loc.get("lon")
        weather = get_weather(float(lat), float(lon)) if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) else None
        weather_note = ""
        if weather:
            lbl, _ = _weather_label(weather.get("code", 0))
            weather_note = f", weather: {weather.get('temp')}°C {lbl}, clouds: {weather.get('clouds')}%"
        spot_summaries.append(f"  {i+1}. {name} ({ev_time}{weather_note})")

    spots_text = "\n".join(spot_summaries)
    prompt = (
        f"Create a concise, practical journey plan for visiting these {event_type.lower()} spots near {user_loc}.\n"
        f"Vibe: {vibe}.\n"
        f"Spots:\n{spots_text}\n\n"
        f"Include: optimal visit order, estimated travel time between spots, what to do at each stop, "
        f"and one local food/drink recommendation. Keep it under 200 words. "
        f"Use plain text, no markdown. Number each step."
    )
    return _ai_text(
        "You are a luxury travel concierge creating premium journey plans. Be specific and practical.",
        prompt,
    )


def _render_journey_planner(locations: List[Dict], event_type: str, user_loc: str, vibe: str) -> None:
    """Render the Journey Planner section below results."""
    st.markdown('<div style="height:18px;"></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="card" style="border-left:3px solid #0059A3;">',
        unsafe_allow_html=True,
    )
    st.markdown(
        """<div style="display:flex;align-items:center;gap:12px;margin-bottom:8px;">
  <div style="width:42px;height:42px;border-radius:14px;display:flex;align-items:center;justify-content:center;
    background:rgba(0,89,163,0.08);border:1px solid rgba(0,89,163,0.12);font-size:1.3rem;">
    \U0001f5fa\ufe0f
  </div>
  <div>
    <div style="font-weight:900;font-size:1.05rem;color:#1a1a2e;">Journey Planner</div>
    <div class="muted" style="font-size:0.78rem;">AI-optimized itinerary for all your spots</div>
  </div>
</div>""",
        unsafe_allow_html=True,
    )
    if st.button("\U0001f680 Generate journey plan", use_container_width=True, type="primary", key="journey_btn"):
        with st.spinner("\U0001f9ed Planning your perfect journey..."):
            plan = generate_journey_plan(locations, event_type, user_loc, vibe)
        if plan:
            st.session_state["journey_plan"] = plan
        else:
            st.error("Could not generate a plan. Please try again.")

    plan_text = st.session_state.get("journey_plan")
    if plan_text:
        st.markdown(
            f'<div style="margin-top:12px;padding:16px 18px;border-radius:14px;'
            f'background:rgba(255,255,255,0.5);border:1px solid rgba(26,26,46,0.05);'
            f'line-height:1.7;font-size:0.88rem;color:#1a1a2e;white-space:pre-wrap;">{plan_text}</div>',
            unsafe_allow_html=True,
        )

        timeline_items = []
        for loc in locations[:3]:
            name = loc.get("name", "Spot")
            lat, lon = loc.get("lat"), loc.get("lon")
            ev_time = loc.get("event_time", "")
            timeline_items.append({"name": name, "time": ev_time, "lat": lat, "lon": lon})

        if timeline_items:
            nodes_html = ""
            for idx, item in enumerate(timeline_items):
                is_last = idx == len(timeline_items) - 1
                line_style = "display:none;" if is_last else ""
                nodes_html += f"""
                <div style="display:flex;gap:14px;align-items:flex-start;">
                  <div style="display:flex;flex-direction:column;align-items:center;">
                    <div style="width:14px;height:14px;border-radius:50%;background:#0059A3;border:3px solid rgba(0,89,163,0.20);flex-shrink:0;"></div>
                    <div style="width:2px;flex:1;min-height:28px;background:linear-gradient(180deg,#0059A3,rgba(0,89,163,0.10));{line_style}"></div>
                  </div>
                  <div style="padding-bottom:16px;">
                    <div style="font-weight:800;font-size:0.82rem;color:#1a1a2e;">{item["name"]}</div>
                    <div style="font-size:0.72rem;color:rgba(26,26,46,0.50);font-weight:600;margin-top:2px;">\u23f0 {item["time"]}</div>
                  </div>
                </div>"""

            st.markdown(
                f'<div style="margin-top:14px;padding:14px 16px;border-radius:14px;'
                f'background:rgba(0,89,163,0.03);border:1px solid rgba(0,89,163,0.06);">'
                f'<div class="smallcaps" style="margin-bottom:10px;">\U0001f4cd Timeline</div>'
                f'{nodes_html}</div>',
                unsafe_allow_html=True,
            )

    st.markdown("</div>", unsafe_allow_html=True)


# ---------- AI helpers for "extras" (photo tips, packing list, plan, story) ----------
EXTRAS_LABELS = {
    "photo": "\U0001f4f7  Photo tips",
    "pack": "\U0001f392  What to bring",
    "plan": "\U0001f552  2-hour plan",
    "story": "\U0001f4d6  A short story",
}


def _ai_text(system_role: str, user_prompt: str) -> Optional[str]:
    """Plain text AI call. Tries LTS proxy first, then OpenAI."""
    proxy = _try_get_lts_proxy()
    if proxy is not None:
        try:
            ans = proxy.get_answer(system_role, user_prompt)
            if isinstance(ans, str) and ans.strip():
                return ans.strip()
        except Exception:
            pass
    client = _try_get_openai_client()
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=st.secrets.get("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": system_role},
                {"role": "user", "content": user_prompt},
            ],
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception:
        return None


def get_spot_extra(spot_name: str, location: str, event_type: str, vibe: str, kind: str) -> str:
    """Cached AI text for a (spot, kind) pair."""
    cache: Dict[str, str] = st.session_state.setdefault("spot_extras", {})
    cache_key = f"{kind}|{spot_name}|{event_type}|{vibe}"
    if cache_key in cache:
        return cache[cache_key]

    system_role = "You are a concise, friendly travel assistant. Plain text only, max 120 words. No markdown headings."
    if kind == "photo":
        prompt = (
            f"Give 3 specific photography tips for shooting the {event_type.lower()} at "
            f"{spot_name} (near {location}). Cover camera/phone settings, framing, and a small pro tip."
        )
    elif kind == "pack":
        prompt = (
            f"Suggest a short packing list (5-7 items) for going to {spot_name} (near {location}) "
            f"for the {event_type.lower()}, with a {vibe.lower()} vibe. Keep it practical and brief."
        )
    elif kind == "plan":
        prompt = (
            f"Write a simple 2-hour mini-plan around the {event_type.lower()} at {spot_name} "
            f"(near {location}) with a {vibe.lower()} vibe. Use 4 short bullet lines (no markdown), each starting with a time."
        )
    else:  # story
        prompt = (
            f"Write a short, atmospheric 3-sentence story about watching the {event_type.lower()} "
            f"at {spot_name} near {location}, in a {vibe.lower()} mood. Evocative, no clichés."
        )

    text = _ai_text(system_role, prompt) or "AI is taking a break — try again in a moment."
    cache[cache_key] = text
    return text


# ---------- Top nav ----------
NAV = [
    ("find", "Search", "lucide-search"),
    ("saved", "Saved", "lucide-bookmark"),
    ("camera", "Camera", "lucide-camera"),
    ("about", "About", "lucide-info"),
]


def render_top_nav() -> None:
    active = st.session_state.get("page", "find")

    st.markdown('<div class="nav-bar">', unsafe_allow_html=True)

    brand_col, nav_col = st.columns([1.3, 2.5])
    with brand_col:
        st.markdown(
            '<div style="display:flex;align-items:center;gap:10px;padding:6px 0;">'
            '<div style="width:8px;height:8px;border-radius:50%;background:#0059A3;"></div>'
            '<span style="font-family:Pacifico,serif;font-size:1.45rem;color:#1a1a2e;">SunSpot</span>'
            '</div>',
            unsafe_allow_html=True,
        )
    with nav_col:
        cols = st.columns(len(NAV))
        for i, (key, label, icon) in enumerate(NAV):
            with cols[i]:
                is_active = key == active
                btn_label = f"{label}" if not is_active else f"\u2022 {label}"
                if st.button(btn_label, key=f"nav_{key}", use_container_width=True,
                             type="primary" if is_active else "secondary"):
                    st.session_state.page = key
                    st.rerun()

    st.markdown('</div>', unsafe_allow_html=True)




# ---------- Page sections ----------
def _visit_card_html(
    index: int,
    event_type: str,
    name: str,
    description: str,
    event_time: str,
    arrival_time: str,
    coords: str,
    vibe: str,
    gallery_urls: List[str],
) -> str:
    safe_desc = description.replace("<", "&lt;").replace(">", "&gt;")
    icon_main = "lucide-sunrise" if event_type.lower() == "sunrise" else "lucide-sunset"
    grad_from = "#0059A3" if event_type.lower() == "sunrise" else "#7B2FF7"
    grad_to = "#40AFFF" if event_type.lower() == "sunrise" else "#C084FC"

    gallery_html = ""
    for j, url in enumerate(gallery_urls[:6]):
        gallery_html += f'<img class="gi" src="{url}" alt="Photo {j+1}" loading="lazy" />\n'

    return f"""
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/lucide-static@0.542.0/font/lucide.css">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{background:transparent;font-family:Inter,system-ui,sans-serif;}}
.vc-wrap{{perspective:1400px;width:100%;}}
.vc-card{{
  position:relative;width:100%;height:530px;transform-style:preserve-3d;
  transition:transform 800ms cubic-bezier(.25,.8,.25,1);cursor:pointer;
}}
.vc-wrap.flipped .vc-card{{transform:rotateY(180deg);}}
.face{{
  position:absolute;inset:0;backface-visibility:hidden;border-radius:24px;overflow:hidden;
  background:rgba(255,255,255,0.72);
  backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px);
  border:1px solid rgba(255,255,255,0.55);
  box-shadow:0 20px 60px rgba(12,12,20,0.08),0 1px 3px rgba(12,12,20,0.05);
}}
.vc-wrap:not(.flipped):hover .face{{
  box-shadow:0 28px 70px rgba(12,12,20,0.14),0 1px 3px rgba(12,12,20,0.06);
  transform:translateY(-4px);
  transition:all 350ms cubic-bezier(.25,.8,.25,1);
}}

/* FRONT */
.ft{{
  height:170px;position:relative;overflow:hidden;
  background:linear-gradient(135deg,{grad_from}18,{grad_to}12);
}}
.ft::before{{
  content:"";position:absolute;inset:0;
  background:radial-gradient(circle at 50% 80%,rgba(255,255,255,0.25),transparent 70%);
}}
.ft-icon{{
  position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);
  font-size:72px;color:{grad_from};opacity:0.70;
  filter:drop-shadow(0 4px 12px rgba(0,0,0,0.08));
  animation:iconFloat 4s ease-in-out infinite;
}}
@keyframes iconFloat{{
  0%,100%{{transform:translate(-50%,-50%) translateY(0);}}
  50%{{transform:translate(-50%,-50%) translateY(-8px);}}
}}
.ft-badge{{
  position:absolute;top:14px;right:14px;
  background:rgba(255,255,255,0.85);backdrop-filter:blur(10px);
  color:rgba(20,20,30,0.82);border-radius:999px;padding:6px 12px;
  font:700 0.68rem Inter,sans-serif;border:1px solid rgba(255,255,255,0.60);
  display:flex;align-items:center;gap:5px;
  box-shadow:0 4px 16px rgba(0,0,0,0.06);
}}
.ft-badge i{{font-size:12px;color:{grad_from};}}
.ft-num{{
  position:absolute;top:14px;left:14px;
  width:30px;height:30px;border-radius:10px;
  background:rgba(255,255,255,0.80);backdrop-filter:blur(8px);
  border:1px solid rgba(255,255,255,0.60);
  display:flex;align-items:center;justify-content:center;
  font:800 0.82rem Inter,sans-serif;color:rgba(20,20,30,0.70);
  box-shadow:0 4px 12px rgba(0,0,0,0.05);
}}

.fb{{padding:16px 18px 12px;}}
.fb-name{{font:900 1.1rem/1.25 Inter,sans-serif;color:rgba(20,20,30,0.90);margin-bottom:8px;}}
.fb-desc{{
  font:500 0.84rem/1.5 Inter,sans-serif;color:rgba(20,20,30,0.58);
  min-height:48px;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;
}}
.pills{{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px;}}
.pl{{
  display:inline-flex;gap:5px;align-items:center;border-radius:12px;padding:6px 10px;
  background:rgba(255,255,255,0.65);backdrop-filter:blur(6px);
  border:1px solid rgba(20,20,30,0.06);
  color:rgba(20,20,30,0.68);font:700 0.68rem Inter,sans-serif;
  transition:all 200ms ease;
}}
.pl:hover{{background:rgba(255,255,255,0.90);transform:translateY(-1px);}}
.pl i{{font-size:12px;}}
.pl-accent{{
  background:linear-gradient(135deg,{grad_from}18,{grad_to}14);
  color:#0059A3;border-color:rgba(0,89,163,0.25);
}}
.pl-accent i{{color:#0059A3;}}
.hint{{
  margin-top:12px;text-align:center;font:700 0.68rem Inter,sans-serif;
  color:rgba(20,20,30,0.35);display:flex;align-items:center;justify-content:center;gap:5px;
  animation:hintPulse 3s ease-in-out infinite;
}}
@keyframes hintPulse{{0%,100%{{opacity:0.5;}}50%{{opacity:1;}}}}
.hint i{{font-size:12px;}}

/* BACK */
.back{{transform:rotateY(180deg);padding:16px;display:flex;flex-direction:column;}}
.bk-title{{
  font:800 0.95rem Inter,sans-serif;color:rgba(20,20,30,0.88);margin-bottom:10px;
  display:flex;align-items:center;gap:7px;
}}
.bk-title i{{font-size:16px;color:{grad_from};}}
.gal{{
  display:grid;grid-template-columns:1fr 1fr;gap:8px;flex:1;overflow-y:auto;
  border-radius:16px;
}}
.gi{{
  width:100%;height:138px;object-fit:cover;border-radius:14px;
  border:1px solid rgba(20,20,30,0.06);display:block;
  transition:all 300ms ease;
}}
.gi:hover{{transform:scale(1.03);box-shadow:0 8px 24px rgba(0,0,0,0.12);}}
.bk-hint{{
  margin-top:10px;text-align:center;font:700 0.68rem Inter,sans-serif;
  color:rgba(20,20,30,0.35);display:flex;align-items:center;justify-content:center;gap:5px;
}}
.bk-hint i{{font-size:12px;}}
</style>

<div class="vc-wrap" id="vcWrap{index}">
  <div class="vc-card">
    <div class="face">
      <div class="ft">
        <div class="ft-num">{index + 1}</div>
        <i class="lucide {icon_main} ft-icon"></i>
        <div class="ft-badge"><i class="lucide lucide-sparkles"></i>{vibe}</div>
      </div>
      <div class="fb">
        <div class="fb-name">{name}</div>
        <div class="fb-desc">{safe_desc}</div>
        <div class="pills">
          <span class="pl pl-accent"><i class="lucide lucide-clock-3"></i>{event_time}</span>
          <span class="pl"><i class="lucide lucide-navigation"></i>{arrival_time}</span>
          <span class="pl"><i class="lucide lucide-map-pin"></i>{coords}</span>
        </div>
        <div class="hint"><i class="lucide lucide-mouse-pointer-click"></i>Click to see photos</div>
      </div>
    </div>
    <div class="face back">
      <div class="bk-title"><i class="lucide lucide-images"></i>{name}</div>
      <div class="gal">{gallery_html}</div>
      <div class="bk-hint"><i class="lucide lucide-rotate-ccw"></i>Click to flip back</div>
    </div>
  </div>
</div>
<script>
(function(){{
  const w=document.getElementById('vcWrap{index}');
  if(!w)return;
  w.addEventListener('click',()=>w.classList.toggle('flipped'));
}})();
</script>
"""


def _render_search_form() -> None:
    st.markdown(
        """
<div class="page-header">
  <div class="ph-icon">🧭</div>
  <div class="ph-title">Find your spot</div>
  <div class="ph-sub">Tell us your city, mood, and the moment &mdash; AI picks 3 perfect spots.</div>
  <hr class="accent-divider">
</div>
""",
        unsafe_allow_html=True,
    )
    form_col_left, form_col_center, form_col_right = st.columns([1, 2, 1])
    with form_col_center:
        st.markdown('<div class="form-card">', unsafe_allow_html=True)
        with st.form("search_form", clear_on_submit=False):
            st.markdown('<div class="smallcaps" style="margin: 2px 0 6px 2px;">Your location</div>', unsafe_allow_html=True)
            user_loc = st.text_input(
                "Your location",
                value=st.session_state.get("last_loc", ""),
                placeholder="e.g. Luxembourg City",
                label_visibility="collapsed",
            )

            st.markdown('<div class="smallcaps" style="margin: 12px 0 6px 2px;">Event</div>', unsafe_allow_html=True)
            event_choice = st.radio(
                "Event",
                ["Sunrise 🌅", "Sunset 🌇"],
                horizontal=True,
                label_visibility="collapsed",
                index=0 if st.session_state.get("event_type", "Sunrise") == "Sunrise" else 1,
            )

            st.markdown('<div class="smallcaps" style="margin: 12px 0 6px 2px;">Vibe</div>', unsafe_allow_html=True)
            vibe = st.radio(
                "Vibe",
                ["Romantic 💞", "Solo 🧘", "Adventure 🥾", "Family 👨‍👩‍👧"],
                horizontal=True,
                label_visibility="collapsed",
                index=["Romantic", "Solo", "Adventure", "Family"].index(
                    st.session_state.get("vibe", "Romantic")
                ),
            )

            st.markdown('<div style="height: 8px"></div>', unsafe_allow_html=True)
            submitted = st.form_submit_button("Find spots", type="primary", use_container_width=True)

        event_type = "Sunrise" if "Sunrise" in event_choice else "Sunset"
        vibe_clean = vibe.split(" ")[0]

        if submitted:
            if not user_loc.strip():
                st.warning("Please enter a location first.")
            else:
                st.session_state["last_loc"] = user_loc.strip()
                st.session_state["event_type"] = event_type
                st.session_state["vibe"] = vibe_clean
                st.session_state["spot_extras"] = {}  # reset cache for a new search
                with st.spinner("Finding the best spots..."):
                    data, provider = get_sun_locations(user_loc.strip(), event_type)

                if data and isinstance(data, dict) and "locations" in data and isinstance(data["locations"], list):
                    st.session_state["last_search"] = data["locations"]
                    st.toast(f"Results ready ({provider}).")
                else:
                    st.error("I couldn’t read the AI response. Try again in a moment.")
        st.markdown("</div>", unsafe_allow_html=True)


def _render_results() -> None:
    locations: List[Dict[str, Any]] = st.session_state.get("last_search", [])
    if not locations:
        st.markdown(
            """<div class="card" style="text-align:center;padding:36px 20px;max-width:680px;margin:18px auto 0 auto;">
  <div style="font-size:2.4rem;margin-bottom:10px;">\U0001f305</div>
  <div style="font-weight:900;font-size:1.08rem;color:#1a1a2e;margin-bottom:6px;">Ready to discover?</div>
  <div class="muted" style="font-size:0.88rem;max-width:400px;margin:0 auto 16px auto;line-height:1.6;">
    Enter your city above, choose sunrise or sunset, pick your vibe, and we'll find 3 perfect spots with live weather, photos, and AI insights.
  </div>
  <div style="display:flex;justify-content:center;gap:10px;flex-wrap:wrap;">
    <span style="display:inline-flex;align-items:center;gap:5px;padding:6px 14px;border-radius:12px;
      background:rgba(0,89,163,0.05);border:1px solid rgba(0,89,163,0.08);
      font:700 0.72rem Inter,sans-serif;color:#0059A3;">
      \u2600\ufe0f Weather
    </span>
    <span style="display:inline-flex;align-items:center;gap:5px;padding:6px 14px;border-radius:12px;
      background:rgba(0,89,163,0.05);border:1px solid rgba(0,89,163,0.08);
      font:700 0.72rem Inter,sans-serif;color:#0059A3;">
      \U0001f4f7 Photos
    </span>
    <span style="display:inline-flex;align-items:center;gap:5px;padding:6px 14px;border-radius:12px;
      background:rgba(0,89,163,0.05);border:1px solid rgba(0,89,163,0.08);
      font:700 0.72rem Inter,sans-serif;color:#0059A3;">
      \U0001f9e0 AI Extras
    </span>
    <span style="display:inline-flex;align-items:center;gap:5px;padding:6px 14px;border-radius:12px;
      background:rgba(0,89,163,0.05);border:1px solid rgba(0,89,163,0.08);
      font:700 0.72rem Inter,sans-serif;color:#0059A3;">
      \U0001f5fa Journey Plan
    </span>
  </div>
</div>""",
            unsafe_allow_html=True,
        )
        return

    event_type = st.session_state.get("event_type", "Sunrise")
    vibe = st.session_state.get("vibe", "Romantic")
    user_loc = st.session_state.get("last_loc", "")

    for loc in locations:
        if isinstance(loc, dict):
            loc["arrival_time"] = _ensure_arrival_time(
                str(loc.get("event_time", "")), loc.get("arrival_time")
            )

    st.markdown(
        '<div class="section-title">\U0001f4cd Your spots</div>',
        unsafe_allow_html=True,
    )

    # --- Compare toggle ---
    with st.expander("\U0001f4ca Compare all spots side by side"):
        compare_data = []
        for loc in locations[:3]:
            lat, lon = loc.get("lat"), loc.get("lon")
            w = None
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                w = get_weather(float(lat), float(lon))
            label, icon_em = _weather_label(w.get("code", 0)) if w else ("Unknown", "\u2753")
            vis = _visibility_score(w) if w else "\u2753 Unknown"
            compare_data.append({
                "Spot": loc.get("name", "?"),
                "Event time": loc.get("event_time", "\u2014"),
                "Arrive by": loc.get("arrival_time", "\u2014"),
                "Temp": f"{w['temp']}\u00b0C" if w and w.get("temp") is not None else "\u2014",
                "Weather": f"{icon_em} {label}",
                "Clouds": f"{w['clouds']}%" if w and w.get("clouds") is not None else "\u2014",
                "Wind": f"{w['wind']} km/h" if w and w.get("wind") is not None else "\u2014",
                "Visibility": vis,
            })
        if compare_data:
            st.dataframe(
                pd.DataFrame(compare_data).set_index("Spot"),
                use_container_width=True,
            )

    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.markdown(
        '<div class="smallcaps">\U0001f5fa Map</div>',
        unsafe_allow_html=True,
    )
    try:
        map_data = pd.DataFrame(
            [(float(loc["lat"]), float(loc["lon"])) for loc in locations if "lat" in loc and "lon" in loc],
            columns=["lat", "lon"],
        )
        st.map(map_data)
    except Exception:
        st.info("Map could not be rendered (missing or invalid coordinates).")
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
    cards = st.columns(min(3, len(locations)))
    for i, loc in enumerate(locations[:3]):
        with cards[i]:
            name = str(loc.get("name", f"Spot {i+1}"))
            description = str(loc.get("description", ""))
            event_time = str(loc.get("event_time", ""))
            arrival_time = str(loc.get("arrival_time", ""))
            lat = loc.get("lat")
            lon = loc.get("lon")

            coords = (
                f"{float(lat):.3f}, {float(lon):.3f}"
                if isinstance(lat, (int, float)) and isinstance(lon, (int, float))
                else "—"
            )
            gallery_urls = get_spot_gallery(name, user_loc, event_type, limit=6)

            components.html(
                _visit_card_html(
                    index=i,
                    event_type=event_type,
                    name=name,
                    description=description,
                    event_time=event_time or "—",
                    arrival_time=arrival_time or "—",
                    coords=coords,
                    vibe=vibe,
                    gallery_urls=gallery_urls,
                ),
                height=560,
                scrolling=False,
            )

            # --- Weather widget ---
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                weather = get_weather(float(lat), float(lon))
                if weather:
                    vis = _visibility_score(weather)
                    st.markdown(_weather_card_html(weather), unsafe_allow_html=True)
                    st.markdown(
                        f'<div style="padding:6px 14px;border-radius:10px;margin-top:6px;'
                        f'background:rgba(255,255,255,0.50);border:1px solid rgba(26,26,46,0.05);'
                        f'font:700 0.75rem Inter,sans-serif;color:rgba(26,26,46,0.70);">'
                        f'Visibility: {vis}</div>',
                        unsafe_allow_html=True,
                    )

            st.markdown('<div style="height:8px;"></div>', unsafe_allow_html=True)

            # --- Action buttons row ---
            btn1, btn2, btn3 = st.columns(3)
            with btn1:
                if st.button("\u2764\ufe0f Save", key=f"save_{i}", use_container_width=True):
                    entry = {
                        "name": name,
                        "description": description,
                        "event_type": event_type,
                        "event_time": event_time,
                        "arrival_time": arrival_time,
                        "lat": lat,
                        "lon": lon,
                        "vibe": vibe,
                    }
                    if entry not in st.session_state.bookmarks:
                        st.session_state.bookmarks.append(entry)
                        st.toast(f"\u2728 Saved {name}!")
            with btn2:
                if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                    st.link_button(
                        "\U0001f9ed Directions",
                        _directions_url(float(lat), float(lon), name),
                        use_container_width=True,
                    )
            with btn3:
                safe_name = "".join(
                    [ch for ch in name if ch.isalnum() or ch in (" ", "-", "_")]
                ).strip().replace(" ", "+")
                gcal_link = (
                    "https://calendar.google.com/calendar/r/eventaction"
                    f"?text=Watch+{event_type}+at+{safe_name}"
                    f"&details=Arrive+by+{arrival_time}"
                )
                st.link_button("\U0001f4c5 Calendar", gcal_link, use_container_width=True)

            # --- Share button ---
            share_text = f"Check out {name} for {event_type.lower()} near {user_loc}!"
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                share_text += f" https://www.google.com/maps/@{lat},{lon},15z"
            if st.button(f"\U0001f517 Share spot", key=f"share_{i}", use_container_width=True):
                st.code(share_text, language=None)
                st.toast("Copy the text above to share!")

            # --- AI extras ---
            with st.expander("\u2728 AI extras"):
                extra_kind = st.selectbox(
                    "Choose a feature",
                    list(EXTRAS_LABELS.keys()),
                    format_func=lambda k: EXTRAS_LABELS[k],
                    key=f"extra_kind_{i}",
                    label_visibility="collapsed",
                )
                if st.button("\U0001f9e0 Generate", key=f"gen_{i}", use_container_width=True, type="primary"):
                    with st.spinner("\u2728 Thinking..."):
                        text = get_spot_extra(name, user_loc, event_type, vibe, extra_kind)
                    st.session_state[f"extra_text_{i}_{extra_kind}"] = text
                text = st.session_state.get(f"extra_text_{i}_{extra_kind}")
                if text:
                    st.markdown(
                        f'<div class="card" style="margin-top:8px;padding:14px 16px;">'
                        f'<div class="muted" style="white-space:pre-wrap;line-height:1.6;">{text}</div></div>',
                        unsafe_allow_html=True,
                    )

    # Journey Planner — the crucial new element
    if len(locations) >= 2:
        _render_journey_planner(locations[:3], event_type, user_loc, vibe)


def render_find_page() -> None:
    st.markdown('<div class="sunchaser-wrap">', unsafe_allow_html=True)
    _render_search_form()

    # Surprise Me button
    _sl, surprise_center, _sr = st.columns([1, 2, 1])
    with surprise_center:
        st.markdown('<div style="height:6px;"></div>', unsafe_allow_html=True)
        if st.button("\U0001f3b2  Surprise me! (random destination)", use_container_width=True):
            random_city = random.choice(_SURPRISE_CITIES)
            random_event = random.choice(["Sunrise", "Sunset"])
            random_vibe = random.choice(["Romantic", "Solo", "Adventure", "Family"])
            st.session_state["last_loc"] = random_city
            st.session_state["event_type"] = random_event
            st.session_state["vibe"] = random_vibe
            st.session_state["spot_extras"] = {}
            with st.spinner(f"\U0001f30d Finding spots in {random_city}..."):
                data, provider = get_sun_locations(random_city, random_event)
            if data and isinstance(data, dict) and "locations" in data:
                st.session_state["last_search"] = data["locations"]
                st.toast(f"\u2728 {random_city} \u2014 {random_event} \u2014 {random_vibe}!")
                st.rerun()
            else:
                st.error("Could not fetch results. Try again!")

    _render_results()
    st.markdown("</div>", unsafe_allow_html=True)


def render_saved_page() -> None:
    st.markdown('<div class="sunchaser-wrap">', unsafe_allow_html=True)
    st.markdown(
        """
<div class="page-header">
  <div class="ph-icon">\U0001f516</div>
  <div class="ph-title">Saved spots</div>
  <div class="ph-sub">Your personal collection of sunrise &amp; sunset destinations.</div>
  <hr class="accent-divider">
</div>
""",
        unsafe_allow_html=True,
    )

    bms = st.session_state.get("bookmarks", [])
    if not bms:
        st.markdown(
            '<div class="card" style="text-align:center;padding:40px 20px;">'
            '<div style="font-size:2.8rem;margin-bottom:12px;">\U0001f516</div>'
            '<div style="font-weight:800;font-size:1.05rem;color:#1a1a2e;margin-bottom:6px;">No saved spots yet</div>'
            '<div class="muted" style="font-size:0.90rem;max-width:320px;margin:0 auto;">'
            'Search for spots and tap <b>\u2764\ufe0f Save</b> to build your collection.</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="smallcaps" style="margin-bottom:10px;">'
            f'{len(bms)} spot{"s" if len(bms) != 1 else ""} saved</div>',
            unsafe_allow_html=True,
        )
        cols = st.columns(2)
        for idx, bm in enumerate(bms):
            with cols[idx % 2]:
                ev = bm.get("event_type", "Sunrise")
                ev_emoji = "\U0001f305" if ev.lower() == "sunrise" else "\U0001f307"
                desc = bm.get("description", "")
                desc_html = f'<div class="muted" style="font-size:0.82rem;margin-top:4px;line-height:1.45;">{desc}</div>' if desc else ""
                lat = bm.get("lat")
                lon = bm.get("lon")

                st.markdown(
                    f'<div class="card" style="margin-bottom:4px;">',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f"""<div style="display:flex;align-items:flex-start;gap:12px;">
  <div style="width:42px;height:42px;border-radius:14px;display:flex;align-items:center;justify-content:center;
    background:rgba(0,89,163,0.08);border:1px solid rgba(0,89,163,0.10);flex-shrink:0;font-size:1.3rem;">
    {ev_emoji}
  </div>
  <div style="flex:1;min-width:0;">
    <div class="smallcaps">{ev} \u00b7 {bm.get("vibe", "")}</div>
    <div style="font-weight:900;font-size:1.02rem;color:#1a1a2e;margin:3px 0;">{bm.get("name", "(unknown)")}</div>
    {desc_html}
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
      <span style="display:inline-flex;align-items:center;gap:4px;padding:4px 10px;border-radius:8px;
        background:rgba(0,89,163,0.06);border:1px solid rgba(0,89,163,0.08);
        font:700 0.68rem Inter,sans-serif;color:#0059A3;">
        \u23f0 {bm.get("event_time", "\u2014")}
      </span>
      <span style="display:inline-flex;align-items:center;gap:4px;padding:4px 10px;border-radius:8px;
        background:rgba(255,255,255,0.60);border:1px solid rgba(26,26,46,0.06);
        font:700 0.68rem Inter,sans-serif;color:rgba(26,26,46,0.60);">
        \U0001f6b6 Arrive {bm.get("arrival_time", "\u2014")}
      </span>
    </div>
  </div>
</div>""",
                    unsafe_allow_html=True,
                )
                b1, b2, b3 = st.columns(3)
                with b1:
                    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                        st.link_button("\U0001f9ed Directions", _directions_url(float(lat), float(lon), bm.get("name", "")), use_container_width=True)
                with b2:
                    safe = "".join([ch for ch in bm.get("name", "") if ch.isalnum() or ch in (" ", "-", "_")]).strip().replace(" ", "+")
                    gcal = f"https://calendar.google.com/calendar/r/eventaction?text=Watch+{ev}+at+{safe}&details=Arrive+by+{bm.get('arrival_time', '')}"
                    st.link_button("\U0001f4c5 Calendar", gcal, use_container_width=True)
                with b3:
                    if st.button("\U0001f5d1\ufe0f Remove", key=f"rm_{idx}", use_container_width=True):
                        st.session_state.bookmarks.pop(idx)
                        st.rerun()
                st.markdown("</div>", unsafe_allow_html=True)

    # Saved spots map
    map_bms = [b for b in bms if isinstance(b.get("lat"), (int, float)) and isinstance(b.get("lon"), (int, float))]
    if map_bms:
        st.markdown('<div style="height:14px;"></div>', unsafe_allow_html=True)
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown('<div class="smallcaps">\U0001f5fa Your spots on the map</div>', unsafe_allow_html=True)
        st.map(pd.DataFrame([(float(b["lat"]), float(b["lon"])) for b in map_bms], columns=["lat", "lon"]))
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)



def render_camera_page() -> None:
    st.markdown('<div class="sunchaser-wrap">', unsafe_allow_html=True)
    st.markdown(
        """
<div class="page-header">
  <div class="ph-icon">\U0001f4f7</div>
  <div class="ph-title">Your gallery</div>
  <div class="ph-sub">Snap a photo and browse your SunSpot memories.</div>
  <hr class="accent-divider">
</div>
""",
        unsafe_allow_html=True,
    )

    cap_col, gallery_col = st.columns([1, 1])

    with cap_col:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="smallcaps" style="margin-bottom:8px;">\U0001f4f8 Capture</div>',
            unsafe_allow_html=True,
        )
        picture = st.camera_input("Take a picture", label_visibility="collapsed")
        if picture:
            st.image(picture, caption=None)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_name = f"sunspot_{ts}.jpg"
            with open(out_name, "wb") as f:
                f.write(picture.getbuffer())
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:6px;margin-top:8px;'
                f'padding:10px 14px;border-radius:14px;background:rgba(74,222,128,0.12);'
                f'border:1px solid rgba(74,222,128,0.25);font:700 0.85rem Inter,sans-serif;color:#166534;">'
                f'\u2705 Saved as {out_name}</div>',
                unsafe_allow_html=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)

    with gallery_col:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="smallcaps" style="margin-bottom:8px;">\U0001f5bc\ufe0f Your photos</div>',
            unsafe_allow_html=True,
        )
        import glob as _glob
        saved_photos = sorted(_glob.glob("sunspot_*.jpg"), reverse=True)
        if saved_photos:
            st.markdown(
                f'<div style="font-weight:700;font-size:0.82rem;color:rgba(26,26,46,0.60);margin-bottom:10px;">'
                f'{len(saved_photos)} photo{"s" if len(saved_photos) != 1 else ""} captured</div>',
                unsafe_allow_html=True,
            )
            photo_cols = st.columns(3)
            for pidx, photo_path in enumerate(saved_photos[:9]):
                with photo_cols[pidx % 3]:
                    try:
                        st.image(photo_path, use_container_width=True)
                    except Exception:
                        st.caption(photo_path)
            if len(saved_photos) > 9:
                st.markdown(
                    f'<div class="muted" style="text-align:center;font-size:0.78rem;margin-top:6px;">'
                    f'+ {len(saved_photos) - 9} more photos</div>',
                    unsafe_allow_html=True,
                )
        else:
            st.markdown(
                '<div style="text-align:center;padding:30px 10px;">'
                '<div style="font-size:2rem;margin-bottom:8px;">\U0001f4f7</div>'
                '<div class="muted" style="font-size:0.85rem;">No photos yet. Take your first one!</div>'
                '</div>',
                unsafe_allow_html=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)


def render_about_page() -> None:
    st.markdown('<div class="sunchaser-wrap">', unsafe_allow_html=True)
    st.markdown(
        """
<div class="page-header">
  <div class="ph-icon">ℹ️</div>
  <div class="ph-title">About SunSpot</div>
  <div class="ph-sub">Your AI-powered sunrise &amp; sunset companion.</div>
  <hr class="accent-divider">
</div>
""",
        unsafe_allow_html=True,
    )

    components.html("""
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/lucide-static@0.542.0/font/lucide.css">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@500;600;700;800;900&display=swap" rel="stylesheet">
    <style>
    *{box-sizing:border-box;margin:0;padding:0;}
    body{background:transparent;font-family:Inter,system-ui,sans-serif;}
    .about-wrap{max-width:720px;margin:0 auto;animation:aFade 600ms ease;}
    @keyframes aFade{from{opacity:0;transform:translateY(16px);}to{opacity:1;transform:translateY(0);}}
    .about-card{
      padding:28px 24px;border-radius:24px;
      background:rgba(255,255,255,0.65);backdrop-filter:blur(20px);
      border:1px solid rgba(255,255,255,0.50);
      box-shadow:0 16px 48px rgba(12,12,20,0.07);
      margin-bottom:16px;
    }
    .about-card p{color:rgba(20,20,30,0.68);font-size:0.95rem;line-height:1.65;margin-bottom:10px;font-weight:500;}
    .feat-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:18px;}
    .feat-item{
      display:flex;align-items:center;gap:10px;
      padding:14px 16px;border-radius:16px;
      background:rgba(255,255,255,0.55);backdrop-filter:blur(8px);
      border:1px solid rgba(20,20,30,0.05);
      transition:all 250ms ease;
    }
    .feat-item:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(12,12,20,0.08);}
    .feat-icon{
      width:38px;height:38px;border-radius:12px;display:flex;align-items:center;justify-content:center;
      background:linear-gradient(135deg,rgba(0,89,163,0.10),rgba(0,122,255,0.08));
      flex-shrink:0;
    }
    .feat-icon i{font-size:18px;color:#0059A3;}
    .feat-text{font-weight:700;font-size:0.82rem;color:rgba(20,20,30,0.78);}
    .feat-sub{font-weight:500;font-size:0.72rem;color:rgba(20,20,30,0.48);margin-top:2px;}
    .built{
      text-align:center;margin-top:20px;padding:16px;border-radius:16px;
      background:rgba(255,255,255,0.45);border:1px solid rgba(20,20,30,0.04);
    }
    .built-label{font-weight:800;font-size:0.65rem;letter-spacing:0.14em;text-transform:uppercase;color:rgba(20,20,30,0.40);margin-bottom:8px;}
    .built-row{display:flex;justify-content:center;gap:12px;flex-wrap:wrap;}
    .built-tag{
      display:inline-flex;align-items:center;gap:5px;
      padding:6px 12px;border-radius:10px;
      background:rgba(255,255,255,0.60);border:1px solid rgba(20,20,30,0.06);
      font:700 0.72rem Inter,sans-serif;color:rgba(20,20,30,0.58);
    }
    .built-tag i{font-size:13px;color:#0059A3;}
    </style>
    <div class="about-wrap">
      <div class="about-card">
        <p>SunSpot is your AI travel companion. Tell it your city, mood, and whether
        you want to chase a sunrise or sunset &mdash; it finds 3 perfect spots with timing,
        maps, and real photos.</p>
        <p>Each spot unlocks AI extras: photography tips, a packing list, a 2-hour mini-plan,
        and an atmospheric story.</p>
        <div class="feat-grid">
          <div class="feat-item">
            <div class="feat-icon"><i class="lucide lucide-brain"></i></div>
            <div><div class="feat-text">AI-Powered</div><div class="feat-sub">Smart spot discovery</div></div>
          </div>
          <div class="feat-item">
            <div class="feat-icon"><i class="lucide lucide-images"></i></div>
            <div><div class="feat-text">Photo Gallery</div><div class="feat-sub">Real location photos</div></div>
          </div>
          <div class="feat-item">
            <div class="feat-icon"><i class="lucide lucide-calendar"></i></div>
            <div><div class="feat-text">Calendar Sync</div><div class="feat-sub">Add to Google Calendar</div></div>
          </div>
          <div class="feat-item">
            <div class="feat-icon"><i class="lucide lucide-bookmark"></i></div>
            <div><div class="feat-text">Save Spots</div><div class="feat-sub">Build your collection</div></div>
          </div>
        </div>
      </div>
      <div class="built">
        <div class="built-label">Built with</div>
        <div class="built-row">
          <div class="built-tag"><i class="lucide lucide-code-2"></i> Streamlit</div>
          <div class="built-tag"><i class="lucide lucide-play-circle"></i> LottieFiles</div>
          <div class="built-tag"><i class="lucide lucide-sparkles"></i> OpenAI / LTS Proxy</div>
          <div class="built-tag"><i class="lucide lucide-globe"></i> Wikimedia</div>
        </div>
      </div>
    </div>
    """, height=520)
    st.markdown("</div>", unsafe_allow_html=True)

    # Tips section
    st.markdown('<div style="height:14px;"></div>', unsafe_allow_html=True)
    st.markdown(
        """<div class="card" style="max-width:760px;margin:0 auto;">
        <div class="smallcaps" style="margin-bottom:10px;">\U0001f4a1 Pro tips for the best experience</div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
          <div style="padding:14px;border-radius:14px;background:rgba(255,255,255,0.50);border:1px solid rgba(26,26,46,0.04);">
            <div style="font-size:1.2rem;margin-bottom:4px;">\U0001f305</div>
            <div style="font-weight:800;font-size:0.82rem;color:#1a1a2e;">Arrive early</div>
            <div class="muted" style="font-size:0.75rem;margin-top:2px;">Get to your spot 30 min before the event for the best light.</div>
          </div>
          <div style="padding:14px;border-radius:14px;background:rgba(255,255,255,0.50);border:1px solid rgba(26,26,46,0.04);">
            <div style="font-size:1.2rem;margin-bottom:4px;">\u2601\ufe0f</div>
            <div style="font-weight:800;font-size:0.82rem;color:#1a1a2e;">Check the weather</div>
            <div class="muted" style="font-size:0.75rem;margin-top:2px;">Each spot shows live weather and a visibility score.</div>
          </div>
          <div style="padding:14px;border-radius:14px;background:rgba(255,255,255,0.50);border:1px solid rgba(26,26,46,0.04);">
            <div style="font-size:1.2rem;margin-bottom:4px;">\U0001f4f7</div>
            <div style="font-weight:800;font-size:0.82rem;color:#1a1a2e;">Flip the cards</div>
            <div class="muted" style="font-size:0.75rem;margin-top:2px;">Click any spot card to see a gallery of real photos from the location.</div>
          </div>
          <div style="padding:14px;border-radius:14px;background:rgba(255,255,255,0.50);border:1px solid rgba(26,26,46,0.04);">
            <div style="font-size:1.2rem;margin-bottom:4px;">\U0001f3b2</div>
            <div style="font-weight:800;font-size:0.82rem;color:#1a1a2e;">Surprise Me</div>
            <div class="muted" style="font-size:0.75rem;margin-top:2px;">Hit the random button to discover amazing spots around the world.</div>
          </div>
        </div>
        </div>""",
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)


# ---------- Router ----------
if st.session_state.page == "landing":
    render_landing()
else:
    render_top_nav()
    page = st.session_state.page
    if page == "saved":
        render_saved_page()
    elif page == "camera":
        render_camera_page()
    elif page == "about":
        render_about_page()
    else:
        render_find_page()
