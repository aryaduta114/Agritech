import time
import network
import urequests
import ujson
from machine import ADC, Pin
import dht

from secrets import WIFI_SSID, WIFI_PASS, SERVER_URL

DEVICE_ID = "ritx-node-01"
PUMP_CMD_URL = SERVER_URL.rstrip("/") + "/pump/command?device_id=" + DEVICE_ID

# --- KONFIGURASI PIN ---
sensor = dht.DHT11(Pin(4))                  # Pin D4 / GPIO 4
soil_adc = ADC(Pin(34))                     # Pin D34 / GPIO 34 (ADC1)
soil_adc.atten(ADC.ATTN_11DB)

rain_vcc = Pin(25, Pin.OUT, value=1)        # Sumber daya 3.3V untuk FC-37 -> Pin D25 / GPIO 25
rain_gnd = Pin(33, Pin.OUT, value=0)        # Jalur GND virtual untuk FC-37 -> Pin D33 / GPIO 33
rain_sensor = Pin(27, Pin.IN, Pin.PULL_UP)  # Modul Hujan FC-37 (DO) -> Pin D27 / GPIO 27

relay_pump = Pin(26, Pin.OUT, value=1)      # Modul Relay 5V (Active-LOW) -> Pin D26 / GPIO 26
led_status = Pin(2, Pin.OUT, value=0)       # LED Biru Onboard ESP32 (Indikator Pompa)

time.sleep_ms(100)  # Stabilisasi daya modul FC-37 saat boot

# --- KALIBRASI & AMBANG BATAS ---
DRY_VAL = 2615  # 0% kelembapan
WET_VAL = 1600  # 100% kelembapan
SOIL_AUTO_ON_THRESHOLD = 30.0   # Nyala otomatis jika tanah < 30%
SOIL_AUTO_OFF_THRESHOLD = 50.0  # Mati otomatis jika tanah >= 50%

pump_is_on = False
pump_mode = "AUTO"
manual_pump_on = False


def raw_to_soil_percent(raw):
    return round(
        max(
            0.0,
            min(
                100.0,
                (DRY_VAL - raw) / (DRY_VAL - WET_VAL) * 100.0,
            ),
        ),
        1,
    )


def read_soil_moisture(adc=soil_adc):
    raw = adc.read()
    return raw_to_soil_percent(raw)


def set_pump(state):
    global pump_is_on
    pump_is_on = state
    relay_pump.value(0 if state else 1)  # Relay Active-LOW (0 = ON, 1 = OFF)
    led_status.value(1 if state else 0)  # LED Onboard (1 = ON, 0 = OFF)


def fetch_pump_command():
    global pump_mode, manual_pump_on
    res = None
    try:
        res = urequests.get(PUMP_CMD_URL, timeout=2)
        if res.status_code == 200:
            data = res.json()
            mode = str(data.get("mode", "AUTO")).upper()
            if mode in ("AUTO", "MANUAL"):
                pump_mode = mode
            manual_pump_on = bool(data.get("manual_on", False))
    except Exception as err:
        print("Gagal ambil command pompa:", err)
    finally:
        if res is not None:
            res.close()


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("Menghubungkan ke Wi-Fi:", WIFI_SSID, end="")
        wlan.connect(WIFI_SSID, WIFI_PASS)
        retry = 0
        while not wlan.isconnected() and retry < 20:
            print(".", end="")
            time.sleep(0.5)
            retry += 1
        if wlan.isconnected():
            print("\nWi-Fi Terhubung! IP ESP32:", wlan.ifconfig()[0])
        else:
            print("\nGagal konek Wi-Fi (cek band 2.4 GHz & password)!")
    return wlan.isconnected()


def main():
    last_suhu = None
    last_kelembapan = None

    while True:
        try:
            if not connect_wifi():
                time.sleep(3)
                continue

            fetch_pump_command()

            try:
                sensor.measure()
                last_suhu = sensor.temperature()
                last_kelembapan = sensor.humidity()
            except OSError as dht_err:
                print("DHT11 timeout, mempertahankan nilai terakhir:", dht_err)

            kelembapan_tanah = read_soil_moisture()
            is_raining = rain_sensor.value() == 0

            # Logika Mode MANUAL vs AUTO
            if pump_mode == "MANUAL":
                set_pump(manual_pump_on)
            else:
                if is_raining:
                    set_pump(False)
                elif kelembapan_tanah < SOIL_AUTO_ON_THRESHOLD:
                    set_pump(True)
                elif kelembapan_tanah >= SOIL_AUTO_OFF_THRESHOLD:
                    set_pump(False)

            if last_suhu is None or last_kelembapan is None:
                print("Menunggu pembacaan DHT11 valid pertama...")
                time.sleep(2)
                continue

            payload = {
                "device_id": DEVICE_ID,
                "suhu_udara": last_suhu,
                "kelembapan_udara": last_kelembapan,
                "kelembapan_tanah": kelembapan_tanah,
                "ph_air": None,
                "is_raining": is_raining,
                "pump_active": pump_is_on,
            }

            print(
                f"[{pump_mode}] Suhu: {last_suhu}°C | Udara: {last_kelembapan}% | "
                f"Tanah: {kelembapan_tanah}% | Hujan: {'Ya' if is_raining else 'Tidak'} | "
                f"Pompa/LED: {'ON' if pump_is_on else 'OFF'}"
            )

            res = None
            try:
                res = urequests.post(
                    SERVER_URL,
                    data=ujson.dumps(payload),
                    headers={"Content-Type": "application/json"},
                    timeout=3,
                )
                print("Status Server:", res.status_code)
            finally:
                if res is not None:
                    res.close()

        except OSError as e:
            print("Gagal koneksi / kirim data:", e)

        time.sleep(5)


main()