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
