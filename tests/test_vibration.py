import numpy as np

from app.analytics import vibration


def _sig(fault_amp=0.0, seed=0, fs=1000):
    rng = np.random.default_rng(seed)
    t = np.arange(fs) / fs
    return 0.5 * np.sin(2 * np.pi * 25 * t) + fault_amp * np.sin(2 * np.pi * 87 * t) + rng.normal(0, 0.1, fs)


def test_fft_finds_87hz_peak():
    f = vibration.features(_sig(1.0), 1000, 87)
    assert abs(f["peak_freq_hz"] - 87) <= 1
    peaks = [p for p, _ in vibration.top_peaks(f["freq"], f["amp"])]
    assert any(abs(p - 87) <= 1 for p in peaks) and any(abs(p - 25) <= 1 for p in peaks)


def test_healthy_machine_ok():
    feats = [vibration.features(_sig(0, s), 1000, 87) for s in range(25)]
    assert vibration.analyze_series(feats, 87)["status"] == "OK"


def test_bearing_fault_triggers_maintenance():
    feats = [vibration.features(_sig(0, s), 1000, 87) for s in range(15)]
    feats += [vibration.features(_sig(0.05 * k, 100 + k), 1000, 87) for k in range(1, 16)]
    r = vibration.analyze_series(feats, 87)
    assert r["status"] == "MAINTENANCE"
    assert any("dải" in x for x in r["reasons"])


def test_rms_8_increasing_rule():
    feats = [{"rms": 1.0 + 0.001 * (i % 2), "band_energy": 0.0} for i in range(10)]
    feats += [{"rms": 1.0 + 0.0005 * k, "band_energy": 0.0} for k in range(1, 10)]
    r = vibration.analyze_series(feats, 87)
    assert "RMS tăng 8 điểm liên tiếp" in r["reasons"]
