import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

def match_events(
    file1,
    file2,
    output_path="matched_events.csv",
    tolerance=999,
    threshold=0
):
    """
    Fast matching of coincident detector events.

    Parameters
    ----------
    file1 : filepath
    file2 : filepath

    output_path : str

    tolerance : int
        Maximum allowed subsecond difference

    Returns
    -------
    matched_df : pandas.DataFrame
    """

    # ==========================================================
    # CREATE FULL TIMESTAMPS
    # ==========================================================

    CLOCK_FREQ = 40000000

    file1 = pd.read_csv(file1).copy()
    file2 = pd.read_csv(file2).copy()

    
    

    file1["timestamp"] = (
        file1["Time_sec"] +
        file1["Time_sub"] / CLOCK_FREQ
    )

    file2["timestamp"] = (
        file2["Time_sec"] +
        file2["Time_sub"] / CLOCK_FREQ
    )

    # ==========================================================
    # SORT FOR merge_asof
    # ==========================================================


    #file1 = file1[file1["Siphra_sum"] > threshold].sort_values("timestamp")
    #file2 = file2[file2["Siphra_sum"] > threshold].sort_values("timestamp")
    file1 = file1.sort_values("timestamp")
    file2 = file2.sort_values("timestamp")

    print(file1)
    print(file2)

    # ==========================================================
    # CONVERT TOLERANCE
    # ==========================================================

    tolerance_time = tolerance / CLOCK_FREQ

    # ==========================================================
    # MATCH EVENTS
    # ==========================================================


    
    matched_df = pd.merge_asof(
        file1,
        file2,
        on="timestamp",
        tolerance=tolerance_time,
        direction="nearest",
        suffixes=("_A", "_B")
    )

    # ==========================================================
    # REMOVE UNMATCHED ROWS
    # ==========================================================

    matched_df = matched_df.dropna()

    # ==========================================================
    # COMPUTE SUBSECOND DIFFERENCE
    # ==========================================================

    #matched_df["subsec_difference"] = np.abs(
    #    matched_df["Time_sub_A"] -
    #    matched_df["Time_sub_B"])

    matched_df["subsec_difference"] = matched_df["Time_sub_A"] - matched_df["Time_sub_B"]

    # ==========================================================
    # COMBINED SUM
    # ==========================================================

    matched_df["Siphra_sum"] = (
        matched_df["Siphra_sum_A"] +
        matched_df["Siphra_sum_B"]
    )

    matched_df["Manual_sum"] = (
        matched_df["Manual_sum_A"] +
        matched_df["Manual_sum_B"]
    )

    # ==========================================================
    # MATCH STATISTICS
    # ==========================================================
    
    n_file1 = len(file1)
    n_file2 = len(file2)
    
    n_matched = len(matched_df)
    
    discarded_file1 = n_file1 - n_matched
    discarded_file2 = n_file2 - n_matched
    
    print("\n========== MATCH RESULTS ==========")
    print(f"Events in file A:     {n_file1}")
    print(f"Events in file B:     {n_file2}")
    print(f"Matched events:       {n_matched}")
    print(f"Discarded from A:     {discarded_file1}")
    print(f"Discarded from B:     {discarded_file2}")
    
    print(f"\nMatch fraction A: {100*n_matched/n_file1:.2f}%")
    print(f"Match fraction B: {100*n_matched/n_file2:.2f}%")

    # ==========================================================
    # SAVE CSV
    # ==========================================================

    matched_df.to_csv(output_path, index=False)

    print(f"Saved {len(matched_df)} matched events")
    print(f"Output file: {output_path}")

    return matched_df



def load(path):
    df = pd.read_csv(path)
    df["ticks"] = df["Time_sec"].astype("int64") * CLOCK_FREQ + df["Time_sub"].astype("int64")
    return df.sort_values("ticks").reset_index(drop=True)

def match_events_2(file1, file2, output_path="matched_events.csv",
                 tolerance=999, offset=0, threshold=None):
    """
    offset: ticks to subtract from B so true coincidences sit near 0
            (find it from the histogram of ticks_A - ticks_B).
    threshold: applied AFTER matching, to the pair.
    """
    A = load(file1); B = load(file2)
    B["ticks"] = B["ticks"] - offset
    A["idA"] = A.index; B["idB"] = B.index

    a = A[["ticks", "idA"]]
    b = B[["ticks", "idB"]]

    # nearest B for each A, and nearest A for each B
    a2b = pd.merge_asof(a, b.assign(ticks_B=b["ticks"]), on="ticks",
                        tolerance=tolerance, direction="nearest")
    b2a = pd.merge_asof(b, a.rename(columns={"idA": "idA_back"}), on="ticks",
                        tolerance=tolerance, direction="nearest")

    # keep only mutual nearest neighbours -> one-to-one pairs
    pairs = a2b.dropna(subset=["idB"]).astype({"idB": "int64"})
    pairs = pairs.merge(b2a[["idB", "idA_back"]], on="idB")
    pairs = pairs[pairs["idA_back"] == pairs["idA"]][["idA", "idB"]]

    matched = (pairs
               .merge(A.add_suffix("_A"), left_on="idA", right_on="idA_A")
               .merge(B.add_suffix("_B"), left_on="idB", right_on="idB_B"))

    matched["dt_ticks"] = matched["ticks_A"] - matched["ticks_B"]   # signed, exact
    matched["Siphra_sum"] = matched["Siphra_sum_A"] + matched["Siphra_sum_B"]
    matched["Manual_sum"] = matched["Manual_sum_A"] + matched["Manual_sum_B"]

    if threshold is not None:
        matched = matched[(matched["Siphra_sum_A"] > threshold) &
                          (matched["Siphra_sum_B"] > threshold)]

    n_m = len(matched)
    print(f"A: {len(A)}  B: {len(B)}  matched: {n_m}")
    print(f"Match fraction A: {100*n_m/len(A):.2f}%  B: {100*n_m/len(B):.2f}%")

    matched.to_csv(output_path, index=False)
    return matched

