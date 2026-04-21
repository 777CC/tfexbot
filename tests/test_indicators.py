from tfexbot.indicators import atr, donchian, ema, macd, rsi, sma


def test_sma_basic():
    out = sma([1, 2, 3, 4, 5], 3)
    assert out[:2] == [None, None]
    assert out[2] == 2.0
    assert out[3] == 3.0
    assert out[4] == 4.0


def test_ema_length_and_monotonicity():
    out = ema(list(range(1, 11)), 3)
    assert len(out) == 10
    nonnull = [v for v in out if v is not None]
    assert all(b > a for a, b in zip(nonnull, nonnull[1:]))


def test_rsi_extremes():
    up = rsi(list(range(1, 50)), 14)
    assert up[-1] == 100.0
    down = rsi(list(range(50, 0, -1)), 14)
    assert down[-1] == 0.0 or down[-1] < 1.0


def test_atr_positive():
    highs = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25]
    lows = [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24]
    closes = [9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5]
    out = atr(highs, lows, closes, 14)
    assert out[-1] is not None
    assert out[-1] > 0


def test_donchian_bands():
    highs = [1, 2, 3, 4, 5, 6]
    lows = [0, 1, 2, 3, 4, 5]
    up, dn = donchian(highs, lows, 3)
    assert up[2] == 3 and dn[2] == 0
    assert up[5] == 6 and dn[5] == 3


def test_macd_alignment():
    closes = [float(i) for i in range(1, 60)]
    line, sig, hist = macd(closes)
    assert len(line) == len(sig) == len(hist) == 59
    assert line[-1] is not None and sig[-1] is not None
