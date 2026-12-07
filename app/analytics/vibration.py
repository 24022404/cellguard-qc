"""Predictive maintenance from (simulated) accelerometer signals: RMS, kurtosis, FFT, fault-band energy,
3σ SPC limits from each machine's own baseline period, 8-increasing-points trend rule."""
import json

import numpy as np
from scipy.stats import kurtosis

from .. import db

BASELINE_N = 10
BAND_HZ = 3.0


def features(sig, fs: float, fault_hz: float) -> dict:
    x = np.asarray(sig, dtype=float)
    x = x - x.mean()
    rms = float(np.sqrt(np.mean(x ** 2)))
    amp = np.abs(np.fft.rfft(x)) * 2 / len(x)
    freq = np.fft.rfftfreq(len(x), 1 / fs)
    amp[0] = 0
    band = (freq >= fault_hz - BAND_HZ) & (freq <= fault_hz + BAND_HZ)
    return {"rms": rms, "kurtosis": float(kurtosis(x, fisher=False)), "peak_freq_hz": float(freq[int(np.argmax(amp))]),
            "band_energy": float(np.sum(amp[band] ** 2)), "freq": freq, "amp": amp}


def top_peaks(freq, amp, k=3, min_sep_hz=5.0):
    idx = np.argsort(amp)[::-1]
    peaks = []
    for i in idx:
        if all(abs(freq[i] - f) >= min_sep_hz for f, _ in peaks):
            peaks.append((float(freq[i]), float(amp[i])))
        if len(peaks) == k:
            break
    return peaks


def analyze_series(feats: list[dict], fault_hz: float) -> dict:
    rms = np.array([f["rms"] for f in feats])
    band = np.array([f["band_energy"] for f in feats])
    base = slice(0, min(BASELINE_N, len(feats)))
    ucl_rms = float(rms[base].mean() + 3 * rms[base].std(ddof=1)) if len(feats) >= 3 else float("inf")
    ucl_band = float(band[base].mean() + 3 * band[base].std(ddof=1)) if len(feats) >= 3 else float("inf")
    reasons = []
    if rms[-1] > ucl_rms:
        reasons.append(f"RMS {rms[-1]:.3f} > UCL {ucl_rms:.3f} (3σ baseline)")
    if band[-1] > ucl_band:
        reasons.append(f"Năng lượng dải {fault_hz:.0f}±{BAND_HZ:.0f} Hz {band[-1]:.4f} > UCL {ucl_band:.4f}")
    if len(rms) >= 9 and all(rms[i] > rms[i - 1] for i in range(len(rms) - 7, len(rms))):
        reasons.append("RMS tăng 8 điểm liên tiếp")
    status = "MAINTENANCE" if len(reasons) >= 2 or (reasons and rms[-1] > ucl_rms) else ("WARNING" if reasons else "OK")
    return {"status": status, "reasons": reasons, "ucl_rms": round(ucl_rms, 4), "ucl_band": round(ucl_band, 5)}


def machines_status(with_spectrum: bool = True) -> list[dict]:
    out = []
    with db.conn() as c:
        machines = [dict(r) for r in c.execute("SELECT * FROM machines ORDER BY machine")]
        for m in machines:
            rows = c.execute("SELECT t, fs, signal FROM vibration_samples WHERE machine=? ORDER BY t", (m["machine"],)).fetchall()
            if not rows:
                continue
            feats = [features(json.loads(r["signal"]), r["fs"], m["fault_hz"]) | {"t": r["t"]} for r in rows]
            res = analyze_series(feats, m["fault_hz"])
            last = feats[-1]
            item = {"machine": m["machine"], "station": m["station"], "rpm_hz": m["rpm_hz"], "fault_freq_hz": m["fault_hz"],
                    "rms_latest": round(last["rms"], 4), "band_energy_latest": round(last["band_energy"], 5),
                    "kurtosis_latest": round(last["kurtosis"], 3), "peak_freq_hz": round(last["peak_freq_hz"], 1),
                    "peaks": [{"freq": round(f, 1), "amp": round(a, 4)} for f, a in top_peaks(last["freq"], last["amp"])],
                    "rms_trend": [{"t": f["t"], "rms": round(f["rms"], 4), "band": round(f["band_energy"], 5)} for f in feats],
                    **res}
            if with_spectrum:
                sel = last["freq"] <= 500
                item["spectrum"] = {"freq": [round(float(v), 1) for v in last["freq"][sel][::2]],
                                    "amp": [round(float(v), 4) for v in last["amp"][sel][::2]]}
            out.append(item)
    return out
