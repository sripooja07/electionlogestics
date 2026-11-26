from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="Andhra Pradesh Polling Optimizer",
    page_icon="🗳️",
    layout="wide",
)

from dashboard_pages import (
    render_data_page,
    render_overview_page,
    render_resource_page,
    render_route_page,
)
from data_manager import load_dataset
from optimizer import allocate_resources, calculate_requirements
from route_planner import build_route_order


@st.cache_data(show_spinner="Running QAOA route optimization...")
def cached_route(df, depot_latitude, depot_longitude):
    return build_route_order(
        df, depot_latitude, depot_longitude, max_qubits=16, maxiter=3
    )


@st.cache_data(show_spinner="Running QAOA resource allocation...")
def cached_allocation(df, depot_booths, depot_staff):
    return allocate_resources(
        df, depot_booths, depot_staff, max_qubits=18, maxiter=3
    )

st.title("Election Logistics & Polling Optimizer")
st.caption("Learning demo with fictional polling stations and synthetic data.")

# Shared controls stay in the sidebar while users move between pages.
st.sidebar.header("Data")
uploaded_file = st.sidebar.file_uploader("Upload a synthetic CSV", type=["csv"])

try:
    df, data_source = load_dataset(
        uploaded_file,
        Path(__file__).with_name("demo_polling_data_100.csv"),
    )
except Exception as error:
    st.error(f"Could not load the dataset: {error}")
    st.stop()

st.sidebar.caption(f"Dataset: {data_source}")

st.sidebar.header("Planning assumptions")
voters_per_booth = st.sidebar.number_input(
    "Voters per booth", min_value=100, max_value=1000, value=500, step=50
)
staff_per_booth = st.sidebar.number_input(
    "Staff per booth", min_value=1, max_value=10, value=2, step=1
)

st.sidebar.header("Demo depot stock")
depot_booths = st.sidebar.number_input(
    "Extra booths at depot", min_value=0, max_value=500, value=10, step=1
)
depot_staff = st.sidebar.number_input(
    "Extra staff at depot", min_value=0, max_value=1000, value=20, step=1
)

st.sidebar.header("Demo depot location")
depot_latitude = st.sidebar.number_input(
    "Depot latitude", min_value=-90.0, max_value=90.0,
    value=16.5062, step=0.01, format="%.6f"
)
depot_longitude = st.sidebar.number_input(
    "Depot longitude", min_value=-180.0, max_value=180.0,
    value=80.6480, step=0.01, format="%.6f"
)

planned = calculate_requirements(df, voters_per_booth, staff_per_booth)

st.sidebar.header("Filters")
areas = sorted(planned["Area"].astype(str).unique())
selected_areas = st.sidebar.multiselect(
    "Choose Andhra Pradesh areas", options=areas, default=areas
)
priority_options = ["High", "Normal"]
selected_priorities = st.sidebar.multiselect(
    "Choose priority levels",
    options=priority_options,
    default=priority_options,
)
station_search = st.sidebar.text_input(
    "Search station ID",
    placeholder="For example: AP-DEMO-015",
).strip()
show_shortages_only = st.sidebar.checkbox(
    "Show stations with shortages only",
    value=False,
)
qaoa_station_limit = st.sidebar.number_input(
    "Stations per QAOA simulator run",
    min_value=1,
    max_value=4,
    value=3,
    step=1,
)
st.sidebar.caption("The local simulator is restricted to a small station batch.")

selected = planned[planned["Area"].astype(str).isin(selected_areas)].copy()
selected = selected[
    selected["Logistics Priority"].isin(selected_priorities)
].copy()
if station_search:
    selected = selected[
        selected["Station"].astype(str).str.contains(
            station_search, case=False, na=False
        )
    ].copy()
if show_shortages_only:
    selected = selected[
        (selected["Extra Booths Needed"] > 0)
        | (selected["Extra Staff Needed"] > 0)
    ].copy()

matching_station_count = len(selected)
selected["_priority_rank"] = selected["Logistics Priority"].map(
    {"High": 0, "Normal": 1}
)
selected["_shortage_total"] = (
    selected["Extra Booths Needed"] + selected["Extra Staff Needed"]
)
selected = selected.sort_values(
    ["_priority_rank", "_shortage_total", "Distance from Depot (km)"],
    ascending=[True, False, False],
).head(int(qaoa_station_limit)).drop(
    columns=["_priority_rank", "_shortage_total"]
).copy()

try:
    with st.status("Running QAOA route and resource models...", expanded=True) as progress:
        selected, route_details = cached_route(
            selected, depot_latitude, depot_longitude
        )
        progress.update(label="Route optimization complete; allocating resources...")
        selected, booths_left, staff_left, qaoa_details = cached_allocation(
            selected, depot_booths, depot_staff
        )
        progress.update(label="QAOA planning complete", state="complete")
except Exception as error:
    st.error(f"QAOA planning could not run: {error}")
    st.stop()
selected = selected.sort_values("Route Visit", na_position="last")

# Shared page data is refreshed from the sidebar controls on every rerun.
st.session_state["source_df"] = df
st.session_state["selected_df"] = selected
st.session_state["data_source"] = data_source
st.session_state["booths_left"] = booths_left
st.session_state["staff_left"] = staff_left
st.session_state["qaoa_details"] = qaoa_details
st.session_state["route_details"] = route_details
st.session_state["qaoa_scope"] = (len(selected), matching_station_count)
st.session_state["depot_location"] = {
    "Latitude": depot_latitude,
    "Longitude": depot_longitude,
}

pages = [
    st.Page(render_overview_page, title="Overview", icon="🏠", default=True),
    st.Page(render_resource_page, title="Resource Plan", icon="📦"),
    st.Page(render_route_page, title="Route & Map", icon="🗺️"),
    st.Page(render_data_page, title="Dataset", icon="📊"),
]
current_page = st.navigation(pages, position="sidebar")
current_page.run()

st.caption(
    "Learning demo only. Values are synthetic; QAOA simulator allocations and route planning, "
    "estimates, and map distances are not official election guidance."
)
