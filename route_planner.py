import math

import pandas as pd
from qiskit.primitives import StatevectorSampler
from qiskit_optimization import QuadraticProgram
from qiskit_optimization.algorithms import MinimumEigenOptimizer
from qiskit_optimization.converters import QuadraticProgramToQubo
from qiskit_optimization.minimum_eigensolvers import QAOA
from qiskit_optimization.optimizers import COBYLA


def _distance_km(lat1, lon1, lat2, lon2):
    earth_radius_km = 6371
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)
    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad)
        * math.cos(lat2_rad)
        * math.sin(delta_lon / 2) ** 2
    )
    value = min(1.0, max(0.0, value))
    return 2 * earth_radius_km * math.asin(math.sqrt(value))


def build_route_order(
    df: pd.DataFrame,
    depot_latitude: float,
    depot_longitude: float,
    max_qubits: int = 16,
    maxiter: int = 25,
):
    """Solve a small open-route TSP with QAOA and great-circle distances."""
    result = df.copy()
    route_candidates = result.dropna(subset=["Latitude", "Longitude"])
    indices = route_candidates.index.tolist()
    result["Route Visit"] = pd.Series(index=result.index, dtype="float64")
    result["Route Leg Distance (km)"] = pd.Series(index=result.index, dtype="float64")

    if not indices:
        return result, {"qubits": 0, "distance_km": 0.0, "algorithm": "No mapped stations"}

    count = len(indices)
    if count * count > max_qubits:
        raise ValueError(
            f"The QAOA route model needs {count * count} qubits for {count} "
            f"mapped stations, above the simulator limit of {max_qubits}. "
            "Reduce the station batch size."
        )

    names = {
        (station_position, route_position): f"x_{station_position}_{route_position}"
        for station_position in range(count)
        for route_position in range(count)
    }
    problem = QuadraticProgram("qaoa_open_route")
    for name in names.values():
        problem.binary_var(name=name)

    linear_cost = {}
    for station_position, index in enumerate(indices):
        row = route_candidates.loc[index]
        linear_cost[names[(station_position, 0)]] = _distance_km(
            depot_latitude,
            depot_longitude,
            float(row["Latitude"]),
            float(row["Longitude"]),
        )

    quadratic_cost = {}
    for route_position in range(count - 1):
        for first_position, first_index in enumerate(indices):
            first = route_candidates.loc[first_index]
            for second_position, second_index in enumerate(indices):
                if first_position == second_position:
                    continue
                second = route_candidates.loc[second_index]
                quadratic_cost[
                    (names[(first_position, route_position)], names[(second_position, route_position + 1)])
                ] = _distance_km(
                    float(first["Latitude"]),
                    float(first["Longitude"]),
                    float(second["Latitude"]),
                    float(second["Longitude"]),
                )

    problem.minimize(linear=linear_cost, quadratic=quadratic_cost)

    for station_position in range(count):
        problem.linear_constraint(
            linear={names[(station_position, p)]: 1 for p in range(count)},
            sense="==",
            rhs=1,
            name=f"visit_station_{station_position}",
        )
    for route_position in range(count):
        problem.linear_constraint(
            linear={names[(i, route_position)]: 1 for i in range(count)},
            sense="==",
            rhs=1,
            name=f"fill_route_position_{route_position}",
        )

    qubo = QuadraticProgramToQubo().convert(problem)
    qubo_qubits = qubo.get_num_vars()
    if qubo_qubits > max_qubits:
        raise ValueError(
            f"Converted route QUBO needs {qubo_qubits} qubits, above the "
            f"simulator limit of {max_qubits}. Reduce the station batch size."
        )

    qaoa = QAOA(
        sampler=StatevectorSampler(default_shots=128, seed=42),
        optimizer=COBYLA(maxiter=maxiter),
        reps=1,
    )
    solver = MinimumEigenOptimizer(qaoa)
    solution = solver.solve(problem)

    # Qiskit returns solution values in the original model's variable order.
    variable_positions = {
        variable.name: position
        for position, variable in enumerate(problem.variables)
    }

    qaoa_choices = {}
    raw_route = []
    for route_position in range(count):
        selected_positions = [
            station_position
            for station_position in range(count)
            if solution.x[variable_positions[names[(station_position, route_position)]]] > 0.5
        ]
        raw_route.append(selected_positions[0] if len(selected_positions) == 1 else None)
        for station_position in range(count):
            qaoa_choices[(station_position, route_position)] = float(
                solution.x[
                    variable_positions[names[(station_position, route_position)]]
                ]
            )

    route_is_feasible = (
        all(station_position is not None for station_position in raw_route)
        and len(set(raw_route)) == count
    )

    if route_is_feasible:
        route_positions = raw_route
    else:
        # QAOA is a sampled optimizer and may return an infeasible bitstring.
        # Project that sample into a valid permutation, preserving its strongest
        # station-at-position choices and using travel distance to break ties.
        route_positions = []
        unused_positions = set(range(count))
        current_lat = float(depot_latitude)
        current_lon = float(depot_longitude)
        for route_position in range(count):
            next_station_position = max(
                unused_positions,
                key=lambda station_position: (
                    qaoa_choices[(station_position, route_position)],
                    -_distance_km(
                        current_lat,
                        current_lon,
                        float(route_candidates.loc[indices[station_position], "Latitude"]),
                        float(route_candidates.loc[indices[station_position], "Longitude"]),
                    ),
                    -station_position,
                ),
            )
            route_positions.append(next_station_position)
            unused_positions.remove(next_station_position)
            chosen = route_candidates.loc[indices[next_station_position]]
            current_lat = float(chosen["Latitude"])
            current_lon = float(chosen["Longitude"])

    route_indices = [indices[position] for position in route_positions]

    current_lat = float(depot_latitude)
    current_lon = float(depot_longitude)
    visits = {}
    leg_distances = {}
    for visit_number, index in enumerate(route_indices, start=1):
        row = result.loc[index]
        next_lat = float(row["Latitude"])
        next_lon = float(row["Longitude"])
        visits[index] = visit_number
        leg_distances[index] = round(
            _distance_km(current_lat, current_lon, next_lat, next_lon), 2
        )
        current_lat, current_lon = next_lat, next_lon

    result["Route Visit"] = pd.Series(visits)
    result["Route Leg Distance (km)"] = pd.Series(leg_distances)
    return result, {
        "qubits": qubo_qubits,
        "distance_km": float(sum(leg_distances.values())),
        "algorithm": (
            "QAOA simulator, p=1"
            if route_is_feasible
            else "QAOA simulator, p=1 with feasibility repair"
        ),
        "feasibility_repaired": not route_is_feasible,
    }
