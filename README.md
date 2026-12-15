# Canada's Labour Market Through the Pandemic

An interactive Streamlit dashboard that shows how COVID-19 shook Canada's labour market between January 2019 and December 2022. It follows three indicators (employment rate, unemployment rate and participation rate) and lets you see whether the impact differed across time, provinces, age groups and genders, and how the share of people in each employment status changed.

## What you can explore

- **Trend over time:** the chosen rate for the selected region, with Canada shown as a dotted reference line when a province is selected.
- **Provincial map:** each province coloured by how far it is from the national level in the focus month (a diverging purple-orange scale centred on Canada).
- **Employment status donut:** the share of people who are employed full-time, employed part-time, unemployed or not in the labour force.
- **Age-group bars:** the selected rate for each age group, in a fixed young-to-old order.
- **KPI cards and takeaway:** the three rates for the focus month compared with the same month in 2019, plus a short takeaway text generated from the current selection.

## Interaction

Use the sidebar to filter by region, gender and age group, and to choose the focus month. The charts are also linked:

- Click a month on the trend line to move every chart and card to that month.
- Click a province on the map to switch the whole dashboard to that province.
- Click an age bar to switch the whole dashboard to that age group.
- **Reset view** restores the national default.

## Data

- **Source:** Statistics Canada, [Table 14-10-0017](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1410001701), Labour force characteristics by province, monthly.
- **Period:** January 2019 to December 2022 (2019 is the pre-pandemic baseline).
- **Storage:** the data is pulled through the Statistics Canada API, saved as a CSV and uploaded to an AWS S3 bucket. The app reads the CSV from S3 at run time and caches it for one hour with `@st.cache_data`.
- **Map boundaries:** the app fetches provincial boundaries from a public GeoJSON URL and caches the result.

## Project structure

```
app.py                  Streamlit app (data loading, linking logic, charts)
requirements.txt        Python dependencies
data_pipeline.ipynb     Notebook that pulls the StatCan data and uploads it to S3
README.md               Project overview, features, and data sources
.gitignore              Git ignore rules
```
