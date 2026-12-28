# Control de Inventario con Dron y Lectura de Códigos QR

Prueba de concepto a escala para automatizar el recuento de stock en un almacén de distribución utilizando un dron, transmisión de video en tiempo real y visión artificial con **Python** y **OpenCV**.

**Autores:** Emiliano Gabirondo y Joaquín Lambarri  
**Institución:** Facultad de Ingeniería, Universidad Nacional de Entre Ríos (UNER) — Cátedra de Robótica  
**Docentes:** Leandro Mayrata y Gonzalo Pighin  

---

## Descripción del Proyecto

En un almacén real, las discrepancias entre el inventario registrado (WMS) y el stock físico en estanterías suelen ser frecuentes debido a errores de conteo, reposición o registro. Este prototipo busca demostrar que el ciclo de **identificar, ubicar y verificar** paquetes puede automatizarse de forma accesible y segura mediante un dron.

El escenario de prueba consiste en **3 mesas** con **3 paquetes** cada una (9 bultos en total). Cada paquete cuenta con un código QR identificador (`BULTO-001` a `BULTO-009`) y cada mesa posee su propio QR de ubicación (`UBIC-MESA-1` a `UBIC-MESA-3`). El dron recorre las mesas en orden, transmite el video en vivo a una laptop y un script en Python verifica si cada paquete está en la ubicación esperada según un archivo de referencia (`esperado.csv`).

---

## Flujo de Información

![Flujo de información del sistema](flujo_informacion.png)



1. **Captura:** El dron **DJI Mini 3** envía el video al control remoto **RC-N1**, conectado por cable USB a un celular.
2. **Transmisión (RTMP):** La app **DJI Fly** transmite el video por RTMP hacia la laptop (`rtmp://IP_DE_LA_LAPTOP:1935/live/0`).
3. **Servidor local (RTSP):** **MediaMTX** recibe el stream RTMP y lo deja disponible por RTSP en el puerto `8554`, un formato más estable para OpenCV.
4. **Procesamiento:** El script de Python lee los cuadros en tiempo real (en un hilo independiente para evitar acumulación de retraso), detecta los códigos QR mediante `QRCodeDetectorAruco` de OpenCV y evalúa el estado de cada paquete.
5. **Reporte:** Al finalizar el recorrido, el sistema genera un registro cronológico (`lecturas.csv`) y un informe en Excel (`reporte_inventario.xlsx`).

---

## Lógica de Verificación

El sistema utiliza una lógica secuencial basada en prefijos:
- **`UBIC-`:** Define la ubicación activa y abre una nueva lista para esa mesa.
- **`BULTO-`:** Asigna el paquete leído a la ubicación activa y lo compara contra `esperado.csv`.

En la ventana de video en vivo, cada paquete se clasifica con un código de colores:
- 🟢 **Verde — Bien ubicado:** coincide con la mesa esperada.
- 🔴 **Rojo — Mal ubicado:** figura en el inventario, pero en otra mesa.
- 🟡 **Amarillo — Desconocido:** el código QR no figura en `esperado.csv`.
- ⚪ **Faltante:** figura en el inventario pero nunca fue detectado (se calcula al finalizar el recorrido).

---

## Archivos del Repositorio

- `qr_inventario_v4.py` / `qr_inventario_v3.py`: Script principal en Python con OpenCV y pandas.
- `esperado.csv`: Inventario de referencia de ejemplo (9 paquetes en 3 mesas).
- `flujo_informacion.png`: Diagrama de la arquitectura y flujo de video.
- `Prototipo de control de inventario con dron y lectura de códigos QR.docx`: Informe completo del proyecto.

---

## Requisitos y Uso

### Dependencias
- Python 3.x
- [MediaMTX](https://github.com/bluenviron/mediamtx) (para recibir el stream RTMP y reenviarlo por RTSP)
- Librerías de Python:
  ```bash
  pip install opencv-python pandas openpyxl
