import pandas as pd
import numpy as np

CLOCK_FREQ = 40_000_000

def load(path):
    df = pd.read_csv(path)
    df["ticks"] = df["Time_sec"].astype("int64") * CLOCK_FREQ + df["Time_sub"].astype("int64")
    return df.sort_values("ticks").reset_index(drop=True)

def match_events(file1, file2, output_path="matched_events.csv",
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

if __name__ == "__main__"

    import matplotlib.pyplot as plt
    A = load("a.csv"); B = load("b.csv")
    # for each A event, difference to the nearest B event
    idx = np.searchsorted(B["ticks"].values, A["ticks"].values)
    idx = np.clip(idx, 1, len(B) - 1)
    left, right = B["ticks"].values[idx-1], B["ticks"].values[idx]
    nearest = np.where(np.abs(A["ticks"].values - left) < np.abs(A["ticks"].values - right), left, right)
    dt = A["ticks"].values - nearest
    plt.hist(dt[np.abs(dt) < 40000], bins=400); plt.xlabel("ticks_A - ticks_B")
    plt.show()