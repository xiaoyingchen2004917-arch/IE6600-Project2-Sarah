"""Canada Labour Market Explorer (IE 6600 Project 2).

Data: Statistics Canada Table 14-10-0017, stored as a CSV in S3 and read at runtime (cached).
Interaction: sidebar filters + brushing & linking
  - click a month on the trend line -> every view jumps to that month
  - click a province on the choropleth map -> every view switches to that province
  - click an age bar -> every view switches to that age group
  - "Reset view" in the sidebar restores the national default
"""
# --- Imports ---
import json
import urllib.request
import boto3
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# Page title/icon shown in the browser tab; "wide" lets the charts use the full screen width.
st.set_page_config(page_title="Canada Labour Market Explorer", page_icon="🍁", layout="wide")

# --- Constants: data location and the lists that drive the filters ---
# Bucket and file names are not secrets; but the AWS credentials come from environment variables.
BUCKET_NAME = "ie6600xiaoyingchen"
FILE_KEY = "canada_employment.csv"
# Province boundaries for the map (public GeoJSON file).
GEOJSON_URL = "https://raw.githubusercontent.com/codeforamerica/click_that_hood/master/public/data/canada.geojson"
# Option lists for the sidebar widgets. The spelling must match the CSV exactly.
PROVINCES = ["Alberta", "British Columbia", "Manitoba", "New Brunswick", "Newfoundland and Labrador",
             "Nova Scotia", "Ontario", "Prince Edward Island", "Quebec", "Saskatchewan"]
AGE_GROUPS = ["15 years and over", "15 to 24 years", "25 to 54 years", "55 years and over"]
# Short labels for chart titles
AGE_SHORT = {"15 years and over": "15+", "15 to 24 years": "15–24", "25 to 54 years": "25–54",
             "55 years and over": "55+"}
GENDERS = ["Total - Gender", "Men+", "Women+"]
# The three measures the user can switch between.
METRICS = ["Employment rate (%)", "Unemployment rate (%)", "Participation rate (%)"]

# Colours: Okabe-Ito blue/orange (colour-blind safe) for categories; ColorBrewer PuOr for the diverging map.
BLUE, ORANGE, GRAY, INK, LIGHT_BLUE = "#0072B2", "#E69F00", "#8A8F98", "#1F2933", "#9CC3E0"
# Donut: ColorBrewer "Paired" (colour-blind safe) - blues = employed, greens = not working
# Donut slices: (label, CSV column, colour).
DONUT = [("Full-time", "Full-time employment (thousands)", "#1f78b4"),
         ("Part-time", "Part-time employment (thousands)", "#a6cee3"),
         ("Unemployed", "Unemployment (thousands)", "#33a02c"),
         ("Not in labour force", "Not in labour force (thousands)", "#b2df8a")]
# Map colours: low = orange, middle (national level) = pale grey, high = purple.
MAP_COLORSCALE = [[0.0, "#f1a340"], [0.5, "#f7f7f7"], [1.0, "#998ec3"]]
# set the three kpi cards (light grey background, rounded corners)
st.markdown("<style>div[data-testid='stMetric']{background:#F5F7FA;border-radius:8px;padding:12px 16px;}</style>",
            unsafe_allow_html=True)


#  Data access. @st.cache_data keeps results in memory, so S3 is not read again on every click (this one expires after 1 hour). 
@st.cache_data(ttl=3600, show_spinner="Loading data from S3…")
def load_data():
    # Read the CSV straight from S3; "REF_DATE" stays text such as "2020-04".
    s3 = boto3.client("s3")
    df = pd.read_csv(s3.get_object(Bucket=BUCKET_NAME, Key=FILE_KEY)["Body"], dtype={"REF_DATE": str})
    # Monthly data has no day: use the 1st as a placeholder so each point sits at its month on the time axis.
    df["date"] = pd.to_datetime(df["REF_DATE"] + "-01")
    # Sort by time so the lines are drawn in order.
    return df.sort_values("date").reset_index(drop=True)
    
# One region's monthly rows for the chosen gender and age group (used by the trend line and KPI cards).
@st.cache_data
def get_series(region, gender, age):
    d = load_data()
    return d[(d["GEO"] == region) & (d["Gender"] == gender) & (d["Age group"] == age)].reset_index(drop=True)


# The ten provinces in one month (used by the map).
@st.cache_data
def get_province_snapshot(month, gender, age):
    d = load_data()
    return d[(d["REF_DATE"] == month) & (d["Gender"] == gender) & (d["Age group"] == age)
             & d["GEO"].isin(PROVINCES)].reset_index(drop=True)


# The three age groups for one region in one month (used by the age bars; the 15+ total is excluded).
@st.cache_data
def get_age_snapshot(month, region, gender):
    d = load_data()
    return d[(d["REF_DATE"] == month) & (d["GEO"] == region) & (d["Gender"] == gender)
             & (d["Age group"] != AGE_GROUPS[0])].reset_index(drop=True)


@st.cache_data
def get_max_deviation(metric, gender, age):
    """Largest gap between any province and Canada in any month: fixes the map's colour range."""
    d = load_data()
    sub = d[(d["Gender"] == gender) & (d["Age group"] == age)]
    canada_by_month = sub[sub["GEO"] == "Canada"].set_index("REF_DATE")[metric]
    prov = sub[sub["GEO"].isin(PROVINCES)]
    return float((prov[metric] - prov["REF_DATE"].map(canada_by_month)).abs().max())
    
# Download the map boundaries once and keep them in the cache.
@st.cache_data
def load_geojson():
    """Province boundaries, downloaded once from the URL and then cached."""
    with urllib.request.urlopen(GEOJSON_URL, timeout=15) as r:
        return json.load(r)

# --- Load the data and list the available months ---
df = load_data()
# Sorted list of "YYYY-MM" strings; the Focus month slider uses it.
months = sorted(df["REF_DATE"].unique())
DEFAULT_FOCUS = "2020-04" if "2020-04" in months else months[-1]  # open on the pandemic lowest point


# session_state keeps the user's choices between reruns (Streamlit reruns the whole script on every interaction).
ss = st.session_state
# Give every choice a starting value the first time the page loads; setdefault never overwrites later choices.
for k, v in dict(ver=0, region="Canada", gender=GENDERS[0], age=AGE_GROUPS[0],
                 metric=METRICS[0], focus_month=DEFAULT_FOCUS).items():
    ss.setdefault(k, v)
# Chart keys include "ver"; Reset view bumps it, so the charts start fresh with no selected point.
LINE_KEY, MAP_KEY, BAR_KEY = f"line_{ss.ver}", f"map_{ss.ver}", f"bar_{ss.ver}"


# Streamlit keeps the last selected point on a chart; this tells a NEW click from the old selection by comparing a fingerprint.
def new_click(key):
    """Return the point just clicked on a chart, or None if the selection did not change."""
    try:
        pts = list(ss[key]["selection"]["points"])
    except Exception:
        pts = []
    # Fingerprint of the current selection: trace number, point number and the x/y label.
    sig = json.dumps([(p.get("curve_number"), p.get("point_index"), next((v for v in (p.get("y"), p.get("x")) if isinstance(v, str)), None))
                      for p in pts])
    # Same fingerprint as last time -> nothing new was clicked.
    if sig == ss.get(key + "_sig"):
        return None
    ss[key + "_sig"] = sig
    return pts[0] if pts else None

# Brushing & linking: a click on a chart writes into session_state, and every other view reads from it.
# This block must run BEFORE the sidebar widgets are created, because widgets cannot be changed afterwards.
# Click a month on the trend line -> change the focus month.
click = new_click(LINE_KEY)
if click and str(click.get("x", ""))[:7] in months:
    ss["focus_month"] = str(click["x"])[:7]
# Click a province on the map -> change the region.
click = new_click(MAP_KEY)
if click and click.get("location") in PROVINCES:
    ss["region"] = click["location"]
# Click an age bar -> change the age group.
click = new_click(BAR_KEY)
if click and click.get("y") in AGE_GROUPS:
    ss["age"] = click["y"]

# Restore all defaults (used by the Reset view button).
def reset_view():
    ss["ver"] += 1  # new chart keys -> chart selections reset
    ss.update(region="Canada", focus_month=DEFAULT_FOCUS, gender=GENDERS[0], age=AGE_GROUPS[0], metric=METRICS[0])


# Sidebar filters
# The sidebar widgets are tied to session_state through key=..., so a chart click also moves them.
with st.sidebar:
    st.header("Filters")
    st.selectbox("Region", ["Canada"] + PROVINCES, key="region")
    st.radio("Measure", METRICS, key="metric")
    st.selectbox("Gender", GENDERS, key="gender")
    st.selectbox("Age group", AGE_GROUPS, key="age")
    st.select_slider("Focus month", options=months, key="focus_month")
    st.button("↺ Reset view", on_click=reset_view, use_container_width=True)
    st.caption("Tip: click a point on the trend line to jump to that month, and a province on the map to switch region.")

# --- Current selection, plus the data every chart needs ---
# Short names for the current choices.
region, gender, age, metric = ss.region, ss.gender, ss.age, ss.metric
focus = ss.focus_month
# Text used in titles and captions, e.g. "Apr 2020".
focus_label = pd.Timestamp(focus + "-01").strftime("%b %Y")
context = f"{region} · {focus_label} · {gender} · {age}"
metric_name = metric.replace(" (%)", "")

# s = selected region over time; canada = national series for the reference line and the map midpoint.
s = get_series(region, gender, age)
canada = get_series("Canada", gender, age)
# row = the focus month's values (feeds the KPI cards and the donut).
row = s[s["REF_DATE"] == focus].iloc[0]
# base = the same month in 2019, the pre-pandemic comparison (empty if the focus month is in 2019).
base = s[s["REF_DATE"] == "2019-" + focus[5:]] if not focus.startswith("2019") else s.iloc[0:0]  # same month in 2019


# Introduction + KPI cards
# Page title
st.title("🍁 Canada's Labour Market Through the Pandemic")
st.markdown(
    f"In 2020, the COVID-19 shock hit Canada's labour market. "
    f"This dashboard tracks employment, unemployment, and labour force participation rates from {pd.Timestamp(months[0] + '-01'):%B %Y} to {pd.Timestamp(months[-1] + '-01'):%B %Y} and "
    "gives insights into **how the pandemic shook the labour market over time**, whether the impact differed across "
    "**age groups, genders, and regions**, and how the **share of people in each employment status** (full-time, part-time, unemployed, "
    "not in the labour force) changed. We focus on three indicators: the **employment rate**, the "
    "**unemployment rate**, and the **participation rate**."
)
st.markdown(
    "Start with the national trend, then use the sidebar to filter by region, gender, and age group. "
    "**Click a month** on the trend line, **a province** on the map, or **an age bar**, "
    "and every chart and card follows. The summary cards compare each month with the **same month in 2019**, "
    "the last pre-pandemic baseline."
)
st.caption("Source: Statistics Canada, Table 14-10-0017.")

# KPI cards: (title, CSV column, number format, plain-language explanation).
KPIS = [("Employment rate", "Employment rate (%)", "{:.1f}%", "Share of ALL people who have a job."),
        ("Unemployment rate", "Unemployment rate (%)", "{:.1f}%",
         "Share of the LABOUR FORCE (people who work or look for work) that has no job but is looking for one."),
        ("Participation rate", "Participation rate (%)", "{:.1f}%",
         "Share of ALL people who are working or looking for work.")]
# Draw one card per indicator. The change vs the same month in 2019 is shown in points;
# for unemployment "inverse" colouring makes a rise red (bad) and a fall green (good).
for col, (title, c, fmt, note) in zip(st.columns(3), KPIS):
    if base.empty:
        delta = None
    else:
        delta = f"{row[c] - base.iloc[0][c]:+.1f} pts vs same month in 2019"
    col.metric(title, fmt.format(row[c]), delta, delta_color="inverse" if "Unemployment" in c else "normal")
    col.caption(note)
st.caption(f"Showing: **{context}**")


# 1) Overview: trend over time 
st.subheader(f"{metric_name} over time — {region}")

# Plot the selected region with one clickable point per month.
fig = go.Figure()
fig.add_trace(go.Scatter(x=s["date"], y=s[metric], mode="lines+markers", name=region,
                         line=dict(color=BLUE, width=2.5), marker=dict(size=7, color=BLUE),
                         selected=dict(marker=dict(opacity=1, color=BLUE)), unselected=dict(marker=dict(opacity=1)),
                         hovertemplate=region + " %{y:.1f}<extra></extra>"))

# Add a national reference line when a province is selected.
if region != "Canada":
    # invisible markers make the dotted line clickable too (a click on it still selects that month)
    fig.add_trace(go.Scatter(x=canada["date"], y=canada[metric], mode="lines+markers", name="Canada",
                             line=dict(color=GRAY, width=1.8, dash="dot"), marker=dict(size=9, color="rgba(0,0,0,0)"),
                             selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)),
                             hovertemplate="Canada %{y:.1f}<extra></extra>"))

# Find the focus month in the series.
fr = s[s["REF_DATE"] == focus]
if not fr.empty:  # ring around the focus month
    fig.add_trace(go.Scatter(x=fr["date"], y=fr[metric], mode="markers", name=f"Focus: {focus_label}", hoverinfo="skip",
                             marker=dict(size=15, color="rgba(0,0,0,0)", line=dict(color=INK, width=2.5))))

# Set the chart layout and enable click selection.
fig.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10), hovermode="x unified", clickmode="event+select",
                  dragmode=False, plot_bgcolor="white", legend=dict(orientation="h", y=1.1, x=0),
                  xaxis=dict(showgrid=False, tickformat="%b %Y",
                             range=[s["date"].min() - pd.Timedelta(days=15), s["date"].max() + pd.Timedelta(days=15)]),
                  yaxis=dict(title=metric, gridcolor="#E6E9ED", zeroline=False, rangemode="tozero"))

# Rerun the dashboard when a point is selected.
st.plotly_chart(fig, key=LINE_KEY, on_select="rerun", selection_mode="points", use_container_width=True,
                config={"displayModeBar": False})


# 2)Choropleth Map (click a province -> set the region)
st.subheader(f"Provincial differences in {metric_name.lower()} — {focus_label}")
st.caption(f"This map gives insights into how each province's {metric_name.lower()} compares with the national level "
           f"in {focus_label}, for the selected gender and age group.")
# Put the map on the left and the colour guide on the right.
left, right = st.columns([5, 2], gap="large")

# Left: the map.
with left:
    # Get provincial values for the selected month, gender, and age group.
    snap = get_province_snapshot(focus, gender, age)

    # Centre the colour scale on Canada's value for the same month.
    zmid = float(canada.loc[canada["REF_DATE"] == focus, metric].iloc[0])  # midpoint = Canada that month
    half = get_max_deviation(metric, gender, age)  # fixed range, so colours are comparable across months
    zmin, zmax = zmid - half, zmid + half

    # Match province names to map boundaries and colour each province by its value.
    mf = go.Figure(go.Choropleth(
        geojson=load_geojson(), featureidkey="properties.name", locations=snap["GEO"], z=snap[metric],
        colorscale=MAP_COLORSCALE, zmin=zmin, zmax=zmax, marker_line_color="#9AA0A8", marker_line_width=0.6,
        colorbar=dict(title="%", thickness=12, len=0.8, x=1.0, xanchor="left", tickvals=[zmin, zmid, zmax],
                      ticktext=[f"{zmin:.1f}", f"{zmid:.1f} (Canada)", f"{zmax:.1f}"]),
        hovertemplate="<b>%{location}</b><br>" + metric + ": %{z:.1f}<extra></extra>"))

    if region in PROVINCES:  # thick outline on the selected province
        mf.add_trace(go.Choropleth(
            geojson=load_geojson(), featureidkey="properties.name", locations=[region], z=[0], showscale=False,
            colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], hoverinfo="skip",
            marker_line_color=INK, marker_line_width=3))

    # Set the map projection and visible area.
    mf.update_geos(visible=False, bgcolor="rgba(0,0,0,0)", projection_type="mercator",
                   lonaxis_range=[-141, -52], lataxis_range=[41.5, 62.8])
    mf.update_layout(height=420, margin=dict(l=0, r=0, t=0, b=0), clickmode="event+select", dragmode=False)

    # Rerun the dashboard when a province is selected.
    st.plotly_chart(mf, key=MAP_KEY, on_select="rerun", selection_mode="points", use_container_width=True,
                    config={"displayModeBar": False})

# Right: how to read the map colours.
with right:
    def swatch(color):
        """Small colour square using exactly the same hex code as the map."""
        return (f"<span style='display:inline-block;width:14px;height:14px;border-radius:3px;"
                f"background:{color};border:1px solid #9AA0A8;margin-right:8px;vertical-align:middle;'></span>")

    # Reuse the map colours in the guide so the swatches match.
    low, mid, high = (c for _, c in MAP_COLORSCALE)  # orange, pale grey, purple: the map's own colours
    st.markdown("**How to read the colours**  \n(compared with Canada in the same month)")
    st.markdown(f"{swatch(high)}**Purple**: higher than national  \n"
                f"{swatch(mid)}**Pale grey**: about the same as national  \n"
                f"{swatch(low)}**Orange**: lower than national", unsafe_allow_html=True)
    st.caption("The deeper the colour, the bigger the gap. Click a province to filter the rest of the dashboard.")


# 3) Donut (employment status) + age groups, side by side
c_donut, c_bar = st.columns(2, gap="large")

with c_donut:
    st.subheader(f"Employment status, ages {AGE_SHORT[age]}")

    # Use the counts for the current selection to calculate each slice's share.
    vals = [float(row[col]) for _, col, _ in DONUT]

    donut = go.Figure(go.Pie(
        labels=[n for n, _, _ in DONUT],
        values=vals,
        hole=0.6,
        sort=False,
        textinfo="percent",
        marker=dict(
            colors=[c for _, _, c in DONUT],
            line=dict(color="white", width=2),
        ),
        textfont=dict(size=13, color=["white", INK, "white", INK]),
        hovertemplate="%{label}: %{value:,.0f}k (%{percent})<extra></extra>",
    ))

    # Show the total count in the centre of the donut.
    donut.update_layout(
        height=340,
        margin=dict(l=0, r=0, t=10, b=0),
        legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center"),
        annotations=[dict(
            text=f"<b>{sum(vals):,.0f}k</b><br>people {AGE_SHORT[age]}",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=15, color=INK),
        )],
    )

    st.plotly_chart(donut, use_container_width=True, config={"displayModeBar": False})
    st.caption(context)

with c_bar:
    st.subheader(f"{metric_name} by age group")

    # Keep the three age groups in order, excluding the total 15+ group.
    ages = get_age_snapshot(focus, region, gender).set_index("Age group").loc[AGE_GROUPS[1:]].reset_index()  # fixed order: young to old

    # Highlight the selected age group, or colour all bars blue when 15+ is selected.
    bar = go.Figure(go.Bar(
        y=ages["Age group"], x=ages[metric], orientation="h", text=[f"{v:.1f}%" for v in ages[metric]],
        textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:.1f}%<extra></extra>",
        selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)),
        marker=dict(color=[BLUE if age in (AGE_GROUPS[0], a) else LIGHT_BLUE for a in ages["Age group"]])))

    # Use a zero baseline and leave room for the percentage labels.
    bar.update_layout(clickmode="event+select", dragmode=False, height=340, margin=dict(l=10, r=40, t=10, b=10), plot_bgcolor="white", bargap=0.4,
                      xaxis=dict(range=[0, max(100, ages[metric].max() * 1.15)] if "Unemployment" not in metric
                                 else [0, ages[metric].max() * 1.3], title=metric, gridcolor="#E6E9ED"),
                      yaxis=dict(autorange="reversed"))

    # Rerun the dashboard when an age-group bar is selected.
    st.plotly_chart(bar, key=BAR_KEY, on_select="rerun", selection_mode="points", use_container_width=True,
                    config={"displayModeBar": False})
    st.caption(f"{region} · {focus_label} · {gender}.\n Click a bar to filter the whole dashboard to that age group.")

# Closing takeaway (changes with region, gender, age group and measure)
# 2019 average = the pre-pandemic baseline for the takeaway.
base19 = s[s["REF_DATE"].str.startswith("2019")][metric].mean()
# Only months from March 2020 on count as the pandemic period.
post = s[s["REF_DATE"] >= "2020-03"].dropna(subset=[metric])
if not post.empty:
    high_is_bad = "Unemployment" in metric  # unemployment: higher = worse; employment & participation: higher = better
    # Worst month: the highest unemployment, or the lowest employment/participation.
    worst = post.loc[post[metric].idxmax() if high_is_bad else post[metric].idxmin()]
    # Latest month in the data.
    last = post.iloc[-1]
    gap = last[metric] - base19

    # Describe a gap as "x pts above/below the 2019 average".
    def vs_2019(x):
        return f"{abs(x):.1f} pts {'above' if x > 0 else 'below'} the 2019 average"

    if high_is_bad:  # unemployment: the shock is a RISE, recovery is a FALL
        shock = f"climbed to a high of **{worst[metric]:.1f}%** ({vs_2019(worst[metric] - base19)}), as many more people lost jobs"
        later = "eased to"
    else:  # employment / participation: the shock is a DROP, recovery is a RISE
        shock = f"fell to a low of **{worst[metric]:.1f}%** ({vs_2019(worst[metric] - base19)}), as many people stopped working"
        later = "recovered to"
    # Overall verdict: within 0.5 points of 2019 counts as back to normal.
    if abs(gap) <= 0.5:
        verdict = "essentially back to its 2019 level"
    elif (gap > 0) != high_is_bad:
        verdict = "better than before the pandemic"
    else:
        verdict = "still worse than before the pandemic"
    # Show the takeaway text.
    st.divider()
    st.subheader("Takeaway")
    st.markdown(
        f"For **{gender.lower()} aged {age.lower()}** in **{region}**, the {metric_name.lower()} averaged "
        f"**{base19:.1f}%** in 2019. In **{worst['date']:%b %Y}** it {shock}. "
        f"By **{last['date']:%b %Y}** it had {later} **{last[metric]:.1f}%** ({vs_2019(gap)}): {verdict}. "
        "Switch the age group, gender or province to see whose recovery was faster."
    )