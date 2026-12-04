"""K4 receive-only SSNR reset. The caller owns and serializes the CAT session."""
from statistics import median
from time import sleep


def read_status(cat):
    """Read the Main receiver and take three high-resolution meter samples."""
    frequency = cat.query("FA", "[0-9]{11}")
    mode = cat.query("MD", "[0-9]")
    level = cat.query("NRS", "(?:[01][0-9]|2[0-5])[012]")
    if cat.query("TQ", "[01]") != "0":
        raise ValueError("Wait until the K4 is back in receive.")
    readings = []
    for _ in range(3):
        readings.append(int(cat.query("SMH", "[+-][0-9]{3}")))
        sleep(0.08)
    if (cat.query("FA", "[0-9]{11}"), cat.query("MD", "[0-9]"), cat.query("TQ", "[01]")) != (frequency, mode, "0"):
        raise ValueError("The K4 changed frequency, mode, or transmit state. Check it again.")
    return {"hz": int(frequency), "mode": mode, "level": int(level[:2]),
            "ssnr_active": level[2] == "1", "dbm": int(median(readings))}


def reset_here(cat, expected_hz):
    """Request the documented Main SSNR reset at the operator-checked frequency."""
    status = read_status(cat)
    if status["mode"] not in ("1", "2"):
        raise ValueError("Set the Main receiver to USB or LSB.")
    if not status["ssnr_active"]:
        raise ValueError("Turn on SSNR for the Main receiver, then check the radio again.")
    if status["hz"] != expected_hz:
        raise ValueError("The frequency changed. Check the radio again at a quiet spot.")
    if cat.query("NRS", "(?:[01][0-9]|2[0-5])[012]")[-1] != "1" or cat.query("TQ", "[01]") != "0":
        raise ValueError("SSNR or receive state changed. Check the radio again.")
    cat.send("NRS~;")
    # A readback is an ordered CAT round trip, but cannot prove the DSP's result.
    try:
        cat.query("TQ", "[01]")
    except (OSError, ValueError) as error:
        raise ValueError(f"Reset sent, but the follow-up could not be verified. Check the K4. {error}") from error
    return status


SCAN_BANDS = (
    (1_800_000, 2_000_000), (3_500_000, 4_000_000), (7_000_000, 7_300_000),
    (14_000_000, 14_350_000), (18_068_000, 18_168_000), (21_000_000, 21_450_000),
    (24_890_000, 24_990_000), (28_000_000, 29_700_000), (50_000_000, 54_000_000),
)


class ScanCancelled(ValueError):
    pass


def scan_candidates(hz):
    for low, high in SCAN_BANDS:
        if low <= hz <= high:
            return [hz + offset for offset in range(-9_000, 9_001, 3_000) if low <= hz + offset <= high]
    raise ValueError("Tune Main to a supported amateur band before scanning.")


def scan_and_reset(cat, expected_hz, cancelled, progress):
    """Sample Main in a bounded window, reset at the quietest spot, and restore VFO A."""
    start = read_status(cat)
    if start["hz"] != expected_hz or start["mode"] not in ("1", "2") or not start["ssnr_active"]:
        raise ValueError("Check Main again. The starting frequency, SSB mode and active SSNR are required.")
    candidates = scan_candidates(expected_hz)
    last_confirmed = expected_hz
    pending = None
    reset_attempted = False
    test_enable_attempted = False

    def guard(require_test=True):
        if cancelled():
            raise ScanCancelled("Scan cancelled.")
        if cat.query("FA", "[0-9]{11}") != f"{last_confirmed:011d}":
            raise ValueError("VFO A was moved outside the scan.")
        if cat.query("LK", "[01]") != "0":
            raise ValueError("Unlock VFO A to scan.")
        if cat.query("MD", "[0-9]") != start["mode"] or cat.query("NRS", "(?:[01][0-9]|2[0-5])[012]") != f'{start["level"]:02d}1':
            raise ValueError("The Main receiver’s mode or SSNR setting changed.")
        if require_test and cat.query("TS", "[01]") != "1":
            raise ValueError("TX TEST is off. The scan was stopped.")
        if cat.query("TQ", "[01]") != "0":
            raise ValueError("The K4 left receive during the scan.")
        if cancelled():
            raise ScanCancelled("Scan cancelled.")

    def tune(hz):
        nonlocal last_confirmed, pending
        guard()
        if hz == last_confirmed:
            return
        pending = hz
        cat.send(f"FA{hz:011d};")
        if cat.query("FA", "[0-9]{11}") != f"{hz:011d}":
            raise ValueError("The scan frequency was not confirmed.")
        last_confirmed, pending = hz, None
        sleep(0.25)

    def restore():
        if last_confirmed == expected_hz and pending is None:
            return
        actual = int(cat.query("FA", "[0-9]{11}"))
        if actual == expected_hz:
            return
        if actual not in (last_confirmed, pending):
            raise ValueError("VFO A was moved outside the scan. The new frequency was left in place.")
        if cat.query("LK", "[01]") != "0" or cat.query("TQ", "[01]") != "0":
            raise ValueError("VFO A is locked or the radio is out of receive.")
        cat.send(f"FA{expected_hz:011d};")
        if cat.query("FA", "[0-9]{11}") != f"{expected_hz:011d}":
            raise ValueError("The starting frequency was not confirmed.")

    def restore_test_mode():
        if not test_enable_attempted or cat.query("TS", "[01]") == "0":
            return
        if cat.query("TQ", "[01]") != "0":
            raise ValueError("The K4 is out of receive.")
        cat.send("TS0;")
        # Read a different field first so a SET response cannot satisfy readback.
        cat.query("TQ", "[01]")
        if cat.query("TS", "[01]") != "0":
            raise ValueError("The K4 still reports TX TEST on.")

    try:
        try:
            guard(require_test=False)
            if cat.query("TS", "[01]") == "0":
                if cancelled():
                    raise ScanCancelled("Scan cancelled.")
                if cat.query("TQ", "[01]") != "0":
                    raise ValueError("Wait until the K4 is back in receive.")
                test_enable_attempted = True
                cat.send("TS1;")
                cat.query("TQ", "[01]")
                if cat.query("TS", "[01]") != "1":
                    raise ValueError("Could not confirm TX TEST. The scan did not start.")
            samples = []
            for index, hz in enumerate(candidates, 1):
                progress(f"Sampling {index} of {len(candidates)} · {hz / 1e6:.6f} MHz")
                tune(hz)
                reading = read_status(cat)
                if reading["hz"] != hz:
                    raise ValueError("VFO A was moved while sampling.")
                samples.append((reading["dbm"], abs(hz - expected_hz), hz))
            dbm, _, quietest = min(samples)
            progress(f"Calibrating at {quietest / 1e6:.6f} MHz · {dbm} dBm")
            tune(quietest)
            guard()
            reset_attempted = True
            cat.send("NRS~;")
            cat.query("TQ", "[01]")
        finally:
            try:
                restore()
            except (OSError, ValueError) as error:
                outcome = "The reset may have been sent. " if reset_attempted else ""
                test_note = " Check TX TEST on the K4 before resuming operation." if test_enable_attempted else ""
                raise ValueError(f"{outcome}Could not restore {expected_hz / 1e6:.6f} MHz. {error}{test_note}") from error
            try:
                restore_test_mode()
            except (OSError, ValueError) as error:
                outcome = "The reset may have been sent. " if reset_attempted else ""
                raise ValueError(f"{outcome}Could not restore TX TEST to off. Check TX TEST on the K4. {error}") from error
    except ScanCancelled:
        return {"cancelled": True}
    except (OSError, ValueError) as error:
        if reset_attempted and "Could not restore" not in str(error):
            raise ValueError(f"The reset may have been sent. Check the K4. {error}") from error
        raise
    return {**start, "scan_hz": quietest, "scan_dbm": dbm, "scan_count": len(samples)}
