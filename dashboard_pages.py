import pandas as pd
import pydeck as pdk
import streamlit as st

from data_manager import REQUIRED_COLUMNS


def _get_page_data():
    selected = st.session_state.get("selected_df", pd.DataFrame())
    source = st.session_state.get("source_df", pd.DataFrame())
    return selected, source


def render_overview_page():
    df, _ = _get_page_data()
    st.header("Overview")
    st.caption("Resource allocation uses a QAOA quantum-circuit simulator.")
    if df.empty:
        st.info("No stations match the current sidebar filters.")
        return

    st.subheader("At a glance")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Polling stations", len(df))
    c2.metric("Registered voters", f"{df['Registered Voters'].sum():,.0f}")
    c3.metric("Stations needing booths", int((df["Booth Status"] == "Needs booths").sum()))
    c4.metric("Extra booths needed", int(df["Extra Booths Needed"].sum()))
    c5.metric("Extra staff needed", int(df["Extra Staff Needed"].sum()))

    left, right = st.columns(2)
    with left:
        st.subheader("Booths by station")
        st.bar_chart(df.set_index("Station")[["Available Booths", "Estimated Booths Needed"]])
    with right:
        st.subheader("Staff by station")
        st.bar_chart(df.set_index("Station")[["Available Staff", "Estimated Staff Needed"]])

    st.subheader("Allocation status")
    status_counts = df["Allocation Status"].value_counts().reindex(
        ["Covered", "Partially covered", "Awaiting resources"], fill_value=0
    )
    st.bar_chart(status_counts)


def render_resource_page():
    df, _ = _get_page_data()
    booths_left = st.session_state.get("booths_left", 0)
    staff_left = st.session_state.get("staff_left", 0)
    st.header("Resource Plan")
    if df.empty:
        st.info("No stations match the current sidebar filters.")
        return

    details = st.session_state.get("qaoa_details", {})
    optimized_count, matching_count = st.session_state.get("qaoa_scope", (len(df), len(df)))
    st.caption("Booth and staff allocations are produced by QAOA on a local statevector simulator.")
    st.caption(
        f"This run optimized {optimized_count} of {matching_count} matching stations. "
        f"QAOA model sizes: booths {details.get('booth_qubits', 0)} qubits; "
        f"staff {details.get('staff_qubits', 0)} qubits."
    )
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Booths allocated", int(df["Booths Allocated"].sum()))
    c2.metric("Staff allocated", int(df["Staff Allocated"].sum()))
    c3.metric("Booths left at depot", booths_left)
    c4.metric("Staff left at depot", staff_left)
    c5.metric("Stations with shortages", int((df["Allocation Status"] != "Covered").sum()))

    if booths_left == 0 or staff_left == 0:
        st.info(
            "A zero remaining value means that depot stock is exhausted for "
            "that resource. Any unmet needs are listed in the table below."
        )

    st.dataframe(df, use_container_width=True, hide_index=True)

    left, right = st.columns(2)
    with left:
        st.subheader("Booth shortages remaining")
        booth_chart = df.set_index("Station")[[
            "Extra Booths Needed", "Booths Allocated", "Booths Still Needed"
        ]].rename(columns={
            "Extra Booths Needed": "Initial shortage",
            "Booths Allocated": "Allocated from depot",
            "Booths Still Needed": "Remaining shortage",
        })
        st.bar_chart(booth_chart, y=list(booth_chart.columns))
        if int(df["Booths Still Needed"].sum()) == 0:
            st.info("No booth shortages remain for the stations in this QAOA batch.")
    with right:
        st.subheader("Staff shortages remaining")
        staff_chart = df.set_index("Station")[[
            "Extra Staff Needed", "Staff Allocated", "Staff Still Needed"
        ]].rename(columns={
            "Extra Staff Needed": "Initial shortage",
            "Staff Allocated": "Allocated from depot",
            "Staff Still Needed": "Remaining shortage",
        })
        st.bar_chart(staff_chart, y=list(staff_chart.columns))
        if int(df["Staff Still Needed"].sum()) == 0:
            st.info("No staff shortages remain for the stations in this QAOA batch.")

    full_csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download full results as CSV",
        data=full_csv,
        file_name="andhra_pradesh_polling_results.csv",
        mime="text/csv",
    )

    allocation_columns = [
        "Route Visit", "Station", "Area", "Route Leg Distance (km)",
        "Distance from Depot (km)", "Logistics Priority",
        "Extra Booths Needed", "Booths Allocated", "Booths Still Needed",
        "Extra Staff Needed", "Staff Allocated", "Staff Still Needed",
        "Allocation Status",
    ]
    allocation_csv = df[allocation_columns].to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download allocation plan as CSV",
        data=allocation_csv,
        file_name="andhra_pradesh_allocation_plan.csv",
        mime="text/csv",
    )


def render_route_page():
    df, _ = _get_page_data()
    st.header("Route & Map")
    st.caption(
        "Route order is optimized by QAOA using great-circle distances. "
        "It does not account for roads, traffic, or the return trip."
    )
    if df.empty:
        st.info("No stations match the current sidebar filters.")
        return

    route_km = df["Route Leg Distance (km)"].sum()
    st.metric("Approximate one-way route distance", f"{route_km:,.1f} km")
    route_details = st.session_state.get("route_details", {})
    st.caption(f"Route model size: {route_details.get('qubits', 0)} qubits")
    if route_details.get("feasibility_repaired"):
        st.info(
            "The QAOA sample did not satisfy every route constraint, so its station "
            "preferences were adjusted into a valid route with each station visited once."
        )

    route_points = df.dropna(subset=["Latitude", "Longitude"]).sort_values(
        "Route Visit", na_position="last"
    )
    if route_points.empty:
        st.info("No map coordinates are available for the selected stations.")
    else:
        coordinates = [
            [float(row["Longitude"]), float(row["Latitude"])]
            for _, row in route_points.iterrows()
        ]
        depot = st.session_state.get(
            "depot_location", {"Latitude": 16.5062, "Longitude": 80.6480}
        )
        path_coordinates = [
            [float(depot["Longitude"]), float(depot["Latitude"])],
            *coordinates,
        ]

        layers = []
        if len(path_coordinates) > 1:
            layers.append(
                pdk.Layer(
                    "PathLayer",
                    data=[{"path": path_coordinates}],
                    get_path="path",
                    get_color=[15, 118, 110],
                    get_width=5,
                    width_min_pixels=3,
                    pickable=False,
                )
            )

        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=route_points,
                get_position="[Longitude, Latitude]",
                get_radius=450,
                radius_min_pixels=5,
                get_fill_color=[230, 126, 34],
                get_line_color=[255, 255, 255],
                line_width_min_pixels=1,
                pickable=True,
                auto_highlight=True,
            )
        )
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=[{
                    "Station": "Demo depot",
                    "Longitude": depot["Longitude"],
                    "Latitude": depot["Latitude"],
                }],
                get_position="[Longitude, Latitude]",
                get_radius=700,
                radius_min_pixels=8,
                get_fill_color=[25, 55, 109],
                get_line_color=[255, 255, 255],
                line_width_min_pixels=2,
                pickable=True,
            )
        )

        view_state = pdk.ViewState(
            latitude=float(route_points["Latitude"].mean()),
            longitude=float(route_points["Longitude"].mean()),
            zoom=5.5,
            pitch=0,
        )
        deck = pdk.Deck(
            layers=layers,
            initial_view_state=view_state,
            map_style=None,
            tooltip={
                "html": "<b>{Station}</b><br/>Route visit: {Route Visit}",
                "style": {"color": "white"},
            },
        )
        st.pydeck_chart(
            deck,
            height=600,
            width="stretch",
            alt="Approximate straight-line route from the demo depot through selected stations",
        )

    st.subheader("Route visit order")
    route_columns = [
        "Route Visit", "Station", "Area", "Route Leg Distance (km)",
        "Latitude", "Longitude",
    ]
    st.dataframe(
        df[route_columns].sort_values("Route Visit", na_position="last"),
        use_container_width=True,
        hide_index=True,
    )


def render_data_page():
    _, source_df = _get_page_data()
    source_name = st.session_state.get("data_source", "Dataset")
    st.header("Dataset")
    st.caption(f"Current source: {source_name}")

    c1, c2 = st.columns(2)
    c1.metric("Rows in dataset", len(source_df))
    c2.metric("Areas in dataset", source_df["Area"].nunique() if not source_df.empty else 0)

    template_columns = REQUIRED_COLUMNS + ["Latitude", "Longitude"]
    template_csv = pd.DataFrame(columns=template_columns).to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download blank CSV template",
        data=template_csv,
        file_name="polling_data_template.csv",
        mime="text/csv",
        help="Fill in one station per row. Latitude and Longitude are optional.",
    )

    if not source_df.empty:
        st.subheader("Source data preview")
        st.dataframe(source_df, use_container_width=True, hide_index=True)
        source_csv = source_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download source dataset as CSV",
            data=source_csv,
            file_name="polling_source_data.csv",
            mime="text/csv",
        )

    st.info(
        "Upload a different synthetic CSV from the sidebar. Required columns: "
        "Station, Area, Registered Voters, Available Staff, Available Booths, "
        "and Distance from Depot (km). Latitude and Longitude are optional."
    )
