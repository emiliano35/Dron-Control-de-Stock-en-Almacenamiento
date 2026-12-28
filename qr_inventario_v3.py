import cv2
import csv
import time
import os
from datetime import datetime
import pandas as pd

print("OpenCV versión:", cv2.__version__)

# --- CONFIGURACIÓN ---
URL = "rtsp://192.168.0.14:8554/live/0"
ARCHIVO_ESPERADO = "esperado.csv"
ARCHIVO_LECTURAS = "lecturas.csv"
ARCHIVO_EXCEL = "reporte_inventario.xlsx"

PREFIJO_BULTO = "BULTO-"
PREFIJO_UBIC = "UBIC-"

# Si no llegan frames durante este tiempo, se intenta reabrir el stream
SEGUNDOS_PARA_RECONECTAR = 3


def cargar_esperado(ruta):
    """Carga esperado.csv (columnas: bulto_id, ubicacion_esperada).
    Si no existe, crea uno de ejemplo con 9 bultos repartidos en 3 mesas.
    """
    if not os.path.exists(ruta):
        print(f"Aviso: No se encontró '{ruta}'. Creando archivo de ejemplo...")
        with open(ruta, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["bulto_id", "ubicacion_esperada"])
            for i in range(1, 10):
                mesa = (i - 1) // 3 + 1
                w.writerow([f"BULTO-{i:03d}", f"UBIC-MESA-{mesa}"])

    esperado = {}
    with open(ruta, "r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for fila in r:
            b_id = fila["bulto_id"].strip().upper()
            u_id = fila["ubicacion_esperada"].strip().upper()
            if b_id:
                esperado[b_id] = u_id
    return esperado


def evaluar_estado(bulto_id, ubicacion_leida, inventario_esperado):
    """Clasifica el bulto según las reglas del proyecto."""
    if bulto_id not in inventario_esperado:
        return "Desconocido", (0, 255, 255)  # Amarillo (BGR)
    if inventario_esperado[bulto_id] == ubicacion_leida:
        return "Bien ubicado", (0, 255, 0)   # Verde (BGR)
    return "Mal ubicado", (0, 0, 255)        # Rojo (BGR)


class Inventario:
    """Lleva el estado del recorrido.

    Lógica secuencial:
      - Al leer un QR UBIC-..., esa pasa a ser la ubicación activa y se abre su lista.
      - Cada QR BULTO-... leído después se agrega a la lista de la ubicación activa.
      - La lista se "cierra" cuando aparece un QR de una ubicación DISTINTA;
        desde ahí los bultos van a la lista de la nueva ubicación.
      - Releer la misma ubicación que ya está activa no cambia nada.
    """

    def __init__(self, inventario_esperado):
        self.esperado = inventario_esperado
        self.ubicacion_activa = None
        self.listas = {}          # { "UBIC-MESA-1": ["BULTO-001", ...] }
        self.orden_ubicaciones = []
        self.registros = {}       # { "BULTO-001": {"hora", "ubicacion_leida", "resultado"} }
        self.historial = []       # filas para lecturas.csv
        self.sin_ubicacion = set()  # bultos vistos antes de leer cualquier ubicación
        self._avisados = set()      # relecturas en otra mesa ya avisadas

    def _hora(self):
        return datetime.now().strftime("%H:%M:%S")

    def leer_ubicacion(self, u_id):
        if u_id == self.ubicacion_activa:
            return False  # misma ubicación, se sigue cargando en la misma lista
        anterior = self.ubicacion_activa
        self.ubicacion_activa = u_id
        if u_id not in self.listas:
            self.listas[u_id] = []
            self.orden_ubicaciones.append(u_id)
        hora = self._hora()
        self.historial.append([hora, "UBICACION", "", u_id, ""])
        if anterior:
            print(f"[{hora}] Lista de {anterior} cerrada con {len(self.listas[anterior])} bultos: "
                  f"{', '.join(self.listas[anterior]) or '(vacía)'}")
        print(f"[{hora}] >>> Ubicación activa: {u_id}")
        return True

    def leer_bulto(self, b_id):
        """Devuelve (estado, color, etiqueta) para dibujar en pantalla."""
        if self.ubicacion_activa is None:
            if b_id not in self.sin_ubicacion:
                self.sin_ubicacion.add(b_id)
                print(f"[{self._hora()}] {b_id} leído sin ubicación activa (se ignora; leé primero un QR UBIC-)")
            return None, (200, 200, 200), f"{b_id} (sin ubicacion activa)"

        u_id = self.ubicacion_activa
        anterior = self.registros.get(b_id)

        if anterior is None:
            estado, color = evaluar_estado(b_id, u_id, self.esperado)
            hora = self._hora()
            self.registros[b_id] = {"hora": hora, "ubicacion_leida": u_id, "resultado": estado}
            self.listas[u_id].append(b_id)
            self.historial.append([hora, "BULTO", b_id, u_id, estado])
            print(f"[{hora}]     {b_id} -> {u_id} [{estado}]")
            return estado, color, f"{b_id} -> {u_id} [{estado}]"

        if anterior["ubicacion_leida"] != u_id:
            # El bulto ya quedó asignado a otra mesa (p. ej. se vio de nuevo al pasar a la
            # mesa siguiente). Se conserva la primera asignación y se avisa.
            clave = (b_id, u_id)
            if clave not in self._avisados:
                self._avisados.add(clave)
                hora = self._hora()
                self.historial.append([hora, "RELECTURA", b_id, u_id,
                                       f"ya asignado a {anterior['ubicacion_leida']}"])
                print(f"[{hora}]     Aviso: {b_id} ya estaba en {anterior['ubicacion_leida']}, "
                      f"se mantiene esa asignación")

        _, color = evaluar_estado(b_id, anterior["ubicacion_leida"], self.esperado)
        return (anterior["resultado"], color,
                f"{b_id} -> {anterior['ubicacion_leida']} [{anterior['resultado']}]")


def guardar_csv(inv, ruta):
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["hora", "evento", "bulto_id", "ubicacion", "resultado"])
        w.writerows(inv.historial)
    print(f"CSV de lecturas guardado: '{ruta}'")


def generar_excel(inv, ruta_excel):
    """Excel con resumen, listas por ubicación y una hoja por categoría."""
    esperado = inv.esperado
    bien, mal, desconocidos = [], [], []

    for bulto_id, info in inv.registros.items():
        fila = {
            "Bulto ID": bulto_id,
            "Ubicación Leída": info["ubicacion_leida"],
            "Ubicación Esperada": esperado.get(bulto_id, "NO REGISTRADO"),
            "Hora Lectura": info["hora"],
            "Estado": info["resultado"],
        }
        {"Bien ubicado": bien, "Mal ubicado": mal, "Desconocido": desconocidos}[info["resultado"]].append(fila)

    faltantes = [
        {"Bulto ID": b, "Ubicación Esperada": u, "Estado": "Faltante"}
        for b, u in esperado.items() if b not in inv.registros
    ]

    # Listas por ubicación (en el orden en que se recorrieron las mesas)
    filas_listas = []
    for u_id in inv.orden_ubicaciones:
        bultos = inv.listas[u_id]
        esperados_aca = sorted(b for b, u in esperado.items() if u == u_id)
        filas_listas.append({
            "Ubicación": u_id,
            "Cantidad leída": len(bultos),
            "Bultos leídos (en orden)": ", ".join(bultos),
            "Cantidad esperada": len(esperados_aca),
            "Bultos esperados": ", ".join(esperados_aca),
        })

    df_resumen = pd.DataFrame([
        {"Categoría": "Total esperado", "Cantidad": len(esperado)},
        {"Categoría": "Bien ubicados", "Cantidad": len(bien)},
        {"Categoría": "Mal ubicados", "Cantidad": len(mal)},
        {"Categoría": "Desconocidos (inesperados)", "Cantidad": len(desconocidos)},
        {"Categoría": "Faltantes", "Cantidad": len(faltantes)},
    ])

    cols = ["Bulto ID", "Ubicación Leída", "Ubicación Esperada", "Hora Lectura", "Estado"]
    cols_falt = ["Bulto ID", "Ubicación Esperada", "Estado"]
    cols_listas = ["Ubicación", "Cantidad leída", "Bultos leídos (en orden)",
                   "Cantidad esperada", "Bultos esperados"]

    with pd.ExcelWriter(ruta_excel, engine="openpyxl") as writer:
        df_resumen.to_excel(writer, sheet_name="Resumen", index=False)
        pd.DataFrame(filas_listas, columns=cols_listas).to_excel(writer, sheet_name="Por Ubicacion", index=False)
        pd.DataFrame(bien, columns=cols).to_excel(writer, sheet_name="Bien Ubicados", index=False)
        pd.DataFrame(mal, columns=cols).to_excel(writer, sheet_name="Mal Ubicados", index=False)
        pd.DataFrame(faltantes, columns=cols_falt).to_excel(writer, sheet_name="Faltantes", index=False)
        pd.DataFrame(desconocidos, columns=cols).to_excel(writer, sheet_name="Inesperados", index=False)

        # Ancho de columnas legible
        for hoja in writer.sheets.values():
            for col in hoja.columns:
                largo = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                hoja.column_dimensions[col[0].column_letter].width = min(max(12, largo + 2), 60)

    print(f"Reporte Excel generado correctamente: '{ruta_excel}'")


def dibujar_qr(frame, pts, texto, color, grosor=2):
    cv2.polylines(frame, [pts.astype(int)], True, color, grosor)
    cv2.putText(frame, texto, (int(pts[0][0]), int(pts[0][1]) - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)


def dibujar_panel(frame, inv):
    """Muestra arriba a la izquierda la ubicación activa y su lista."""
    activa = inv.ubicacion_activa or "ninguna (leer QR UBIC-)"
    lista = inv.listas.get(inv.ubicacion_activa, [])
    lineas = [f"Ubicacion activa: {activa}",
              f"Bultos en lista ({len(lista)}): {', '.join(lista[-5:])}"]
    cv2.rectangle(frame, (0, 0), (frame.shape[1], 70), (0, 0, 0), -1)
    for i, txt in enumerate(lineas):
        cv2.putText(frame, txt, (10, 28 + i * 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)


def main():
    inventario_esperado = cargar_esperado(ARCHIVO_ESPERADO)
    print(f"Inventario esperado cargado ({len(inventario_esperado)} bultos).")
    inv = Inventario(inventario_esperado)

    cap = cv2.VideoCapture(URL)

    try:
        detector = cv2.QRCodeDetectorAruco()
        print("Usando QRCodeDetectorAruco")
    except AttributeError:
        print("No existe QRCodeDetectorAruco, uso el detector clásico")
        detector = cv2.QRCodeDetector()

    ultimo_frame = time.time()

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("Sin frame, reintentando... (ESC en la ventana o Ctrl+C para terminar y guardar)")
                if cv2.waitKey(500) == 27:
                    break
                if time.time() - ultimo_frame > SEGUNDOS_PARA_RECONECTAR:
                    print("Reabriendo el stream...")
                    cap.release()
                    cap = cv2.VideoCapture(URL)
                    ultimo_frame = time.time()
                continue
            ultimo_frame = time.time()

            ok_multi, textos, puntos, _ = detector.detectAndDecodeMulti(frame)

            ubicaciones_frame = []
            bultos_frame = []
            if ok_multi and textos is not None and puntos is not None:
                for texto, pts in zip(textos, puntos):
                    t = texto.strip().upper()
                    if t.startswith(PREFIJO_UBIC):
                        ubicaciones_frame.append((t, pts))
                    elif t.startswith(PREFIJO_BULTO):
                        bultos_frame.append((t, pts))

            # 1) Primero las ubicaciones: si en el cuadro aparece una mesa nueva,
            #    se cierra la lista anterior y se abre la de esta mesa.
            for u_id, pts in ubicaciones_frame:
                inv.leer_ubicacion(u_id)
                dibujar_qr(frame, pts, u_id, (255, 200, 0), 3)

            # 2) Después los bultos, que se cargan en la lista de la ubicación activa.
            for b_id, pts in bultos_frame:
                _, color, etiqueta = inv.leer_bulto(b_id)
                dibujar_qr(frame, pts, etiqueta, color, 3)

            dibujar_panel(frame, inv)
            cv2.imshow("Inventario Dron - Tiempo Real", frame)
            if cv2.waitKey(1) == 27:  # ESC para finalizar recorrido y exportar
                break
    except KeyboardInterrupt:
        print("\nInterrumpido con Ctrl+C, guardando igual...")
    finally:
        cap.release()
        cv2.destroyAllWindows()

        if inv.ubicacion_activa:
            lista = inv.listas[inv.ubicacion_activa]
            print(f"Lista de {inv.ubicacion_activa} cerrada con {len(lista)} bultos: {', '.join(lista) or '(vacía)'}")

        guardar_csv(inv, ARCHIVO_LECTURAS)
        generar_excel(inv, ARCHIVO_EXCEL)


if __name__ == "__main__":
    main()
