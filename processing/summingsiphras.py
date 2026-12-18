
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from pathlib import Path
from scipy.sparse import lil_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching


CLOCK_FREQ = 40_000_000  # ticks per second


# ==========================================================
# TIMESTAMP LOADING
# ==========================================================

def load_timestamps(source):
    """
    Load timestamps from a CSV file or DataFrame.

    Returns timestamps in clock ticks.
    """

    if isinstance(source, pd.DataFrame):
        df = source[["Time_sec", "Time_sub"]]
    else:
        df = pd.read_csv(
            source,
            usecols=["Time_sec", "Time_sub"]
        )

    return (
        df["Time_sec"].to_numpy(dtype=np.int64) * CLOCK_FREQ
        + df["Time_sub"].to_numpy(dtype=np.int64)
    )


# ==========================================================
# TIME OFFSET ESTIMATION
# ==========================================================

def estimate_time_offset(
    file_a,
    file_b,
    search_window_us=1000,
    bin_width_ns=10,
    plot=True,
):
    """
    Estimate the timing offset between two SiPM files.

    Returns the offset to SUBTRACT from detector B.
    """

    ta = np.sort(load_timestamps(file_a))
    tb = np.sort(load_timestamps(file_b))

    if len(ta) == 0 or len(tb) == 0:
        raise ValueError("One of the files contains no events.")

    search_ticks = int(
        search_window_us * 1e-6 * CLOCK_FREQ
    )

    bin_ticks = max(
        1,
        int(round(bin_width_ns * 1e-9 * CLOCK_FREQ))
    )

    differences = []

    for t in ta:

        left = np.searchsorted(
            tb, t - search_ticks, side="left"
        )

        right = np.searchsorted(
            tb, t + search_ticks, side="right"
        )

        if right > left:
            differences.extend(
                (t - tb[left:right]).tolist()
            )

    if not differences:
        raise ValueError(
            "No timestamp pairs found in the search window."
        )

    differences = np.asarray(differences, dtype=np.int64)

    edges = np.arange(
        -search_ticks - bin_ticks,
        search_ticks + 2 * bin_ticks,
        bin_ticks
    )

    counts, edges = np.histogram(
        differences,
        bins=edges
    )

    peak_idx = np.argmax(counts)

    lo = edges[max(0, peak_idx - 1)]
    hi = edges[min(len(edges) - 1, peak_idx + 2)]

    peak_differences = differences[
        (differences >= lo) &
        (differences < hi)
    ]

    median_a_minus_b = int(
        np.median(peak_differences)
    )

    offset_ticks = -median_a_minus_b
    offset_ns = offset_ticks / CLOCK_FREQ * 1e9

    if plot:

        centers = (edges[:-1] + edges[1:]) / 2

        plt.figure(figsize=(10, 5))

        plt.step(
            centers / CLOCK_FREQ * 1e9,
            counts,
            where="mid"
        )

        plt.axvline(
            median_a_minus_b / CLOCK_FREQ * 1e9,
            color="red",
            linestyle="--",
            label="Estimated peak"
        )

        plt.xlabel("Timestamp difference A - B (ns)")
        plt.ylabel("Number of event pairs")
        plt.title("SiPM timing-offset estimation")

        plt.legend()
        plt.grid(alpha=0.3)
        plt.tight_layout()
        plt.show()

    print(f"Estimated offset: {offset_ticks} ticks")
    print(f"Estimated offset: {offset_ns:.2f} ns")
    print(f"Peak pairs: {len(peak_differences)}")

    return offset_ticks, offset_ns


# ==========================================================
# EVENT MATCHING
# ==========================================================

def match_events(
    file_a,
    file_b,
    offset_ticks=0,
    tolerance_ns=100,
    threshold=None,
    output_path=None
):
    """
    Match events between two SiPM acquisition files.

    Matching criteria:
        1. One-to-one matching.
        2. Maximize the number of matched events.
        3. Minimize total absolute timestamp difference.

    Parameters
    ----------
    file_a, file_b : str, Path or DataFrame
        Input acquisition files.

    offset_ticks : int
        Offset to subtract from detector B timestamps.

    tolerance_ns : float
        Maximum allowed timestamp difference.

    threshold : float or None
        Optional minimum Siphra_sum value for both detectors.

    Returns
    -------
    pandas.DataFrame
        Matched events with columns prefixed A_ and B_.
    """

    A = (
        pd.read_csv(file_a)
        if not isinstance(file_a, pd.DataFrame)
        else file_a.copy()
    )

    B = (
        pd.read_csv(file_b)
        if not isinstance(file_b, pd.DataFrame)
        else file_b.copy()
    )

    # ------------------------------------------------------
    # Threshold filtering
    # ------------------------------------------------------

    if threshold is not None:

        A = A[A["Siphra_sum"] >= threshold].copy()
        B = B[B["Siphra_sum"] >= threshold].copy()

    A = A.reset_index(drop=True)
    B = B.reset_index(drop=True)

    # ------------------------------------------------------
    # Convert timestamps to ticks
    # ------------------------------------------------------

    ticks_A = (
        A["Time_sec"].to_numpy(dtype=np.int64) * CLOCK_FREQ
        + A["Time_sub"].to_numpy(dtype=np.int64)
    )

    ticks_B = (
        B["Time_sec"].to_numpy(dtype=np.int64) * CLOCK_FREQ
        + B["Time_sub"].to_numpy(dtype=np.int64)
        - offset_ticks
    )

    # ------------------------------------------------------
    # Sort events
    # ------------------------------------------------------

    order_A = np.argsort(ticks_A)
    order_B = np.argsort(ticks_B)

    A = A.iloc[order_A].reset_index(drop=True)
    B = B.iloc[order_B].reset_index(drop=True)

    ticks_A = ticks_A[order_A]
    ticks_B = ticks_B[order_B]

    nA = len(ticks_A)
    nB = len(ticks_B)

    if nA == 0 or nB == 0:
        return pd.DataFrame()

    tolerance_ticks = int(
        tolerance_ns * 1e-9 * CLOCK_FREQ
    )

    # ------------------------------------------------------
    # Build sparse bipartite matching graph
    # ------------------------------------------------------

    # Each A event can match valid B events or a dummy
    # unmatched column.
    graph = lil_matrix(
        (nA, nB + nA),
        dtype=np.float64
    )

    # Dummy cost must be greater than the maximum possible
    # total real matching cost, so cardinality is prioritized.
    dummy_cost = min(nA, nB) * (tolerance_ticks + 1) + 1

    for i, tA in enumerate(ticks_A):

        left = np.searchsorted(
            ticks_B,
            tA - tolerance_ticks,
            side="left"
        )

        right = np.searchsorted(
            ticks_B,
            tA + tolerance_ticks,
            side="right"
        )

        for j in range(left, right):

            dt = abs(int(tA) - int(ticks_B[j]))

            # +1 avoids zero-weight edges in sparse matrices.
            graph[i, j] = dt + 1

        # Allow this A event to remain unmatched.
        graph[i, nB + i] = dummy_cost

    # ------------------------------------------------------
    # Global minimum-cost assignment
    # ------------------------------------------------------

    graph = graph.tocsr()

    row_ind, col_ind = min_weight_full_bipartite_matching(
        graph
    )

    # Keep only real matches, not dummy assignments.
    valid = col_ind < nB

    row_ind = row_ind[valid]
    col_ind = col_ind[valid]

    # ------------------------------------------------------
    # Build output
    # ------------------------------------------------------

    A_matched = A.iloc[row_ind].reset_index(drop=True)
    B_matched = B.iloc[col_ind].reset_index(drop=True)

    dt_ticks = (
        ticks_A[row_ind] - ticks_B[col_ind]
    )

    matched = pd.concat(
        [
            A_matched.add_prefix("A_"),
            B_matched.add_prefix("B_")
        ],
        axis=1
    )

    matched["dt_ticks"] = dt_ticks
    matched["dt_ns"] = dt_ticks / CLOCK_FREQ * 1e9

    # Optional summed signal
    if (
        "A_Siphra_sum" in matched.columns
        and "B_Siphra_sum" in matched.columns
    ):
        matched["Siphra_sum"] = (
            matched["A_Siphra_sum"]
            + matched["B_Siphra_sum"]
        )

    print(f"Events in A: {nA}")
    print(f"Events in B: {nB}")
    print(f"Matched events: {len(matched)}")
    print(f"Unmatched A events: {nA - len(matched)}")
    print(f"Unmatched B events: {nB - len(matched)}")


    # ------------------------------------------------------
    # Save output
    # ------------------------------------------------------

    if output_path is not None:

        output_path = Path(output_path)

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        matched.to_csv(
            output_path,
            index=False
        )

        print(f"Matched events saved to: {output_path}")

    return matched

