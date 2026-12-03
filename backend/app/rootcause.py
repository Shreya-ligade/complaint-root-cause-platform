"""Metadata association for clusters: lift + chi-square, with sample-size guards and explicit uncertainty."""
import pandas as pd
from scipy.stats import chi2_contingency

FACTORS = ["vendor", "region", "product_batch", "software_release"]
MIN_CLUSTER, MIN_SUPPORT, ALPHA, MIN_LIFT = 10, 5, 0.01, 1.5

def analyse_cluster(df: pd.DataFrame, in_cluster: pd.Series):
    """df: all complaints; in_cluster: boolean mask. Returns dict for a RootCause row."""
    n = int(in_cluster.sum()); best = None
    insufficient = lambda why: dict(verdict="Insufficient evidence", factor=None, value=None, support=0, lift=None, p_value=None,
        facts=f"Cluster has {n} complaints. {why}", association="No statistically supported association found.",
        hypothesis="None proposed.", recommended_action="Collect more complaints or metadata before investigating.", evidence=[])
    if n < MIN_CLUSTER: return insufficient(f"Minimum is {MIN_CLUSTER}.")
    for f in FACTORS:
        col = df[f].fillna("unknown")
        for val in col.unique():
            if val == "unknown": continue
            a = int(((col == val) & in_cluster).sum())          # in cluster with value
            b = n - a; c = int(((col == val) & ~in_cluster).sum()); d = int((~in_cluster).sum()) - c
            if a < MIN_SUPPORT or c + d == 0: continue
            base = (a + c) / len(df); lift = (a / n) / base
            try: p = float(chi2_contingency([[a, b], [c, d]])[1])
            except ValueError: continue
            if lift >= MIN_LIFT and p < ALPHA and (best is None or lift * a > best[0]):
                best = (lift * a, f, val, a, lift, p, base)
    if best is None: return insufficient("No metadata value was over-represented with lift ≥ %.1f and p < %.2f." % (MIN_LIFT, ALPHA))
    _, f, val, a, lift, p, base = best
    ev = df[in_cluster & (df[f] == val)].head(5)
    return dict(verdict="Candidate", factor=f, value=str(val), support=a, lift=round(lift, 2), p_value=float(f"{p:.3g}"),
        facts=f"{a} of {n} complaints in this cluster have {f} = {val}; that value is {base:.1%} of all complaints.",
        association=f"Over-represented {lift:.1f}x vs baseline (chi-square p = {p:.3g}). Association only; confounders not controlled.",
        hypothesis=f"{f} '{val}' may be contributing to this issue. Unverified until an analyst confirms.",
        recommended_action=f"Investigate {f} '{val}': inspect records, QA data and recent changes.",
        evidence=[{"complaint_id": int(r.id), "excerpt": r.description[:160]} for r in ev.itertuples()])
