"""Dashboard Streamlit : météo x qualité de l'air, fraîcheur et qualité des données.

Lit uniquement la base de lecture publiée par le pipeline (jamais la base en cours d'écriture).
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

SERVING_DB = Path(os.environ.get("SERVING_DB_PATH", "data/serving.duckdb"))
STATUS_FILE = Path(os.environ.get("STATUS_PATH", "data/pipeline_status.json"))
WHO_PM25 = float(os.environ.get("WHO_PM25_DAILY_UGM3", "15"))

# Couleurs catégorielles dans un ordre fixe (palette validée : séparation daltonisme OK).
# La couleur suit la ville, pas son rang : filtrer ne repeint pas les villes restantes.
CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQUENTIAL_BLUE = ["#cce3fd", "#84b9f3", "#338ced", "#2370cd", "#0f4a96"]
INK_SECONDARY = "#666666"
STATUS = {"good": "#0aac23", "warning": "#fbb315", "critical": "#dc3c3d"}

st.set_page_config(page_title="Météo et qualité de l'air", page_icon="🌤️", layout="wide")


@st.cache_data(ttl=300)
def query(sql: str, mtime: float) -> pd.DataFrame:
    """`mtime` invalide le cache dès qu'une nouvelle base est publiée."""
    with duckdb.connect(str(SERVING_DB), read_only=True) as con:
        return con.execute(sql).df()


def load_status() -> dict:
    if not STATUS_FILE.exists():
        return {}
    return json.loads(STATUS_FILE.read_text(encoding="utf-8"))


def status_badge(level: str, text: str) -> str:
    icon = {"good": "✅", "warning": "⚠️", "critical": "⛔"}[level]
    return f"<span style='color:{STATUS[level]};font-weight:600'>{icon} {text}</span>"


st.title("Météo et qualité de l'air - villes françaises")
st.caption("Données horaires Open-Meteo (modèles météo et CAMS), agrégées par jour UTC.")

if not SERVING_DB.exists():
    st.info(
        "Aucune donnée publiée pour l'instant. Le premier run du pipeline est en cours "
        "(compter quelques minutes au premier démarrage), puis rechargez la page."
    )
    st.stop()

mtime = SERVING_DB.stat().st_mtime
daily = query("select * from marts.mart_daily_city order by day", mtime)
wind = query("select * from marts.mart_wind_pollution", mtime)
heat = query(
    """select location_id, hour_utc, round(avg(european_aqi), 1) as aqi_avg, count(*) as hours
       from marts.fct_hourly_weather_air
       where european_aqi is not null
       group by location_id, hour_utc""",
    mtime,
)
daily["day"] = pd.to_datetime(daily["day"])
all_cities = sorted(daily["location_id"].unique())
color_scale = alt.Scale(domain=all_cities, range=CATEGORICAL[: len(all_cities)])

# --- Filtres : une seule ligne au-dessus des graphiques ---
col_city, col_dates = st.columns([2, 1])
cities = col_city.multiselect("Villes", all_cities, default=all_cities)
min_day, max_day = daily["day"].min().date(), daily["day"].max().date()
picked = col_dates.date_input("Période", (min_day, max_day), min_value=min_day, max_value=max_day)
start, end = picked if isinstance(picked, tuple) and len(picked) == 2 else (min_day, max_day)
mask = daily["location_id"].isin(cities) & daily["day"].between(pd.Timestamp(start), pd.Timestamp(end))
view = daily[mask]

# --- Indicateurs : fraîcheur et qualité ---
status = load_status()
k1, k2, k3, k4 = st.columns(4)
age = (datetime.now(UTC).date() - max_day).days
fresh_level = "good" if age <= 1 else "warning" if age <= 3 else "critical"
k1.metric("Dernier jour disponible", max_day.strftime("%d/%m/%Y"))
k1.markdown(status_badge(fresh_level, f"données à J-{age}"), unsafe_allow_html=True)

state = status.get("state", "inconnu")
finished = status.get("finished_at_utc", "")[:16].replace("T", " ")
k2.metric("Dernier run du pipeline", finished or "—")
k2.markdown(
    status_badge("good" if state == "success" else "critical", "réussi" if state == "success" else f"état : {state}"),
    unsafe_allow_html=True,
)

quality = status.get("quality") or {}
executed = quality.get("passed", 0) + quality.get("warned", 0) + quality.get("failed", 0)
score = 100 * quality.get("passed", 0) / executed if executed else 0
q_level = "critical" if quality.get("failed") else "warning" if quality.get("warned") else "good"
k3.metric("Tests qualité réussis", f"{score:.0f} %" if executed else "—")
k3.markdown(
    status_badge(q_level, f"{quality.get('failed', 0)} critique(s), {quality.get('warned', 0)} avertissement(s)"),
    unsafe_allow_html=True,
)

exceed_days = int(view["exceeds_who_pm2_5"].sum())
k4.metric("Jours-ville au-dessus du seuil OMS PM2.5", f"{exceed_days} / {len(view)}")
k4.caption(f"Seuil journalier OMS 2021 : {WHO_PM25:g} µg/m³")

if state == "failed" and status.get("error"):
    st.error(f"Le dernier run a échoué : {status['error']}. Le dashboard affiche la dernière version valide.")
if quality.get("issues"):
    with st.expander("Détail des tests non réussis"):
        st.dataframe(pd.DataFrame(quality["issues"]), hide_index=True, width="stretch")

if view.empty:
    st.warning("Aucune donnée pour cette sélection.")
    st.stop()

legend = alt.Legend(title=None, orient="top")
axis = {"labelColor": INK_SECONDARY, "titleColor": INK_SECONDARY, "gridColor": "#e7e7e7", "domainColor": "#c2c2c2"}

# 1. Température moyenne journalière
c1, c2 = st.columns(2)
with c1:
    st.subheader("Température moyenne journalière")
    hover = alt.selection_point(fields=["day"], nearest=True, on="pointerover", empty=False)
    base = alt.Chart(view).encode(
        x=alt.X("day:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y("temperature_avg_c:Q", title="°C"),
        color=alt.Color("location_id:N", scale=color_scale, legend=legend),
    )
    lines = base.mark_line(strokeWidth=2)
    points = (
        base.mark_point(size=64, filled=True)
        .encode(
            opacity=alt.condition(hover, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("location_id:N", title="Ville"),
                alt.Tooltip("day:T", title="Jour", format="%d/%m/%Y"),
                alt.Tooltip("temperature_min_c:Q", title="Min °C"),
                alt.Tooltip("temperature_avg_c:Q", title="Moy °C"),
                alt.Tooltip("temperature_max_c:Q", title="Max °C"),
            ],
        )
        .add_params(hover)
    )
    rule = alt.Chart(view).mark_rule(color="#c2c2c2").encode(x="day:T").transform_filter(hover)
    st.altair_chart((lines + points + rule).configure_axis(**axis), width="stretch")

# 2. PM2.5 vs seuil OMS
with c2:
    st.subheader("PM2.5 moyen journalier et seuil OMS")
    hover2 = alt.selection_point(fields=["day"], nearest=True, on="pointerover", empty=False)
    base2 = alt.Chart(view).encode(
        x=alt.X("day:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y("pm2_5_avg_ugm3:Q", title="µg/m³"),
        color=alt.Color("location_id:N", scale=color_scale, legend=legend),
    )
    pm_lines = base2.mark_line(strokeWidth=2)
    pm_points = (
        base2.mark_point(size=64, filled=True)
        .encode(
            opacity=alt.condition(hover2, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("location_id:N", title="Ville"),
                alt.Tooltip("day:T", title="Jour", format="%d/%m/%Y"),
                alt.Tooltip("pm2_5_avg_ugm3:Q", title="PM2.5 µg/m³"),
                alt.Tooltip("worst_aqi_category:N", title="Pire catégorie AQI"),
            ],
        )
        .add_params(hover2)
    )
    threshold = (
        alt.Chart(pd.DataFrame({"y": [WHO_PM25]})).mark_rule(strokeDash=[6, 4], color=INK_SECONDARY).encode(y="y:Q")
    )
    label = (
        alt.Chart(pd.DataFrame({"y": [WHO_PM25], "day": [view["day"].max()], "t": [f"seuil OMS {WHO_PM25:g}"]}))
        .mark_text(align="right", dy=-8, color=INK_SECONDARY)
        .encode(y="y:Q", x="day:T", text="t:N")
    )
    st.altair_chart((pm_lines + pm_points + threshold + label).configure_axis(**axis), width="stretch")

# 3. Vent vs particules
c3, c4 = st.columns(2)
with c3:
    st.subheader("Le vent disperse-t-il les particules ?")
    st.caption("PM2.5 moyen par tranche de vitesse du vent, sur tout l'historique.")
    w = wind[wind["location_id"].isin(cities)]
    bars = (
        alt.Chart(w)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, stroke="#ffffff", strokeWidth=2)
        .encode(
            x=alt.X(
                "wind_band:N",
                title="Vent",
                sort=["0-10 km/h", "10-20 km/h", "20-30 km/h", "30+ km/h"],
                axis=alt.Axis(labelAngle=0),
            ),
            xOffset=alt.XOffset("location_id:N", sort=all_cities),
            y=alt.Y("pm2_5_avg_ugm3:Q", title="PM2.5 moyen (µg/m³)"),
            color=alt.Color("location_id:N", scale=color_scale, legend=legend),
            tooltip=[
                alt.Tooltip("location_id:N", title="Ville"),
                alt.Tooltip("wind_band:N", title="Vent"),
                alt.Tooltip("pm2_5_avg_ugm3:Q", title="PM2.5 µg/m³"),
                alt.Tooltip("hours:Q", title="Heures observées"),
            ],
        )
    )
    st.altair_chart(bars.configure_axis(**axis), width="stretch")

# 4. Profil horaire de l'indice AQI
with c4:
    st.subheader("Indice européen moyen selon l'heure (UTC)")
    st.caption("Plus foncé = air plus dégradé.")
    h = heat[heat["location_id"].isin(cities)]
    cells = (
        alt.Chart(h)
        .mark_rect(stroke="#ffffff", strokeWidth=2, cornerRadius=2)
        .encode(
            x=alt.X("hour_utc:O", title="Heure UTC"),
            y=alt.Y("location_id:N", title=None, sort=all_cities),
            color=alt.Color(
                "aqi_avg:Q",
                scale=alt.Scale(range=SEQUENTIAL_BLUE),
                legend=alt.Legend(title="AQI moyen", orient="top"),
            ),
            tooltip=[
                alt.Tooltip("location_id:N", title="Ville"),
                alt.Tooltip("hour_utc:O", title="Heure UTC"),
                alt.Tooltip("aqi_avg:Q", title="AQI moyen"),
            ],
        )
    )
    st.altair_chart(cells.configure_axis(**axis), width="stretch")

with st.expander("Données journalières (tableau)"):
    st.dataframe(view.sort_values(["day", "location_id"], ascending=[False, True]), hide_index=True)

st.caption(
    f"Weather data by [Open-Meteo.com](https://open-meteo.com/) — licence CC BY 4.0. "
    f"Mis à jour le {date.fromtimestamp(mtime).strftime('%d/%m/%Y')}."
)
