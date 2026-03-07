from flask import Flask, jsonify
import requests

app = Flask(__name__)

locations = {
    "Tulsa": (36.15, -95.99),
    "Tokyo": (35.68, 139.69),
    "London": (51.50, -0.12),
    "Sydney": (-33.86, 151.21),
    "Mumbai": (19.07, 72.87)
}

def get_weather(lat, lon):
    url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=temperature_2m,wind_speed_10m,precipitation"
    r = requests.get(url)
    data = r.json()["current"]
    return data

@app.route("/")
def home():
    results = {}

    for city, coords in locations.items():
        weather = get_weather(coords[0], coords[1])
        results[city] = weather

    return jsonify(results)

if __name__ == "__main__":
    app.run()
