import time
import network
import urequests
import ujson
from machine import ADC, Pin
import dht

from secrets import WIFI_SSID, WIFI_PASS, SERVER_URL

DEVICE_ID = "ritx-node-01"
sensor = dht.DHT11(Pin(4))  # Pin D4 / GPIO 4

soil_adc = ADC(Pin(34))  # Pin D34 / GPIO 34 (ADC1)
soil_adc.atten(ADC.ATTN_11DB)

DRY_VAL = 2615  # 0% kelembapan
WET_VAL = 1600  # 100% kelembapan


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


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("Menghubungkan ke Wi-Fi...", end="")
        wlan.connect(WIFI_SSID, WIFI_PASS)
        while not wlan.isconnected():
            print(".", end="")
            time.sleep(0.5)
        print("\nWi-Fi Terhubung! IP ESP32:", wlan.ifconfig()[0])


def main():
    connect_wifi()
    last_suhu = None
    last_kelembapan = None

    while True:
        try:
            connect_wifi()

            try:
                sensor.measure()
                last_suhu = sensor.temperature()
                last_kelembapan = sensor.humidity()
            except OSError as dht_err:
                print("DHT11 timeout, mempertahankan nilai terakhir:", dht_err)

            kelembapan_tanah = read_soil_moisture()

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
            }

            print(
                f"Membaca -> Suhu: {last_suhu}°C | Kelembapan: {last_kelembapan}% | Tanah: {kelembapan_tanah}%"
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


if __name__ == "__main__":
    main()
