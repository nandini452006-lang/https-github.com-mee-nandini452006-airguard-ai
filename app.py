import os, requests, pandas as pd, streamlit as st
from logic import get_outdoor, indoor_risk, ventilation, planner

st.set_page_config("AirGuard AI", "🌫️")
S = st.session_state
S.setdefault("out", None); S.setdefault("chat", [])
S.setdefault("home", {"vent": "natural", "windows": "sometimes", "age": "new", "fuel": "lpg",
                      "exhaust": "no", "smoking": "no", "incense": "no", "purifier": "no"})
st.title("🌫️ AirGuard AI")
st.caption("Personalized indoor & outdoor air-quality assistant")

with st.sidebar:
    st.header("Settings")
    city = st.text_input("City", "Hyderabad")
    role = st.selectbox("You are a", ["student", "working professional"])
    commute = st.time_input("Typical commute time").strftime("%H:%M")
    sensitive = st.checkbox("Sensitive household members (children, elderly, respiratory conditions)")
    st.caption("Nothing is stored. Answers live only in this browser session.")
    if st.button("Get air quality", type="primary"):
        try:
            o = get_outdoor(city.strip()[:80])
            if o: S.out = o
            else: st.error("City not found")
        except Exception:
            st.error("Data provider unavailable, try again")

o = S.out; pr = {"role": role, "commute": commute, "sensitive": sensitive}
T = st.tabs(["Home", "Indoor", "Ventilation", "DIY Guide", "Planner", "Assistant"])
ana = {"indoor": indoor_risk(o, S.home), "ventilation": ventilation(o, S.home), "planner": planner(o, S.home, pr)} if o else None

def need():
    if not o: st.info("Enter your city in the sidebar and press 'Get air quality'.")
    return not o

with T[0]:
    if not need():
        st.subheader(o["place"]); c = st.columns(3)
        c[0].metric("AQI", o["aqi"] if o["aqi"] is not None else "n/a", o["band"], delta_color="off")
        c[1].metric("PM2.5 µg/m³", o["pm25"] if o["pm25"] is not None else "n/a")
        c[2].metric("PM10 µg/m³", o["pm10"] if o["pm10"] is not None else "n/a")
        c = st.columns(3)
        c[0].metric("Temp °C", o["temp"] if o["temp"] is not None else "n/a")
        c[1].metric("Humidity %", o["humidity"] if o["humidity"] is not None else "n/a")
        c[2].metric("Wind km/h", o["wind"] if o["wind"] is not None else "n/a")
        st.caption(f"Source: {o['source']} · Updated {o['updated']} · Missing: {', '.join(o['missing']) or 'none'}")
        st.write("**Next 24 hours (US AQI)**")
        if o["hourly"]: st.bar_chart(pd.DataFrame(o["hourly"]).set_index("t")["aqi"])
        else: st.write("No hourly forecast available.")
        st.info(f"Estimated indoor risk (not measured): **{ana['indoor']['category']}**")
        st.warning("Health guidance, not medical advice: " + ("limit prolonged outdoor exertion." if (o["aqi"] or 0) > 150 else "sensitive groups should take care." if (o["aqi"] or 0) > 100 else "air is acceptable for most people."))

with T[1]:
    need(); H = S.home
    with st.form("home_form"):
        opts = {"age": ["new", "old"], "vent": ["natural", "ac", "filtered", "poor"], "windows": ["sometimes", "often", "rarely"],
                "fuel": ["lpg", "electric", "wood", "kerosene"], "exhaust": ["no", "yes"], "smoking": ["no", "yes"],
                "incense": ["no", "yes"], "purifier": ["no", "yes"]}
        lab = {"age": "Home age (old = 20+ years)", "vent": "Ventilation (ac = recirculating, poor = little)", "windows": "Windows opened",
               "fuel": "Cooking fuel", "exhaust": "Kitchen exhaust fan", "smoking": "Indoor smoking", "incense": "Incense / coils / candles", "purifier": "Air purifier"}
        new = {k: st.selectbox(lab[k], v, index=v.index(H[k])) for k, v in opts.items()}
        if st.form_submit_button("Estimate indoor risk"): S.home = new; st.rerun()
    if o:
        r = ana["indoor"]; st.subheader(f"Estimated risk: {r['category']} (score {r['score']})")
        for f in r["factors"]: st.write("• " + f)
        st.caption(r["disclaimer"])

with T[2]:
    if not need():
        for v in ana["ventilation"]: st.markdown(f"**{v['tip']}**  \n_Why: {v['why']}_")
        st.caption("Never block essential ventilation or seal rooms with gas/combustion appliances.")

with T[3]:
    st.markdown("""### Corsi-Rosenthal box (educational)
**Materials:** one 20-inch box fan, four 20×20×1 in MERV-13 filters, cardboard, duct tape.
**Budget:** roughly $50–80 (₹4,000–7,000). **Maintenance:** replace filters every 3–6 months, sooner in heavy smog.
**Limits:** removes particles only (no gases/CO); noisy on high; depends on room size.
*Safety:* use a good-condition fan from a reputable brand, keep cords undamaged, don't run unattended near flammables, never modify wiring.

### Buying a HEPA purifier
Check CADR vs room size, true HEPA (H13), noise and filter cost. Avoid ozone-generating "ionizers". Budget ~$80–300.

### Kitchen & sources
Use the exhaust fan during and after cooking; use lids; avoid incense, coils and indoor smoking; wet-mop instead of dry sweeping.

### Common mistakes
Sealing the home completely (unsafe with gas appliances), never changing filters, burning waste, relying on houseplants (not a proven replacement for purifiers or ventilation).""")

with T[4]:
    if not need():
        st.subheader(f"Today's plan ({role})")
        for t in ana["planner"]: st.write("• " + t)
        st.caption("Not medical advice.")

with T[5]:
    need()
    for who, msg in S.chat: st.chat_message("user" if who == "You" else "assistant").write(msg)
    q = st.chat_input("Is it a good time to open my windows?")
    if q and o:
        key = st.secrets.get("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY", ""))
        ctx = {k: v for k, v in o.items() if k != "hourly"}
        ctx["next_hours_aqi"] = [(x["t"], x["aqi"]) for x in o["hourly"][:12]]; ctx["home"] = S.home; ctx["indoor_estimate"] = ana["indoor"]
        prompt = ("You are AirGuard AI. Use ONLY this data: " + str(ctx) + "\nExplain your reasoning briefly. If a value is missing or null, say it is missing; never invent numbers. "
                  "Indoor risk is an estimate, not a measurement. No medical diagnosis. Never advise sealing rooms with combustion appliances. Under 150 words.\nQuestion: " + q[:500])
        if not key: ans = "The AI key isn't configured. See the Ventilation tab for rule-based advice from your data."
        else:
            try:
                r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/" + st.secrets.get("GEMINI_MODEL", "gemini-2.5-flash") + ":generateContent",
                                  headers={"x-goog-api-key": key}, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=40).json()
                ans = r["candidates"][0]["content"]["parts"][0]["text"]
            except Exception: ans = "The AI service is unavailable right now. Please try again."
        S.chat += [("You", q), ("AirGuard", ans)]; st.rerun()
