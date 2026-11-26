import math

import pandas as pd
from qiskit.primitives import StatevectorSampler
from qiskit_optimization import QuadraticProgram
from qiskit_optimization.algorithms import MinimumEigenOptimizer
from qiskit_optimization.converters import QuadraticProgramToQubo
from qiskit_optimization.minimum_eigensolvers import QAOA
from qiskit_optimization.optimizers import COBYLA


class QuantumModelTooLarge(ValueError):
    """Raised when a QAOA simulator model exceeds the configured qubit limit."""


def calculate_requirements(df: pd.DataFrame, voters_per_booth: int, staff_per_booth: int):
    """Estimate booth/staff needs and resource shortages from project assumptions."""
    result = df.copy()
    result["Estimated Booths Needed"] = result["Registered Voters"].apply(
        lambda voters: math.ceil(voters / voters_per_booth)
    )
    result["Estimated Staff Needed"] = result["Estimated Booths Needed"] * staff_per_booth
    result["Extra Booths Needed"] = (
        result["Estimated Booths Needed"] - result["Available Booths"]
    ).clip(lower=0)
    result["Extra Staff Needed"] = (
        result["Estimated Staff Needed"] - result["Available Staff"]
    ).clip(lower=0)
    result["Booth Status"] = result["Extra Booths Needed"].apply(
        lambda shortage: "Needs booths" if shortage > 0 else "Sufficient booths"
    )
    result["Staff Status"] = result["Extra Staff Needed"].apply(
        lambda shortage: "Needs staff" if shortage > 0 else "Sufficient staff"
    )
    result["Logistics Priority"] = result.apply(
        lambda row: "High"
        if row["Extra Booths Needed"] > 0 or row["Extra Staff Needed"] > 0
        else "Normal",
        axis=1,
    )
    return result


def _solve_resource_qaoa(
    df: pd.DataFrame,
    shortage_column: str,
    depot_stock: int,
    variable_prefix: str,
    max_qubits: int,
    maxiter: int,
):
    """Build and solve one unit-allocation QUBO with a QAOA statevector simulator."""
    allocations = {index: 0 for index in df.index}
    stock = int(depot_stock)

    if stock == 0 or df.empty or int(df[shortage_column].sum()) == 0:
        return allocations, stock, 0, 0.0

    problem = QuadraticProgram(f"{variable_prefix}_allocation")
    variable_to_index = {}
    benefit_by_variable = {}

    for index, row in df.iterrows():
        shortage = int(row[shortage_column])
        if shortage <= 0:
            continue
        variable_name = f"{variable_prefix}_{index}"
        # Integer encoding uses far fewer QUBO bits than one binary variable
        # for every individual resource unit.
        problem.integer_var(name=variable_name, lowerbound=0, upperbound=shortage)
        variable_to_index[variable_name] = index

        # Demo objective: reward larger shortages and slightly favor farther stations.
        benefit_by_variable[variable_name] = (
            10 * shortage
            + float(row["Distance from Depot (km)"]) / 20
        )

    problem.maximize(linear=benefit_by_variable)
    problem.linear_constraint(
        linear={name: 1 for name in variable_to_index},
        sense="<=",
        rhs=stock,
        name=f"{variable_prefix}_depot_stock",
    )

    qubo = QuadraticProgramToQubo().convert(problem)
    qubit_count = qubo.get_num_vars()
    if qubit_count > max_qubits:
        raise QuantumModelTooLarge(
            f"The {variable_prefix} model needs {qubit_count} qubits, above the "
            f"simulator limit of {max_qubits}. Reduce the QAOA station limit or "
            "use narrower area/shortage filters."
        )

    qaoa = QAOA(
        sampler=StatevectorSampler(default_shots=128, seed=42),
        optimizer=COBYLA(maxiter=maxiter),
        reps=1,
    )
    solver = MinimumEigenOptimizer(qaoa)
    solution = solver.solve(problem)

    for variable, value in zip(problem.variables, solution.x):
        if value > 0.5:
            allocations[variable_to_index[variable.name]] += int(round(value))

    assigned = sum(allocations.values())
    if assigned > stock:
        raise RuntimeError(
            f"QAOA returned {assigned} {variable_prefix} units for stock {stock}."
        )
    for index, assigned_units in allocations.items():
        if assigned_units > int(df.loc[index, shortage_column]):
            raise RuntimeError(
                f"QAOA assigned more {variable_prefix} units than station "
                f"{df.loc[index, 'Station']} needs."
            )

    return allocations, stock - assigned, qubit_count, float(solution.fval)


def allocate_resources(
    df: pd.DataFrame,
    depot_booths: int,
    depot_staff: int,
    max_qubits: int = 18,
    maxiter: int = 25,
):
    """Allocate booth and staff stock using separate QAOA simulator models."""
    result = df.copy()

    booth_allocations, booths_left, booth_qubits, booth_score = _solve_resource_qaoa(
        result,
        "Extra Booths Needed",
        depot_booths,
        "booth",
        max_qubits,
        maxiter,
    )
    staff_allocations, staff_left, staff_qubits, staff_score = _solve_resource_qaoa(
        result,
        "Extra Staff Needed",
        depot_staff,
        "staff",
        max_qubits,
        maxiter,
    )

    result["Booths Allocated"] = pd.Series(booth_allocations)
    result["Staff Allocated"] = pd.Series(staff_allocations)
    result["Booths Still Needed"] = (
        result["Extra Booths Needed"] - result["Booths Allocated"]
    )
    result["Staff Still Needed"] = (
        result["Extra Staff Needed"] - result["Staff Allocated"]
    )

    def allocation_status(row):
        if row["Booths Still Needed"] == 0 and row["Staff Still Needed"] == 0:
            return "Covered"
        if row["Booths Allocated"] > 0 or row["Staff Allocated"] > 0:
            return "Partially covered"
        return "Awaiting resources"

    result["Allocation Status"] = result.apply(allocation_status, axis=1)

    details = {
        "booth_qubits": booth_qubits,
        "staff_qubits": staff_qubits,
        "booth_objective": booth_score,
        "staff_objective": staff_score,
        "algorithm": "QAOA simulator, p=1",
    }
    return result, booths_left, staff_left, details
