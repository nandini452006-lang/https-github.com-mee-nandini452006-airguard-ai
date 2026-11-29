import requests
GEO = "https://geocoding-api.open-meteo.com/v1/search"
AQ = "https://air-quality-api.open-meteo.com/v1/air-quality"
WX = "https://api.open-meteo.com/v1/forecast"

def band(a):
    if a is None: return "Unknown"
    for lim, n in [(50, "Good"), (100, "Moderate"), (150, "Unhealthy for sensitive groups"), (200, "Unhealthy"), (300, "Very unhealthy")]:
        if a <= lim: return n
    return "Hazardous"

def get_outdoor(city):
    g = requests.get(GEO, params={"name": city, "count": 1}, timeout=10).json().get("results")
    if not g: return None
    p = g[0]; ll = {"latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto"}
    a = requests.get(AQ, params={**ll, "current": "us_aqi,pm2_5,pm10", "hourly": "us_aqi,pm2_5", "forecast_days": 2}, timeout=10).json()
    w = requests.get(WX, params={**ll, "current": "temperature_2m,relative_humidity_2m,wind_speed_10m"}, timeout=10).json()
    c, h, wc = a.get("current", {}), a.get("hourly", {}), w.get("current", {})
    times = h.get("time", []); now = c.get("time", "")[:13]
    i = next((k for k, t in enumerate(times) if t[:13] >= now), 0)
    hourly = [{"t": times[k][11:16], "aqi": h["us_aqi"][k], "pm25": h["pm2_5"][k]}
              for k in range(i, min(i + 24, len(times))) if h["us_aqi"][k] is not None]
    o = {"place": f'{p["name"]}, {p.get("country", "")}', "aqi": c.get("us_aqi"), "pm25": c.get("pm2_5"),
         "pm10": c.get("pm10"), "temp": wc.get("temperature_2m"), "humidity": wc.get("relative_humidity_2m"),
         "wind": wc.get("wind_speed_10m"), "updated": c.get("time"), "hourly": hourly,
         "source": "Open-Meteo (CAMS model data, not a ground sensor)"}
    o["band"] = band(o["aqi"])
    o["missing"] = [k for k in ("aqi", "pm25", "pm10", "temp", "humidity", "wind") if o[k] is None]
    return o

SRC = {"wood": 3, "kerosene": 3, "lpg": 2, "electric": 0.5}

def indoor_risk(o, hm):
    pm = o.get("pm25"); f = []; s = 0.0
    if pm is None:
        f.append("Outdoor PM2.5 is missing, so outdoor infiltration was NOT scored.")
    else:
        base = 0 if pm < 12 else 1 if pm < 35 else 2 if pm < 55 else 3 if pm < 150 else 4
        leak = {"natural": 1, "ac": .7, "filtered": .4, "poor": 1.1}.get(hm.get("vent"), 1)
        if hm.get("windows") == "often" and pm >= 35: leak *= 1.3
        if hm.get("age") == "old": leak *= 1.15
        v = base * leak; s += v
        f.append(f"Outdoor PM2.5 {pm} µg/m³ with your ventilation/window habits adds {v:.1f} points.")
    fuel = hm.get("fuel")
    if fuel in SRC:
        v = SRC[fuel]; s += v; f.append(f"Cooking with {fuel} adds {v} points.")
        if hm.get("exhaust") != "yes": s += 1; f.append("No kitchen exhaust fan adds 1 point.")
    for k, lab, v in [("smoking", "Indoor smoking", 3), ("incense", "Incense/mosquito coils/candles", 1.5)]:
        if hm.get(k) == "yes": s += v; f.append(f"{lab} adds {v} points.")
    if hm.get("purifier") == "yes": s -= 2; f.append("Having an air purifier lowers the score by 2 points.")
    cat = "Low" if s < 2 else "Moderate" if s < 4 else "High" if s < 6.5 else "Very High"
    return {"category": cat, "score": round(s, 1), "factors": f,
            "disclaimer": "Estimate only. This is a simple rule-based heuristic, not a measured or validated indoor AQI. Real levels can differ a lot."}

def ventilation(o, hm):
    pm, out = o.get("pm25"), []
    best = min(o.get("hourly", []), key=lambda x: x["pm25"] if x["pm25"] is not None else 1e9, default=None)
    if pm is None: out.append(("Outdoor PM2.5 is missing, so I can't judge window opening.", "No data, no guess."))
    elif pm >= 55: out.append(("Keep windows closed for now.", f"Outdoor PM2.5 is {pm} µg/m³, which is high."))
    elif pm >= 35: out.append(("Limit window opening to short bursts.", f"Outdoor PM2.5 is {pm}, which is moderate-high."))
    else: out.append(("Short ventilation (10-15 min) is reasonable now.", f"Outdoor PM2.5 is {pm}, which is relatively low."))
    if best and pm is not None and pm >= 35:
        out.append((f"Best forecast time to air out the house: around {best['t']}.", f"Lowest forecast PM2.5 in the next 24 h is {best['pm25']}."))
    if hm.get("fuel") in SRC:
        out.append(("Run the kitchen exhaust fan (if you have one) while and after cooking.", "Cooking is a major indoor particle source." + ("" if hm.get("exhaust") == "yes" else " You reported no exhaust fan: open a window slightly in the kitchen only when outdoor air is acceptable.")))
    if hm.get("fuel") in ("wood", "kerosene", "lpg"):
        out.append(("Never seal rooms with fuel-burning appliances.", "Combustion needs fresh air and ventilation to avoid carbon monoxide risk."))
    if hm.get("purifier") != "yes": out.append(("Consider a HEPA purifier or a DIY box-fan filter.", "It cleans air without bringing polluted outdoor air in."))
    return [{"tip": a, "why": b} for a, b in out]

def planner(o, hm, pr):
    hr = o.get("hourly", []); thr = 100 if pr.get("sensitive") else 150; tips = []
    best = None
    for k in range(len(hr) - 1):
        if 5 <= int(hr[k]["t"][:2]) <= 20:
            m = (hr[k]["aqi"] + hr[k + 1]["aqi"]) / 2
            if best is None or m < best[0]: best = (m, hr[k]["t"])
    if not best: tips.append("No hourly forecast available, so I can't suggest an activity window.")
    elif best[0] > thr: tips.append(f"Even the best 2-hour window (from {best[1]}, avg AQI {best[0]:.0f}) is above your comfort limit of {thr}. Prefer indoor activity today.")
    else: tips.append(f"Best outdoor window: 2 hours from {best[1]} (avg forecast AQI {best[0]:.0f}).")
    ct = pr.get("commute")
    if ct and hr:
        near = min(hr, key=lambda x: abs(int(x["t"][:2]) - int(ct[:2])))
        if near["aqi"] > 150: tips.append(f"Forecast AQI around your commute ({ct}) is {near['aqi']}. Check public transport; a well-fitted N95 can help on the way.")
        else: tips.append(f"Forecast AQI around your commute ({ct}) is {near['aqi']}, which is manageable.")
    if (o.get("aqi") or 0) > 150: tips.append("Reduce prolonged outdoor exertion today.")
    if pr.get("sensitive"): tips.append("Sensitive household members: use stricter limits, keep them indoors at peak hours, and follow their doctor's advice. This is not medical advice.")
    return tips

