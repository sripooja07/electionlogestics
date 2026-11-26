# Andhra Pradesh Election Logistics & Polling Optimizer

A Streamlit learning demo for exploring polling-station logistics with fictional, synthetic data. It estimates booth and staff needs, allocates limited depot stock, and creates a small route plan using QAOA on a local statevector simulator.

> **Demo only:** The data and planning results are synthetic. This project is not an official election planning tool. Route distances are straight-line estimates and do not include roads, traffic, or a return journey.

## Features

- Dashboard pages for Overview, Resource Plan, Route & Map, and Dataset
- Upload and validate a CSV file of polling stations
- Estimate booths and staff from voter counts and planning assumptions
- Allocate limited depot stock with QAOA
- Optimize a small station route with QAOA and display it on a map
- Download the allocation results as CSV

## Project files

```text
app.py                       Streamlit app and shared controls
dashboard_pages.py           Overview, resource, route, and dataset pages
data_manager.py              CSV loading, validation, and sample data
optimizer.py                 Requirement estimates and QAOA resource allocation
route_planner.py              QAOA route optimizer
demo_polling_data_100.csv    Fictional sample dataset
requirements.txt             Python dependencies
```

## Requirements

- Python 3.12 is recommended for this project. The pinned Qiskit Optimization 0.7.0 release lists support for Python 3.12 and 3.13; Python 3.15 is not listed in that release's support notes.
- Git (optional, for cloning and pushing to GitHub)

## Run locally on Windows

Open Command Prompt in the project folder, then create and activate a virtual environment:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

If `py -3.12` is not available, install Python 3.12 and enable the Python Launcher during setup. Keep the virtual environment active when installing packages and starting the app.

## Use the sample dataset

The app loads `demo_polling_data_100.csv` automatically when no file is uploaded. Use the sidebar to change assumptions, depot stock, depot coordinates, areas, priority levels, or station filters. Upload a different CSV from the **Data** section in the sidebar.

The required CSV columns are:

| Column | Description |
| --- | --- |
| `Station` | Unique polling-station identifier |
| `Area` | Andhra Pradesh area or district name |
| `Registered Voters` | Non-negative voter count |
| `Available Staff` | Staff already assigned |
| `Available Booths` | Booths already available |
| `Distance from Depot (km)` | Non-negative distance estimate |

Optional columns: `Latitude` and `Longitude`. If both are present, the app uses them for map and route calculations. If omitted, coordinates are filled for the sample areas supported by the app.

## QAOA simulator limits

This project uses a local statevector simulator, not quantum hardware. Statevector simulation becomes expensive as the number of qubits grows, so the app limits each QAOA run to a small station batch. The uploaded dataset can contain 100 rows, but one route/resource QAOA run does not optimize all 100 stations together. Use area, priority, or station filters to choose a smaller batch. If a sampled route violates constraints, the app adjusts the sample into a valid route and indicates that on the Route & Map page.

## Deploy on Streamlit Community Cloud

1. Push the project files, including `requirements.txt` and `demo_polling_data_100.csv`, to a GitHub repository.
2. In Streamlit Community Cloud, create an app from that repository.
3. Set the app entry point to `app.py` and select Python 3.12 in advanced settings.
4. Deploy the app and check the build logs if dependency installation fails.

Streamlit Community Cloud's current documentation says its default Python version is 3.12. For repeatable results, use the same Python version locally and in deployment.

## References

- [Qiskit Optimization 0.7.0 release notes](https://github.com/qiskit-community/qiskit-optimization/releases)
- [Streamlit Community Cloud deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
