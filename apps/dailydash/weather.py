import json
import urllib.error
import urllib.request

from django.conf import settings
from django.core.cache import cache

CACHE_KEY = "dailydash:current_weather"
CACHE_TIMEOUT_SECONDS = 1800

# WMO weather interpretation codes -> (German description, emoji icon)
WEATHER_CODES = {
    0: ("Klarer Himmel", "☀️"),
    1: ("Überwiegend klar", "🌤️"),
    2: ("Teilweise bewölkt", "⛅"),
    3: ("Bedeckt", "☁️"),
    45: ("Nebel", "🌫️"),
    48: ("Reifnebel", "🌫️"),
    51: ("Leichter Nieselregen", "🌦️"),
    53: ("Nieselregen", "🌦️"),
    55: ("Starker Nieselregen", "🌦️"),
    56: ("Gefrierender Nieselregen", "🌧️"),
    57: ("Starker gefrierender Nieselregen", "🌧️"),
    61: ("Leichter Regen", "🌧️"),
    63: ("Regen", "🌧️"),
    65: ("Starker Regen", "🌧️"),
    66: ("Gefrierender Regen", "🌧️"),
    67: ("Starker gefrierender Regen", "🌧️"),
    71: ("Leichter Schneefall", "🌨️"),
    73: ("Schneefall", "🌨️"),
    75: ("Starker Schneefall", "❄️"),
    77: ("Schneegriesel", "❄️"),
    80: ("Leichte Regenschauer", "🌦️"),
    81: ("Regenschauer", "🌦️"),
    82: ("Heftige Regenschauer", "⛈️"),
    85: ("Leichte Schneeschauer", "🌨️"),
    86: ("Starke Schneeschauer", "🌨️"),
    95: ("Gewitter", "⛈️"),
    96: ("Gewitter mit leichtem Hagel", "⛈️"),
    99: ("Gewitter mit starkem Hagel", "⛈️"),
}


def get_current_weather():
    """Returns {temperature, description, icon, location} for the configured
    location, or None if the weather service is unavailable. Result is cached
    to avoid hitting the external API on every page load."""
    cached = cache.get(CACHE_KEY, "__unset__")
    if cached != "__unset__":
        return cached

    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={settings.WEATHER_LATITUDE}&longitude={settings.WEATHER_LONGITUDE}"
        "&current_weather=true&timezone=auto"
    )
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            data = json.loads(response.read())
        current = data["current_weather"]
        description, icon = WEATHER_CODES.get(current["weathercode"], ("Unbekannt", "🌡️"))
        weather = {
            "temperature": current["temperature"],
            "description": description,
            "icon": icon,
            "location": settings.WEATHER_LOCATION_NAME,
        }
    except (urllib.error.URLError, KeyError, ValueError, OSError):
        weather = None

    cache.set(CACHE_KEY, weather, CACHE_TIMEOUT_SECONDS)
    return weather
