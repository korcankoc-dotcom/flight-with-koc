import datetime as dt
from urllib.parse import quote_plus

import pandas as pd
import requests
import streamlit as st

KALKIS = {
    "Ankara (ESB)": "ESB",
    "İstanbul Sabiha Gökçen (SAW)": "SAW",
    "İstanbul Havalimanı (IST)": "IST",
    "İzmir (ADB)": "ADB",
    "Antalya (AYT)": "AYT",
}
VARIS = {
    "Londra": "LHR,LGW,STN,LTN", "Manchester": "MAN", "Birmingham": "BHX",
    "Edinburgh": "EDI", "Dublin": "DUB", "Paris": "CDG,ORY,BVA",
    "Amsterdam": "AMS", "Brüksel": "BRU,CRL", "Berlin": "BER",
    "Münih": "MUC", "Frankfurt": "FRA", "Köln": "CGN", "Viyana": "VIE",
    "Zürih": "ZRH", "Roma": "FCO,CIA", "Milano": "MXP,LIN,BGY",
    "Venedik": "VCE,TSF", "Barselona": "BCN", "Madrid": "MAD",
    "Lizbon": "LIS", "Atina": "ATH", "Prag": "PRG", "Budapeşte": "BUD",
    "Varşova": "WAW,WMI", "Kopenhag": "CPH", "Stockholm": "ARN",
    "Oslo": "OSL",
}
AKTARMA = {"Farketmez": 0, "Sadece direkt": 1, "En fazla 1 aktarma": 2,
           "Sadece aktarmalı": 0}


@st.cache_data(ttl=3600, show_spinner=False)
def ara(kalkis, varis, tarih, stops, yetiskin, _key):
    """Tek bir SerpApi araması (tek yön). Aynı arama 1 saat önbellekte kalır."""
    params = {
        "engine": "google_flights", "type": 2, "departure_id": kalkis,
        "arrival_id": varis, "outbound_date": tarih, "stops": stops,
        "adults": yetiskin, "currency": "TRY", "hl": "tr", "gl": "tr",
        "sort_by": 2, "deep_search": "true", "api_key": _key,
    }
    # Hata metinlerinde API anahtarı görünmesin diye istisnalar sadeleştirilir.
    try:
        r = requests.get("https://serpapi.com/search.json", params=params, timeout=90)
        veri = r.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError("Bağlantı hatası, tekrar deneyin.") from None
    hata = veri.get("error", "")
    if hata and "any results" not in hata:
        raise RuntimeError(hata)
    return veri.get("best_flights", []) + veri.get("other_flights", [])


def cozumle(ucus, sehir):
    parcalar = ucus["flights"]
    ilk, son = parcalar[0], parcalar[-1]
    kalkis, varis = ilk["departure_airport"], son["arrival_airport"]
    sure = ucus.get("total_duration", 0)
    return {
        "Fiyat (TL)": ucus["price"],
        "Şehir": sehir,
        "Nereden": kalkis["id"],
        "Nereye": varis["id"],
        "Kalkış": kalkis["time"],
        "Varış": varis["time"],
        "Süre": f"{sure // 60}s {sure % 60}dk",
        "Aktarma": len(parcalar) - 1,
        "Aktarma yeri": ", ".join(l.get("id", "") for l in ucus.get("layovers", [])),
        "Havayolu": " + ".join(dict.fromkeys(p["airline"] for p in parcalar)),
    }


def main():
    st.set_page_config(page_title="Uçuş Bul", page_icon="✈️")
    st.title("✈️ Uçuş Bul")

    sifre = st.secrets.get("APP_PASSWORD", "")
    if sifre and st.text_input("Uygulama şifresi", type="password") != sifre:
        st.stop()
    key = st.secrets.get("SERPAPI_KEY", "")
    if not key:
        st.error("SERPAPI_KEY tanımlı değil.")
        st.stop()

    kalkislar = st.multiselect("Nereden", list(KALKIS), default=["Ankara (ESB)"])
    sehirler = st.multiselect("Nereye", list(VARIS), default=["Londra"])
    diger = st.text_input("Listede yoksa havalimanı kodu (örn. NCE)").strip().upper()
    bugun = dt.date.today()
    tarih = st.date_input("Tarih", bugun + dt.timedelta(days=30), min_value=bugun)
    gun = st.slider("Kaç gün taransın (seçilen gün dahil)", 1, 7, 3)
    aktarma = st.radio("Uçuş tipi", list(AKTARMA))
    yetiskin = st.number_input("Yetişkin sayısı", 1, 9, 1)

    hedefler = {s: VARIS[s] for s in sehirler}
    if len(diger) == 3 and diger.isalpha():
        hedefler[diger] = diger
    adet = len(hedefler) * gun
    st.caption(f"Bu sorgu en fazla {adet} arama hakkı kullanır.")

    if st.button("Ara", type="primary", use_container_width=True):
        if not kalkislar or not hedefler:
            st.warning("Kalkış ve varış seçin.")
            st.stop()
        nereden = ",".join(KALKIS[k] for k in kalkislar)
        satirlar, hatalar, i = [], [], 0
        cubuk = st.progress(0.0)
        for sehir, kod in hedefler.items():
            for g in range(gun):
                t = (tarih + dt.timedelta(days=g)).isoformat()
                try:
                    for u in ara(nereden, kod, t, AKTARMA[aktarma], yetiskin, key):
                        if u.get("price"):
                            satirlar.append(cozumle(u, sehir))
                except RuntimeError as e:
                    hatalar.append(f"{sehir} {t}: {e}")
                i += 1
                cubuk.progress(i / adet)
        if aktarma == "Sadece aktarmalı":
            satirlar = [s for s in satirlar if s["Aktarma"] > 0]
        st.session_state["sonuc"] = satirlar
        st.session_state["hatalar"] = hatalar

    for h in st.session_state.get("hatalar", []):
        st.error(h)
    if "sonuc" not in st.session_state:
        return
    if not st.session_state["sonuc"]:
        st.info("Uçuş bulunamadı.")
        return

    df = pd.DataFrame(st.session_state["sonuc"]).sort_values("Fiyat (TL)")
    firmalar = sorted(df["Havayolu"].unique())
    secili = st.multiselect("Havayolu filtresi (boş = hepsi)", firmalar)
    if secili:
        df = df[df["Havayolu"].isin(secili)]

    st.subheader(f"{len(df)} uçuş, en ucuzdan")
    for _, s in df.head(30).iterrows():
        with st.container(border=True):
            fiyat = f"{s['Fiyat (TL)']:,}".replace(",", ".")
            st.markdown(f"**{fiyat} TL** · {s['Havayolu']}")
            ak = "Direkt" if s["Aktarma"] == 0 else f"{s['Aktarma']} aktarma ({s['Aktarma yeri']})"
            st.write(f"{s['Nereden']} → {s['Nereye']} · {ak} · {s['Süre']}")
            st.caption(f"Kalkış {s['Kalkış']} · Varış {s['Varış']}")
            sorgu = f"one way flights from {s['Nereden']} to {s['Nereye']} on {s['Kalkış'][:10]}"
            st.link_button("Google Flights'ta kontrol et",
                           "https://www.google.com/travel/flights?q=" + quote_plus(sorgu))

    st.download_button("Raporu indir (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
                       "ucus_raporu.csv", "text/csv")


if __name__ == "__main__":
    main()
