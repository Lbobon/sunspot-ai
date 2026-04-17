# SunSpot AI

AI-powered sunrise & sunset spot finder with live weather, photo galleries, journey planning, and more.

## Features

- **AI Spot Finder** -- Enter any city, pick sunrise/sunset + vibe, get 3 curated spots with coordinates and timing
- **Live Weather** -- Real-time weather and visibility score for each spot (Open-Meteo API, no key needed)
- **Photo Gallery** -- Flip-card design with location photos from Wikipedia/Wikimedia Commons
- **Journey Planner** -- AI-generated optimized itinerary across all spots
- **Directions** -- One-click Google Maps navigation to each spot
- **Compare Mode** -- Side-by-side weather and timing comparison of all spots
- **Bookmarks** -- Save spots with full details, view on a combined map
- **AI Extras** -- Photo tips, packing list, 2-hour plan, atmospheric story per spot
- **Camera** -- Snap photos and browse your gallery
- **Surprise Me** -- Random world-class destination generator
- **Calendar Sync** -- Add events to Google Calendar
- **Animated UI** -- Floating orbs, aurora glow, wave footer, glassmorphism cards

## Setup

1. Create and activate a virtual environment:
```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
source .venv/bin/activate # macOS/Linux
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Configure secrets in `.streamlit/secrets.toml`:

**School proxy mode (LTS)**:
```toml
lts_secret = "your-secret-here"
```

**OpenAI mode (fallback)**:
```toml
OPENAI_API_KEY = "sk-..."
OPENAI_MODEL = "gpt-4o-mini"
```

4. Run:
```bash
streamlit run app.py
```

## Built With

- [Streamlit](https://streamlit.io/) -- Web framework
- [OpenAI](https://openai.com/) / LTS Proxy -- AI backend
- [Open-Meteo](https://open-meteo.com/) -- Weather API (free, no key)
- [Wikipedia/Wikimedia](https://www.wikipedia.org/) -- Location photos
- [LottieFiles](https://lottiefiles.com/) -- Landing animation
- [Lucide Icons](https://lucide.dev/) -- Icon library
