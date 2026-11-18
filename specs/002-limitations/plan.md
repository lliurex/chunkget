# Plan 002 — Implementación del límite de ancho de banda

Este plan detalla **cómo** se implementa lo definido en `spec.md` (constitución §1). Si el código diverge de la spec o de este plan, se corrige primero la spec, luego el plan y finalmente el código (constitución §3).

---

## 1. Valores por defecto y opción de CLI [RF-1, RF-2, RF-3, RF-8]

| Opción | Valor por defecto | Valores válidos | Opción CLI |
|---|---|---|---|
| Límite de velocidad de descarga | Sin límite | Entero positivo (≥ 1) con sufijo opcional `K` o `M` (insensible a mayúsculas), en bytes/s, potencias de 1024. Sin cota máxima. | `--limit-rate RATE` (solo en `download`) |
| Ventana de ráfaga del limitador | 1 s | No configurable por el usuario (constante en `config`) | — |

- `--limit-rate` **solo** existe en `download`. `make-manifest` no cambia (spec §7).
- Sin la opción, el valor es `None`: no se crea limitador y el camino de datos es el mismo que en la spec 001 (RF-8, RNF-6).
- El valor se guarda **solo** en memoria durante la ejecución (RF-6, RF-7).

---

## 2. Cambios por módulo [RNF-3]

| Módulo | Cambio | RF/RNF |
|---|---|---|
| `ratelimit.py` (**nuevo**) | Clase `RateLimiter`: algoritmo de la sección 3. No importa `argparse` ni imprime (lo comprueba `tests/test_architecture.py`). | RF-1, RF-4, RF-5, RF-11, RNF-3 |
| `config.py` | `parse_rate(text)` junto a `parse_size`, constante de ventana de ráfaga y formato de error. | RF-2, RF-3 |
| `http.py` | `RangeStream` y `fetch_bytes` aceptan un limitador opcional. `open_range` lo pasa a `RangeStream`. | RF-1, RF-5 |
| `downloader.py` | Parámetro opcional `limiter` que se propaga hasta `download_chunk` y hasta `read_manifest`/`fetch_bytes`. | RF-5, RF-6 |
| `cli.py` | Opción `--limit-rate`; validación en `resolve_options`; creación **única** del limitador; línea informativa de RF-9. | RF-1, RF-3, RF-9 |
| `events.py` | Sin cambios (la línea de RF-9 la imprime la CLI, que ya conoce el valor). | — |
| `state.py`, `manifest*.py`, `storage.py`, `publisher.py`, `hashing.py`, `errors.py` | **Sin cambios.** | RF-7, RF-10 |

### 2.1 Compatibilidad
El parámetro `limiter` se añade **al final** de las firmas existentes, como argumento por nombre con valor por defecto `None`. Ninguna llamada existente cambia de significado (AGENTS.md: no romper compatibilidad).

### 2.2 Reglas de dependencia
- `ratelimit.py` solo depende de la biblioteca estándar. `http.py` y `downloader.py` reciben el limitador como parámetro; no lo construyen.
- Solo `cli.py` convierte el texto del usuario en un limitador (plan 001 §3.2).

---

## 3. Modelo del limitador [RF-4, RF-5, RF-11, casos límite]

Algoritmo: **cubo de tokens (*token bucket*) con deuda**, en bytes.

Estado:
- `rate`: bytes por segundo (entero ≥ 1).
- `capacity`: `max(1, rate × ventana de ráfaga)` bytes (con la ventana de 1 s, igual a `rate`).
- `tokens`: saldo en bytes (puede ser negativo = deuda). **Empieza lleno** (`capacity`).
- `last`: última lectura del reloj.
- `clock` y `sleep`: inyectables; por defecto `time.monotonic` y `time.sleep`.

Contrato (dos operaciones):

1. **`max_read(size)`** → `min(size, capacity)`. Acota el tamaño de cada lectura para que una sola lectura nunca supere la ráfaga permitida (con 1 B/s se lee de 1 en 1 byte).
2. **`consume(n)`**, llamada **después** de leer `n` bytes de contenido:
   1. `now = clock()`; `tokens = min(capacity, tokens + (now − last) × rate)`; `last = now`.
   2. `tokens −= n`.
   3. Si `tokens < 0`: `sleep(−tokens / rate)`. Nada más; el siguiente `consume` recupera el tiempo dormido al calcular `now − last`.

Propiedades que cumple (y que verifican los tests):
- **P1, media acotada (RF-4):** en cualquier instante, `bytes consumidos ≤ rate × tiempo transcurrido + capacity`. El exceso máximo es una ráfaga de 1 s, constante e independiente de la duración.
- **P2, sin crédito acumulado (caso límite «corte de red»):** el saldo está topado en `capacity`, así que ni un corte de red, ni la espera entre pasadas de reintento (`config.retry_delay`, hasta 60 s), ni el hash o el `fsync` de un fragmento generan más de una ráfaga de crédito.
- **P3, sin esperas innecesarias (caso límite «límite mayor que el fichero»):** mientras la descarga cabe en `capacity` bytes (el saldo inicial), `consume` nunca duerme. Con `999999999M` nunca duerme en la práctica.
- **P4, espera acotada:** como `n ≤ capacity`, cada espera dura como máximo `n / rate ≤ ventana de ráfaga` (1 s). Esto cubre RF-11.
- **P5, reloj monótono:** no depende de la hora de pared (caso límite «cambios de hora»).
- Un único limitador por ejecución: el saldo y el reloj son compartidos por todos los fragmentos, reintentos y la lectura del manifest (RF-5).
- Sin hilos: la descarga es secuencial; no se necesita bloqueo (el reparto entre conexiones paralelas está fuera de alcance).

---

## 4. Decisiones técnicas

### D1. Limitar en la aplicación, no en el socket ni con herramientas externas [RF-1, RNF-1]
Se limita la **lectura** de los cuerpos de respuesta. Se descartan `SO_RCVBUF` (impreciso, depende del kernel), `trickle` (no garantizado en jammy y noble, no funciona con binarios enlazados estáticamente) y `tc` (requiere root).

Consecuencia asumida: el limitador acota lo que la aplicación lee, no lo que el kernel ya ha recibido. El búfer de recepción del socket puede absorber una ráfaga al principio de cada conexión; es del orden de cientos de KiB y no se acumula, porque en cuanto se llena TCP frena al servidor.

### D2. Punto de aplicación [RF-1, RF-5, RF-10]
- **Fragmentos:** `RangeStream.read(size)` pide `max_read(size)` al limitador, lee esa cantidad de la respuesta y llama a `consume(len(data))` **antes de devolver los datos**. `storage.write_chunk` ya admite lecturas más cortas que lo pedido (itera hasta completar `length`), por lo que no cambia. Las comprobaciones de longitud de `RangeStream` (exceso y fin prematuro) siguen igual, y por tanto la validación y los errores no se alteran (RF-10).
- **Fragmentos repetidos por hash incorrecto:** pasan por el mismo `download_chunk`, luego quedan limitados sin código adicional (RF-5).
- **Manifest por URL:** `fetch_bytes` deja de usar una única llamada `read(max_bytes + 1)` y pasa a leer en bloques de `config.BUFFER_SIZE` (acotados con `max_read`) hasta el tope de `max_bytes + 1`, conservando las comprobaciones actuales de tamaño y de `Content-Length`. Sin limitador, el resultado y los errores son idénticos a los actuales.
- **Fuera del alcance de esta fase:** `simple_download` (usado solo por `make-manifest`, spec §7) y la relectura del fichero local para el hash global (disco, no red).
- **Redirecciones:** `urllib` las sigue antes de devolver el cuerpo final, y los cuerpos de las respuestas `3xx` no se leen. El límite cuenta solo los bytes del cuerpo de la respuesta final; la sobrecarga de cabeceras y del protocolo no se cuenta (resuelve las dudas abiertas 2 y 3).

### D3. Un único limitador por ejecución [RF-5, RF-6]
`cli.py` crea el limitador una vez y lo pasa a `obtain_manifest` y a `download_manifest` (que `_run_download` ya llama por separado). Así el saldo se comparte entre la lectura del manifest y los fragmentos. Cada ejecución crea el suyo desde cero: una reanudación sin `--limit-rate` no tiene límite, y con un valor distinto rige el nuevo (RF-6), porque nada se persiste (RF-7).

### D4. Esperas e interrupción [RF-11]
Se usa `time.sleep`. Los manejadores de señal de `cli.py` (plan 001 D9) lanzan `InterruptedByUser` desde el manejador, y una excepción lanzada por el manejador interrumpe `time.sleep` de inmediato; no hace falta `Event.wait` ni dormir a trozos. Con P4 una espera nunca supera 1 s en cualquier caso. La excepción atraviesa `RangeStream.read` (que solo captura `OSError` y `HTTPException` en la lectura) y sale por la ruta ya existente de la spec 001. Un corte de red durante la espera no se detecta hasta la siguiente lectura, que lo clasifica igual que sin límite (`RetryableError`).

### D5. Análisis del valor [RF-2, RF-3]
`config.parse_rate` usa `re.fullmatch` con `[0-9]+` y un sufijo opcional `[KkMm]`, con `re.ASCII` (igual que `parse_size`), de modo que:
- se rechazan espacios, signos, decimales, sufijos compuestos (`2MB`, `2MiB`), `G`, y los dígitos Unicode no ASCII;
- se rechaza el cero, ya que el resultado debe ser ≥ 1;
- no hay cota máxima (RF-2, caso `999999999M`): Python usa enteros sin desbordamiento. El cubo calcula con `float`; el valor más alto razonable cabe sin pérdida relevante.

El error es `UsageError` (código 2, plan 001 §2): indica el valor inválido y el formato admitido (ejemplo: «expected a positive integer with an optional suffix K or M (powers of 1024), e.g. 512K, 2M»). Se lanza desde `resolve_options`, antes de abrir ninguna conexión (RF-3). `resolve_options` ya se ejecuta antes del manejador del comando.

### D6. Mensaje informativo [RF-9]
Antes de empezar la transferencia (antes de leer el manifest), `cli.py` imprime una línea única, por el mismo canal que el resto de mensajes informativos del reporter, con el límite efectivo formateado con el mismo formateador legible que ya usa la CLI para los tamaños, más `/s` (ejemplo: «Limiting download speed to 2.0 MiB/s»). Solo si hay límite (RF-8). El mensaje es traducible (RNF-2).

### D7. Interacción con la barra de progreso
El progreso es por fragmento (`ChunkDone`); el limitador no emite eventos nuevos. No hay cambios en `events.py`.

---

## 5. Contrato de la CLI [RF-1, RF-3, RF-9]

`chunkget download MANIFEST [opciones] [--limit-rate RATE]`

- `RATE`: `^[0-9]+[KkMm]?$` (D5). Ejemplos válidos: `500000`, `512K`, `2m`, `999999999M`. No válidos: `0`, `-1`, `1.5M`, `2MB`, `2MiB`, ` 2M`, `abc`, ``.
- Valor no válido: código **2**, mensaje en stderr con prefijo habitual (`chunkget: error: …`), sin transferencia.
- Sin la opción: salida idéntica a la actual.
- Códigos de salida: sin cambios respecto a la spec 001 (RF-10).

---

## 6. Resolución de los casos límite y dudas abiertas de la spec

| Caso / duda | Resolución |
|---|---|
| Límite muy bajo (1 B/s) | `capacity = 1`, lecturas de 1 byte, espera de 1 s por byte. Válido, muy lento. |
| Límite mayor que el fichero o el fragmento | P3: no duerme mientras quepa en el saldo inicial. |
| `999999999M` | Aceptado (D5). `capacity` enorme: nunca duerme en la práctica. |
| `2m`, `2M`; `2MB`, `2MiB`, espacios | D5. |
| Corte de red con límite activo | Se reintenta como en la spec 001; P2 impide acumular crédito. |
| Reanudación con límite distinto | D3: rige el de la ejecución actual. |
| Cambios de reloj | P5: `time.monotonic`. |
| Tolerancia de RF-4 (duda 1) | Se fija por propiedad, no por porcentaje: `bytes ≤ rate × tiempo + capacity` (P1). Equivale a ≤ 10 % de exceso para ejecuciones de 10 s o más con ventana de 1 s, y es exacta en los tests con reloj simulado. Ráfaga = 1 s. |
| ¿Incluye sobrecarga del protocolo? (duda 2) | No; solo bytes del cuerpo (D2). |
| Redirecciones (duda 3) | D2. |
| Mensaje sobre el límite (duda 4) | Una línea al inicio (D6). |
| Cota máxima (duda 5) | No hay (D5). |

Estas resoluciones quedan fijadas en este plan; si se quieren reflejar en `spec.md` (sección 9), deben añadirse manualmente (AGENTS.md: no se modifican ficheros de `specs/` salvo petición explícita).

---

## 7. Plan de pruebas [RNF-5, constitución §4]

Principio: la lógica del limitador se prueba con **reloj y `sleep` simulados** (instantáneos y deterministas); solo hay un pequeño número de pruebas con tiempo real, con valores que no superan ~1 s.

| Fichero | Qué prueba | Requisitos |
|---|---|---|
| `tests/test_ratelimit.py` (nuevo) | Con reloj simulado: espera exacta para N bytes a una velocidad dada; P1 con secuencias de lecturas; P2 (un parón largo no genera más de una ráfaga); P3 (sin esperas dentro del saldo inicial); P4 (ninguna espera mayor que la ventana); `max_read` (1 B/s lee de 1 en 1; límite grande no recorta); reloj no retrocede; ningún `sleep` real. | RF-4, RF-8, RNF-3, casos límite |
| `tests/test_config.py` (ampliar) | `parse_rate`: válidos (`1`, `512K`, `2m`, `999999999M`), inválidos (`0`, `-1`, `1.5M`, `2MB`, `2MiB`, ` 2M`, `2 M`, `G`, vacío, dígitos Unicode) con mensaje que sugiere el formato; K = 1024 y M = 1048576. | RF-2, RF-3 |
| `tests/test_http.py` (ampliar) | `RangeStream` con limitador: lecturas acotadas, datos idénticos, comprobaciones de longitud intactas, excepción del manejador durante la espera atraviesa sin quedar capturada; `fetch_bytes` en bloques: mismo resultado y errores que antes, con y sin limitador. | RF-1, RF-5, RF-10, RF-11 |
| `tests/test_downloader.py` (ampliar) | Descarga con servidor local y limitador simulado: fichero idéntico; el tiempo "dormido" acumulado cumple P1; fragmentos reintentados por hash incorrecto también consumen del limitador; el manifest por URL consume del mismo limitador; el limitador no cambia el estado guardado ni el manifest (comparación byte a byte con la ejecución sin límite); reanudación solo descarga lo pendiente. Una prueba en tiempo real: ~1 MiB a 1 MiB/s con ventana corta (`RateLimiter` construido con ventana de 0,05 s) tarda al menos el tiempo teórico menos la ráfaga y bastante menos de un valor holgado. | RF-1, RF-4, RF-5, RF-6, RF-7, RF-10 |
| `tests/test_cli_options.py` / `tests/test_cli_download.py` (ampliar) | `--limit-rate` válido: éxito, línea informativa (RF-9); inválido: código 2, sin conexión al servidor local (contador de peticiones a 0); sin la opción: sin línea y sin esperas (`time.sleep` no llamado por el limitador); reanudación con otro límite y sin límite; `make-manifest` no acepta `--limit-rate`. | RF-1, RF-3, RF-6, RF-8, RF-9 |
| `tests/test_cli_signals.py` (ampliar) | Interrupción durante una espera del limitador: sale con el código de Ctrl-C de la spec 001 sin esperar el resto. | RF-11 |
| `tests/test_architecture.py` | Ya recorre todo el paquete: cubre `ratelimit.py` (sin `argparse`, `print` ni `sys.exit`). | RNF-3 |
| `tests/test_cli_translation.py` | Los mensajes nuevos pasan por `_()`. | RNF-2 |

Todas las pruebas usan solo el servidor `127.0.0.1` de `tests/helpers/http_server.py`. `pytest -q` debe pasar completo antes de dar la tarea por terminada.

---

## 8. Orden de implementación

1. `config.parse_rate` + tests (RF-2, RF-3).
2. `ratelimit.RateLimiter` + tests con reloj simulado (sección 3).
3. `http.RangeStream`/`open_range` y `fetch_bytes` en bloques + tests.
4. Propagación de `limiter` en `downloader.py` + tests de integración.
5. `cli.py`: opción, validación, limitador único y línea RF-9 + tests de CLI.
6. Prueba de interrupción (RF-11) y pasada final de `pytest -q`.

---

## 9. Riesgos conocidos
- **Ráfaga inicial del kernel (D1):** el límite es sobre la lectura de la aplicación. Con límites muy bajos y conexiones muy rápidas, el búfer de recepción puede mostrar al principio de cada conexión una velocidad superior en la medición externa. Se asume; el límite sigue siendo medio y acotado.
- **Esperas con la conexión inactiva:** con límites muy bajos el servidor puede cerrar la conexión por inactividad entre lecturas (P4 las limita a 1 s, pero el servidor decide). Si ocurre, se trata como un corte normal y se reintenta (spec 001); no se necesita lógica propia.
- **Lecturas más pequeñas con límites bajos:** más iteraciones en el bucle de lectura; irrelevante frente al coste de la red y sin efecto sin límite (RNF-6).
