"""Wi-Fi information collector - RSSI, channel, band, noise floor (OS-aware)."""

import asyncio
import platform
import subprocess
import re
from typing import Dict, Any, Optional


# Frequency-to-channel lookup table for common WiFi frequencies (MHz)
WIFI_FREQ_TO_CHANNEL = {
    # 2.4 GHz band
    2412: 1, 2417: 2, 2422: 3, 2427: 4, 2432: 5, 2437: 6,
    2442: 7, 2447: 8, 2452: 9, 2457: 10, 2462: 11, 2467: 12,
    2472: 13, 2484: 14,
    # 5 GHz band (common channels)
    5035: 7, 5040: 8, 5045: 9, 5055: 11, 5060: 12, 5080: 16,
    5160: 32, 5170: 34, 5180: 36, 5190: 38, 5200: 40, 5210: 42,
    5220: 44, 5230: 46, 5240: 48, 5250: 50, 5260: 52, 5270: 54,
    5280: 56, 5290: 58, 5300: 60, 5310: 62, 5320: 64,
    5340: 68, 5480: 96, 5500: 100, 5510: 102, 5520: 104,
    5530: 106, 5540: 108, 5550: 110, 5560: 112, 5570: 114,
    5580: 116, 5590: 118, 5600: 120, 5610: 122, 5620: 124,
    5630: 126, 5640: 128, 5660: 132, 5670: 134, 5680: 136,
    5690: 138, 5700: 140, 5710: 142, 5720: 144,
    5745: 149, 5755: 151, 5765: 153, 5775: 155, 5785: 157,
    5795: 159, 5805: 161, 5815: 163, 5825: 165,
    5835: 167, 5845: 169, 5855: 171, 5865: 173,
    5875: 175, 5885: 177,
    # 6 GHz band (Wi-Fi 6E)
    5955: 1, 5975: 5, 5995: 9, 6015: 13, 6035: 17, 6055: 21,
    6075: 25, 6095: 29, 6115: 33, 6135: 37, 6155: 41, 6175: 45,
    6195: 49, 6215: 53, 6235: 57, 6255: 61, 6275: 65, 6295: 69,
    6315: 73, 6335: 77, 6355: 81, 6375: 85, 6395: 89, 6415: 93,
    6435: 97, 6455: 101, 6475: 105, 6495: 109, 6515: 113, 6535: 117,
    6555: 121, 6575: 125, 6595: 129, 6615: 133, 6635: 137, 6655: 141,
    6675: 145, 6695: 149, 6715: 153, 6735: 157, 6755: 161, 6775: 165,
    6795: 169, 6815: 173, 6835: 177, 6855: 181, 6875: 185, 6895: 189,
    6915: 193, 6935: 197, 6955: 201, 6975: 205, 6995: 209, 7015: 213,
    7035: 217, 7055: 221, 7075: 225, 7095: 229, 7115: 233,
}


def freq_to_channel(freq: float) -> int:
    """Convert frequency (MHz) to WiFi channel number using lookup table.

    Falls back to approximate formula for frequencies not in the table.

    Args:
        freq: Frequency in MHz

    Returns:
        Channel number
    """
    freq_int = int(round(freq))
    if freq_int in WIFI_FREQ_TO_CHANNEL:
        return WIFI_FREQ_TO_CHANNEL[freq_int]
    # Fallback: approximate for 2.4 GHz
    if freq_int < 3000:
        return (freq_int - 2412) // 5 + 1
    # Fallback: approximate for 5 GHz
    return (freq_int - 5000) // 5 + 36


def _get_wifi_info_macos() -> Dict[str, Any]:
    """Get Wi-Fi info on macOS using airport command."""
    try:
        # macOS airport utility path
        airport_path = "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport"

        result = subprocess.run(
            [airport_path, "-I"],
            capture_output=True, text=True, timeout=10,
        )

        info = {}
        for line in result.stdout.split('\n'):
            if 'agrCtlRSSI:' in line:
                info['rssi'] = int(line.split(':')[1].strip())
            elif 'agrCtlNoise:' in line:
                info['noise_floor'] = int(line.split(':')[1].strip())
            elif 'channel:' in line:
                info['channel'] = int(line.split(':')[1].strip())
            elif 'op_mode:' in line:
                info['op_mode'] = line.split(':')[1].strip()
            elif 'link_speed:' in line:
                val = line.split(':')[1].strip()
                try:
                    info['link_speed_mbps'] = int(float(val))
                except (ValueError, TypeError):
                    info['link_speed_mbps'] = None
            elif 'SSID:' in line:
                info['ssid'] = line.split(':')[1].strip()

        # Determine band from channel
        channel = info.get('channel', 0)
        if channel > 0:
            if channel <= 14:
                info['band'] = "2.4"
            elif channel <= 165:
                info['band'] = "5"
            else:
                info['band'] = "6"

        return info
    except Exception as e:
        return {"error": str(e)}


def _get_wifi_info_linux() -> Dict[str, Any]:
    """Get Wi-Fi info on Linux using iwconfig/iw."""
    info = {}
    try:
        # Try iw (newer) first
        result = subprocess.run(
            ["iw", "dev", "wlan0", "link"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0:
            for line in result.stdout.split('\n'):
                if 'signal:' in line:
                    match = re.search(r'-?\d+', line)
                    if match:
                        info['rssi'] = int(match.group())
                elif 'freq:' in line:
                    freq = int(re.search(r'\d+', line).group())
                    if freq < 3000:
                        info['band'] = "2.4"
                    else:
                        info['band'] = "5"

        # Get channel info
        result = subprocess.run(
            ["iw", "dev", "wlan0", "info"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0:
            for line in result.stdout.split('\n'):
                if 'channel' in line.lower():
                    match = re.search(r'channel\s+(\d+)', line, re.IGNORECASE)
                    if match:
                        info['channel'] = int(match.group(1))

    except FileNotFoundError:
        pass  # iw not available

    if not info:
        try:
            result = subprocess.run(
                ["iwconfig"],
                capture_output=True, text=True, timeout=10,
            )
            # Parse iwconfig output
            rssi_match = re.search(r'Signal level=(-?\d+)', result.stdout)
            if rssi_match:
                info['rssi'] = int(rssi_match.group(1))

            freq_match = re.search(r'Frequency:(\d+\.\d+)', result.stdout)
            if freq_match:
                freq = float(freq_match.group(1))
                info['channel'] = freq_to_channel(freq)
                info['band'] = "2.4" if freq < 3000 else "5"

            bitrate_match = re.search(r'Bit Rate[:=](\d+)', result.stdout)
            if bitrate_match:
                info['link_speed_mbps'] = int(bitrate_match.group(1))
        except FileNotFoundError:
            pass

    return info or {"error": "No Wi-Fi tools available"}


def _get_wifi_info_windows() -> Dict[str, Any]:
    """Get Wi-Fi info on Windows using netsh."""
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True, text=True, timeout=10,
        )

        info = {}
        for line in result.stdout.split('\n'):
            if 'Signal' in line:
                # Windows reports signal as percentage
                pct = re.search(r':\s*(\d+)%', line)
                if pct:
                    # Convert percentage to approximate RSSI
                    # Rough approximation: -100 + (pct * 0.5)
                    info['rssi'] = -100 + int(pct.group(1)) // 2
                    info['signal_pct'] = int(pct.group(1))
            elif 'Channel' in line:
                ch = re.search(r':\s*(\d+)', line)
                if ch:
                    info['channel'] = int(ch.group(1))
            elif 'Radio type' in line or 'Band' in line:
                if '802.11a' in line or '802.11ac' in line or '802.11ax' in line:
                    info['band'] = "5"
                elif '802.11b' in line or '802.11g' in line or '802.11n' in line:
                    # Could be either band, use channel to determine
                    pass
            elif 'Receive rate' in line or 'Transmit rate' in line:
                rate = re.search(r':\s*(\d+)', line)
                if rate and 'link_speed_mbps' not in info:
                    info['link_speed_mbps'] = int(rate.group(1))
            elif 'SSID' in line and 'BSSID' not in line:
                val = line.split(':')
                if len(val) > 1:
                    info['ssid'] = val[1].strip()

        # Determine band from channel
        channel = info.get('channel', 0)
        if channel > 0 and 'band' not in info:
            if channel <= 14:
                info['band'] = "2.4"
            else:
                info['band'] = "5"

        return info
    except Exception as e:
        return {"error": str(e)}


async def get_wifi_info() -> Dict[str, Any]:
    """Get Wi-Fi connection information (OS-aware).

    Gracefully degrades on platforms without Wi-Fi (e.g., AWS/VPS).

    Returns:
        Dict with rssi, channel, band, link_speed_mbps, ssid, noise_floor
    """
    def do_get():
        system = platform.system()
        if system == "Darwin":
            return _get_wifi_info_macos()
        elif system == "Linux":
            return _get_wifi_info_linux()
        elif system == "Windows":
            return _get_wifi_info_windows()
        else:
            return {"error": f"Unsupported platform: {system}"}

    return await asyncio.to_thread(do_get)


def get_signal_quality_label(rssi: Optional[int]) -> str:
    """Get human-readable signal quality label from RSSI value.

    Args:
        rssi: Signal strength in dBm (negative number)

    Returns:
        Quality label string
    """
    if rssi is None:
        return "Unknown"
    if rssi >= -50:
        return "Excellent"
    elif rssi >= -60:
        return "Good"
    elif rssi >= -70:
        return "Fair"
    else:
        return "Poor"


async def collect_and_store_wifi(
    conn,
    session_id: int,
) -> Dict[str, Any]:
    """Get Wi-Fi info and store results.

    Args:
        conn: SQLite connection object
        session_id: Current session ID

    Returns:
        Wi-Fi info results
    """
    from storage.models import insert_metric

    result = await get_wifi_info()

    if result.get("error"):
        return result

    if result.get("rssi") is not None:
        insert_metric(
            conn, session_id, "wifi_rssi",
            "Wi-Fi", result["rssi"], "dBm",
        )

    if result.get("link_speed_mbps") is not None:
        insert_metric(
            conn, session_id, "wifi_link_speed",
            "Wi-Fi", result["link_speed_mbps"], "Mbps",
        )

    if result.get("channel") is not None:
        insert_metric(
            conn, session_id, "wifi_channel",
            "Wi-Fi", result["channel"], "int",
        )

    if result.get("noise_floor") is not None:
        insert_metric(
            conn, session_id, "wifi_noise_floor",
            "Wi-Fi", result["noise_floor"], "dBm",
        )

    return result
