import streamlit as st
import requests
import time
import re
import pandas as pd
import io

st.set_page_config(page_title="ScrapAquonaPro", page_icon="🏨", layout="wide")

# ── session state defaults ───────────────────────────────────────────
for key, default in [("api_key", ""), ("municipios", []), ("resultados", None)]:
    if key not in st.session_state:
        st.session_state[key] = default


# ── Google Places helpers ────────────────────────────────────────────
def places_nearby(lat, lng, keyword, radio, page_token=None):
    params = {
        "location": f"{lat},{lng}",
        "radius": radio,
        "keyword": keyword,
        "language": "es",
        "key": st.session_state.api_key,
    }
    if page_token:
        params["pagetoken"] = page_token
    try:
        r = requests.get(
            "https://maps.googleapis.com/maps/api/place/nearbysearch/json",
            params=params, timeout=10,
        )
        return r.json()
    except Exception:
        return {}


def place_details(place_id):
    try:
        r = requests.get(
            "https://maps.googleapis.com/maps/api/place/details/json",
            params={
                "place_id": place_id,
                "fields": "name,formatted_address,formatted_phone_number,website,types,rating,user_ratings_total",
                "language": "es",
                "key": st.session_state.api_key,
            },
            timeout=10,
        )
        return r.json().get("result", {})
    except Exception:
        return {}


def extract_cp(address):
    m = re.search(r"\b(\d{5})\b", address or "")
    return m.group(1) if m else ""


def extract_email(url):
    if not url:
        return ""
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        emails = re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", r.text)
        noise = ["example", "domain", "wixpress", "sentry", "schema",
                 "jquery", "png", "gif", "svg", "email", "noreply"]
        return next((e for e in emails if not any(x in e.lower() for x in noise)), "")
    except Exception:
        return ""


# ── API KEY GATE ─────────────────────────────────────────────────────
if not st.session_state.api_key:
    st.title("🏨 ScrapAquonaPro")
    st.markdown("---")
    _, col, _ = st.columns([1, 2, 1])
    with col:
        st.subheader("🔑 Introduce tu Google Places API Key")
        st.caption("La key solo se usa durante esta sesión y nunca se almacena en el servidor.")
        key_input = st.text_input("API Key", type="password", placeholder="AIza...")
        if st.button("Acceder →", use_container_width=True, type="primary"):
            if key_input.strip():
                st.session_state.api_key = key_input.strip()
                st.rerun()
            else:
                st.error("Introduce una API Key válida para continuar.")
    st.stop()


# ── SIDEBAR ──────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### ⚙️ Sesión")
    st.success("✅ API Key activa")
    if st.button("🔄 Cambiar API Key", use_container_width=True):
        st.session_state.api_key = ""
        st.rerun()

    st.markdown("---")
    st.markdown("### 🔍 Parámetros de búsqueda")
    radio = st.slider("Radio (metros)", 500, 10_000, 3_000, 500)
    tipos = st.multiselect(
        "Tipos de negocio",
        ["hotel", "hostal", "apartamento", "camping", "spa", "restaurante"],
        default=["hotel", "hostal"],
    )
    extraer_email = st.checkbox("Extraer emails (más lento)", value=True)


# ── MAIN ─────────────────────────────────────────────────────────────
st.title("🏨 ScrapAquonaPro")
st.markdown("---")

tab_muni, tab_resultados = st.tabs(["📍 Municipios", "📊 Resultados"])

# ── TAB 1: municipios ────────────────────────────────────────────────
with tab_muni:
    st.subheader("Añadir municipio")

    c1, c2, c3, c4, c5 = st.columns([2, 2, 1, 1, 1])
    nombre  = c1.text_input("Municipio", placeholder="Cártama")
    prov    = c2.text_input("Provincia", placeholder="Málaga")
    cp      = c3.text_input("C.P.", placeholder="29580")
    lat     = c4.number_input("Lat", value=36.7150, format="%.4f")
    lng     = c5.number_input("Lng", value=-4.6380, format="%.4f")

    ca, cb = st.columns([1, 5])
    if ca.button("➕ Añadir", use_container_width=True):
        if nombre.strip() and cp.strip():
            st.session_state.municipios.append(
                {"cp": cp, "municipio": nombre, "provincia": prov, "lat": lat, "lng": lng}
            )
            st.success(f"✅ {nombre} añadido")
        else:
            st.warning("Rellena al menos el nombre y el código postal.")

    if st.session_state.municipios:
        st.markdown("**Cola de municipios:**")
        st.dataframe(pd.DataFrame(st.session_state.municipios), use_container_width=True)

        col_clear, col_run = st.columns([1, 3])

        if col_clear.button("🗑️ Limpiar lista", use_container_width=True):
            st.session_state.municipios = []
            st.rerun()

        if not tipos:
            col_run.warning("Selecciona al menos un tipo de negocio en el panel lateral.")
        elif col_run.button("🚀 Iniciar scraping", type="primary", use_container_width=True):
            all_results, seen_ids = [], set()
            total   = len(st.session_state.municipios) * len(tipos)
            bar     = st.progress(0)
            status  = st.empty()
            done    = 0

            for cp_data in st.session_state.municipios:
                for btype in tipos:
                    status.info(f"🔍 **{btype}** en **{cp_data['municipio']}** ({cp_data['cp']})…")
                    page_token = None

                    while True:
                        data = places_nearby(cp_data["lat"], cp_data["lng"], btype, radio, page_token)

                        for place in data.get("results", []):
                            pid = place.get("place_id")
                            if not pid or pid in seen_ids:
                                continue
                            seen_ids.add(pid)

                            time.sleep(0.2)
                            det     = place_details(pid)
                            address = det.get("formatted_address", "")
                            website = det.get("website", "")

                            all_results.append({
                                "nombre":        det.get("name", place.get("name", "")),
                                "direccion":     address,
                                "codigo_postal": extract_cp(address) or cp_data["cp"],
                                "municipio":     cp_data["municipio"],
                                "provincia":     cp_data["provincia"],
                                "actividad":     btype,
                                "telefono":      det.get("formatted_phone_number", ""),
                                "web":           website,
                                "email":         extract_email(website) if extraer_email else "",
                                "rating":        det.get("rating", ""),
                                "num_resenas":   det.get("user_ratings_total", ""),
                            })

                        page_token = data.get("next_page_token")
                        if not page_token:
                            break
                        time.sleep(2)

                    done += 1
                    bar.progress(done / total)

            df = pd.DataFrame(all_results)
            df.drop_duplicates(subset=["nombre", "direccion"], inplace=True)
            df.sort_values(["provincia", "municipio", "codigo_postal"], inplace=True)
            st.session_state.resultados = df
            status.success(f"✅ Completado — {len(df)} negocios únicos encontrados")


# ── TAB 2: resultados ────────────────────────────────────────────────
with tab_resultados:
    df = st.session_state.resultados
    if df is not None and not df.empty:
        st.subheader(f"📊 {len(df)} resultados")
        st.dataframe(df, use_container_width=True)

        col_csv, col_xlsx = st.columns(2)

        csv_bytes = df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
        col_csv.download_button(
            "⬇️ Descargar CSV",
            data=csv_bytes,
            file_name="resultados.csv",
            mime="text/csv",
            use_container_width=True,
        )

        buf = io.BytesIO()
        df.to_excel(buf, index=False, engine="openpyxl")
        col_xlsx.download_button(
            "⬇️ Descargar Excel",
            data=buf.getvalue(),
            file_name="resultados.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    else:
        st.info("Aquí aparecerán los resultados tras completar el scraping.")
