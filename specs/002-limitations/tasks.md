# Tareas 002 — Límite de ancho de banda

Derivadas de `spec.md` y `plan.md`. Las referencias «D2», «P1», «sección 3»… remiten a `plan.md`; «RF-x» y «RNF-x» remiten a `spec.md`.

## Reglas de trabajo
- **Tamaño:** cada tarea cabe en 20–30 minutos. Si una se alarga, se divide antes de seguir.
- **Orden:** las tareas están ordenadas por dependencia. No se empieza una tarea sin tener hechas las que figuran en «Depende de».
- **Tests (constitución §4):** cada tarea incluye sus propios tests, que se escriben con el código. Los tests solo usan red local (`127.0.0.1`) y, salvo T16, reloj y `sleep` simulados.
- **Cierre de cada tarea:** `pytest -q` pasa completo. Es parte de «Hecho cuando» aunque no se repita.
- **Compatibilidad:** `limiter` se añade siempre al final de la firma, por nombre y con valor por defecto `None` (plan 2.1). Ninguna llamada existente cambia.
- **Divergencias (constitución §3):** si al implementar el código diverge de la spec o del plan, se para y se corrige primero la spec, luego el plan y después el código.
- **Código en inglés** y mensajes con `gettext` (constitución §6).
- **Git:** la gestión de commits y ramas la decide el usuario; las tareas no incluyen comandos de git.

---

## Fase 0 — Análisis del valor

- [x] **T01 — `config.parse_rate`: valores válidos y constantes**
  - RF/RNF: RF-2
  - Depende de: —
  - En `config.py`: constante de la ventana de ráfaga (1 s) y `parse_rate(text)`, que usa `re.fullmatch` con `[0-9]+` y sufijo opcional `[KkMm]` con `re.ASCII` (D5). Devuelve bytes por segundo (K = 1024, M = 1048576).
  - Hecho cuando: `tests/test_config.py` comprueba que `parse_rate` devuelve `1` para `"1"`, `512*1024` para `"512K"`, `2*1048576` para `"2m"` y `"2M"`, y `999999999*1048576` para `"999999999M"`; `pytest -q` pasa.

- [x] **T02 — `config.parse_rate`: valores inválidos**
  - RF/RNF: RF-2, RF-3, RNF-2
  - Depende de: T01
  - Rechazar con `UsageError` (código 2) cero, negativos, decimales, sufijos compuestos o desconocidos, espacios, cadena vacía y dígitos Unicode no ASCII. El mensaje es traducible, indica el valor y sugiere el formato (`512K`, `2M`; D5).
  - Hecho cuando: `tests/test_config.py` comprueba, para `"0"`, `"-1"`, `"1.5M"`, `"2MB"`, `"2MiB"`, `" 2M"`, `"2 M"`, `"2G"`, `"M"`, `""` y `"٣"`, que se lanza `UsageError` con `exit_code == ExitCode.USAGE`, que el mensaje contiene el valor recibido y el ejemplo de formato, y que pasa por `_()` (con una traducción inyectada el texto cambia).

---

## Fase 1 — El limitador

- [x] **T03 — `RateLimiter`: construcción y `max_read`**
  - RF/RNF: RF-1, RF-8, RNF-3
  - Depende de: T01
  - Crear `chunkget/ratelimit.py` con `RateLimiter(rate, clock=time.monotonic, sleep=time.sleep, burst_seconds=config.<constante>)`. Calcula `capacity = max(1, rate × ventana)`, saldo inicial lleno, y `max_read(size) = min(size, capacity)` (sección 3). Sin `consume` todavía. Sin importar `argparse` ni imprimir.
  - Hecho cuando: `tests/test_ratelimit.py` comprueba que con `rate=1` `max_read(1048576)` devuelve `1`; con `rate=1000` y ventana de 1 s devuelve `1000` para `size=5000` y `300` para `size=300`; con `rate` muy grande no recorta una lectura de 1 MiB; y que `tests/test_architecture.py` no detecta violaciones en `ratelimit.py`.

- [x] **T04 — `RateLimiter.consume`: espera por deuda**
  - RF/RNF: RF-4, RNF-5
  - Depende de: T03
  - Implementar `consume(n)` con los tres pasos de la sección 3: recargar con `min(capacity, tokens + (now − last) × rate)`, restar `n` y, si el saldo es negativo, llamar a `sleep(−tokens / rate)` sin tocar más estado.
  - Hecho cuando: `tests/test_ratelimit.py`, con reloj y `sleep` simulados (el `sleep` simulado avanza el reloj), comprueba que a `rate=1000` el consumo de `capacity` bytes seguidos no duerme, que el siguiente `consume(500)` duerme `0.5` s exactamente, y que 10 000 bytes consumidos en lecturas de 250 duran, en tiempo simulado, `10 − 1` s (P1). Ningún test llama al `sleep` real.

- [x] **T05 — Propiedades P2 a P5 del limitador**
  - RF/RNF: RF-4, RF-8, RNF-5 (casos límite «corte de red», «límite mayor que el fichero» y «cambios de hora»)
  - Depende de: T04
  - Solo tests (más los ajustes que revelen). Verifican las propiedades de la sección 3 con el reloj simulado.
  - Hecho cuando: `tests/test_ratelimit.py` contiene y pasa: (P2) tras un parón simulado de 60 s, solo se consumen sin esperar `capacity` bytes y el siguiente `consume` duerme; (P3) una descarga total menor que `capacity` nunca llama a `sleep`; (P4) con `n ≤ capacity` ninguna espera supera la ventana; (P5) el limitador solo llama a la función de reloj inyectada, nunca a `time.time`; y para una secuencia aleatoria con semilla fija se cumple `bytes ≤ rate × tiempo + capacity` en cada paso (P1).

---

## Fase 2 — Cliente HTTP

- [x] **T06 — `RangeStream` con limitador**
  - RF/RNF: RF-1, RF-10
  - Depende de: T04
  - `RangeStream` acepta `limiter=None`. Con limitador: pide `max_read(size)`, lee esa cantidad de la respuesta, llama a `consume(len(data))` y devuelve los datos (D2). Sin limitador, el código es el mismo de antes. Mantiene las comprobaciones de exceso y de fin prematuro.
  - Hecho cuando: `tests/test_http.py` comprueba, con una respuesta falsa y un limitador simulado, que los datos concatenados son idénticos a los originales, que ninguna lectura pedida a la respuesta supera `capacity`, que el total consumido en el limitador es igual al total leído, y que un exceso o un fin prematuro siguen lanzando `ServerIncompatibleError` y `RetryableError`.

- [x] **T07 — `RangeStream`: interrupción y errores durante la espera**
  - RF/RNF: RF-10, RF-11
  - Depende de: T06
  - Verificar que una excepción lanzada dentro de `sleep` (como la de `InterruptedByUser`) atraviesa `RangeStream.read` sin convertirse en `RetryableError`, y que un corte de red en la lectura siguiente se clasifica igual que sin límite (D4).
  - Hecho cuando: `tests/test_http.py` comprueba que con un `sleep` simulado que lanza `InterruptedByUser`, `read` propaga esa misma excepción (no `RetryableError`); y que un `OSError` de la respuesta tras una espera produce `RetryableError`, igual que en una prueba sin limitador.

- [x] **T08 — `fetch_bytes` en bloques (sin limitador)**
  - RF/RNF: RF-8, RF-10, RNF-6
  - Depende de: —
  - Refactor previo: `fetch_bytes` deja de usar `read(max_bytes + 1)` y lee en bloques de `config.BUFFER_SIZE` hasta `max_bytes + 1`, conservando las comprobaciones de `Content-Length`, de lectura incompleta y de tamaño máximo (D2).
  - Hecho cuando: los tests actuales de `fetch_bytes` en `tests/test_http.py` pasan sin cambios, y se añade uno que prueba un recurso mayor que `BUFFER_SIZE` (con `BUFFER_SIZE` reducido por `monkeypatch`) que se devuelve íntegro, y otro de un recurso mayor que `max_bytes` que lanza `ManifestInvalidError`.

- [x] **T09 — `fetch_bytes` con limitador**
  - RF/RNF: RF-5
  - Depende de: T04, T08
  - `fetch_bytes(url, max_bytes, timeout, limiter=None)`: cada bloque se acota con `max_read` y se descuenta con `consume`.
  - Hecho cuando: `tests/test_http.py` comprueba, con servidor local y limitador simulado, que el contenido devuelto es idéntico, que el limitador ha consumido exactamente `len(contenido)` bytes y que, con `rate` menor que el tamaño del recurso, el tiempo simulado dormido cumple `≥ (tamaño − capacity) / rate`.

- [x] **T10 — `open_range` pasa el limitador**
  - RF/RNF: RF-1
  - Depende de: T06
  - `open_range(url, start, end, timeout, *, total, limiter=None)` construye `RangeStream` con él.
  - Hecho cuando: `tests/test_http.py` pide un rango a un servidor local con un limitador simulado y comprueba que los datos son los del rango y que el limitador consumió `end − start` bytes; sin `limiter` el comportamiento y los tests existentes no cambian.

---

## Fase 3 — Orquestación de la descarga

- [x] **T11 — Propagar `limiter` por fragmentos y pasadas**
  - RF/RNF: RF-1, RF-5
  - Depende de: T10
  - Añadir `limiter=None` al final de `download_chunk`, `run_pass` y `run_passes` y pasarlo a `open_range`.
  - Hecho cuando: `tests/test_downloader.py` comprueba que `run_passes` con un limitador simulado descarga un manifest local de varios fragmentos y que la suma de bytes consumidos en el limitador es igual al tamaño del fichero; los tests existentes pasan sin cambios.

- [x] **T12 — Propagar `limiter` por la lectura del manifest**
  - RF/RNF: RF-5
  - Depende de: T09
  - Añadir `limiter=None` al final de `read_manifest`, `resolve_manifest` y `obtain_manifest` y pasarlo a `fetch_bytes`.
  - Hecho cuando: `tests/test_downloader.py` comprueba que `obtain_manifest` con una URL local y un limitador simulado consume del limitador los bytes del manifest, y que con un manifest en ruta local no consume nada.

- [x] **T13 — Propagar `limiter` por `download` y `download_manifest`**
  - RF/RNF: RF-1, RF-4, RF-5
  - Depende de: T11, T12
  - Añadir `limiter=None` al final de `download` y `download_manifest` y pasarlo hacia abajo. `download` usa el mismo limitador para el manifest y los fragmentos.
  - Hecho cuando: `tests/test_downloader.py` descarga con `download` un fichero de varios fragmentos desde un manifest por URL local con un limitador simulado y comprueba: fichero final idéntico al original, bytes consumidos = tamaño del manifest + tamaño del fichero, y tiempo simulado dormido `≥ (consumidos − capacity) / rate`.

- [x] **T14 — Fragmentos repetidos por hash incorrecto**
  - RF/RNF: RF-5, RF-10
  - Depende de: T13
  - Solo test (más ajustes si falla): ningún camino de reintento se salta el limitador.
  - Hecho cuando: `tests/test_downloader.py`, con un servidor que corrompe un fragmento la primera vez, comprueba que la descarga termina con el hash global correcto, que los bytes consumidos del limitador incluyen los del fragmento repetido (son mayores que el tamaño del fichero) y que el código de salida y el estado final son los mismos que sin limitador.

- [x] **T15 — El límite no se guarda y la reanudación es independiente**
  - RF/RNF: RF-6, RF-7
  - Depende de: T13
  - Solo tests (más ajustes si fallan).
  - Hecho cuando: `tests/test_downloader.py` comprueba que (a) el fichero de estado y el manifest generados con y sin limitador son idénticos byte a byte; (b) una descarga interrumpida a mitad y reanudada solo pide los fragmentos pendientes (contador de peticiones del servidor local); y (c) una reanudación con otro limitador, y otra sin él, aplican solo el suyo (el tiempo simulado dormido de la segunda ejecución es 0 sin limitador).

- [x] **T16 — Prueba en tiempo real de la velocidad media**
  - RF/RNF: RF-4, RNF-5
  - Depende de: T13
  - Una sola prueba con reloj real y `RateLimiter` real construido con ventana de 0,05 s (plan, sección 7), para ~1 MiB a 1 MiB/s.
  - Hecho cuando: `tests/test_downloader.py` mide con `time.monotonic` que la descarga tarda al menos `(tamaño − capacity) / rate` y menos de un valor holgado (por ejemplo 5 s), con el fichero final idéntico; la prueba completa dura menos de ~2 s.

---

## Fase 4 — Línea de comandos

- [x] **T17 — Opción `--limit-rate` y su validación**
  - RF/RNF: RF-3, RNF-2
  - Depende de: T02
  - En `cli.py`: añadir `--limit-rate RATE` solo al subcomando `download` y validar en `resolve_options` con `config.parse_rate` (D5), antes de cualquier conexión. Texto de ayuda traducible.
  - Hecho cuando: `tests/test_cli_options.py` comprueba que `download --limit-rate 0` y `--limit-rate 2MB` terminan con código 2 y un mensaje en stderr con el formato admitido, que el contador de peticiones del servidor local es 0, que `make-manifest --limit-rate 1M` termina con código 2 por opción desconocida, y que `--limit-rate 2M` válido no da error de uso.

- [x] **T18 — Un único limitador por ejecución en la CLI**
  - RF/RNF: RF-1, RF-5, RF-6, RF-8
  - Depende de: T13, T17
  - En `_run_download`: si `args.limit_rate` es `None`, no se crea limitador; si no, se crea **uno** y se pasa a `obtain_manifest` y a `download_manifest` (D3).
  - Hecho cuando: `tests/test_cli_download.py` comprueba con `monkeypatch` que con `--limit-rate 2M` se construye exactamente un `RateLimiter` con `rate == 2*1048576` y que ese mismo objeto llega a `obtain_manifest` y `download_manifest`; y que sin la opción ambos reciben `limiter=None`.

- [x] **T19 — Mensaje informativo del límite efectivo**
  - RF/RNF: RF-9, RF-8, RNF-2
  - Depende de: T18
  - Imprimir una sola línea al inicio, antes de leer el manifest, con el límite en forma legible y `/s` (D6), por el mismo canal que el resto de mensajes del reporter. Nada sin límite.
  - Hecho cuando: `tests/test_cli_download.py` comprueba que con `--limit-rate 2M` la salida contiene una única línea con el límite legible (por ejemplo `2.0 MiB/s`) antes de la primera línea de progreso, que sin la opción no aparece ninguna línea sobre el límite, y que con una traducción inyectada el texto cambia.

- [x] **T20 — Descarga completa por CLI con límite**
  - RF/RNF: RF-1, RF-5, RF-10
  - Depende de: T18
  - Solo tests de extremo a extremo con servidor local y `sleep` del limitador simulado.
  - Hecho cuando: `tests/test_cli_download.py` comprueba que `download --limit-rate 1M` con un manifest por URL local termina con código 0, que el fichero es idéntico al original, que se guardó el manifest local, y que el limitador llamó a `sleep` con una suma coherente con `(bytes − capacity) / rate`; y que una descarga con un hash de fragmento erróneo devuelve los mismos códigos de salida que sin límite.

- [x] **T21 — Reanudación por CLI con otro límite o sin él**
  - RF/RNF: RF-6, RF-8
  - Depende de: T20
  - Solo tests (más ajustes si fallan).
  - Hecho cuando: `tests/test_cli_download.py` interrumpe una descarga con `--limit-rate 1M` y comprueba que (a) reanudar sin la opción no construye ningún limitador ni llama a `sleep`; (b) reanudar con `--limit-rate 3M` construye un limitador con `3*1048576`; y (c) en ambos casos solo se solicitan al servidor los fragmentos pendientes.

- [x] **T22 — Interrupción durante una espera del limitador**
  - RF/RNF: RF-11
  - Depende de: T07, T18
  - Test en el estilo de `tests/test_cli_signals.py`: la CLI recibe SIGINT mientras el limitador está en `sleep`.
  - Hecho cuando: `tests/test_cli_signals.py` comprueba, con un límite muy bajo, que el proceso sale con el código de interrupción de la spec 001 (130) en menos de ~1 s tras la señal, sin esperar el resto de la espera, y que el estado guardado conserva los fragmentos ya validados.

---

## Fase 5 — Cierre

- [x] **T23 — Revisión final: arquitectura, traducción y cobertura de requisitos**
  - RF/RNF: RF-1 a RF-11, RNF-1 a RNF-6
  - Depende de: T01–T22
  - Comprobar `test_architecture.py` y `test_cli_translation.py` con los módulos y mensajes nuevos, que `ratelimit.py` solo usa la biblioteca estándar (`time`, `re`), que no se crea ningún fichero nuevo durante una descarga limitada (RNF-4) y que la cobertura de la tabla siguiente es completa. Rellenar la tabla de la sección siguiente.
  - Hecho cuando: `pytest -q` pasa completo; cada RF-1 a RF-11 de la tabla siguiente tiene al menos un test nombrado que pasa; y el directorio de trabajo de una descarga limitada contiene solo el destino y el manifest local (comprobado por un test).

---

## Cobertura de requisitos

Cada requisito tiene al menos un test con nombre que pasa (comprobado en T23). Se indican los tests más representativos; la columna «Tareas» dice dónde se implementó cada uno.

| Requisito | Tareas | Tests con nombre |
|---|---|---|
| RF-1 | T03, T06, T10, T11, T13, T18, T20 | `test_cli_download.py::test_a_limited_download_by_manifest_url_is_complete`, `test_downloader.py::test_a_real_download_does_not_exceed_the_rate` |
| RF-2 | T01, T02 | `test_config.py::test_parse_rate_valid`, `test_config.py::test_parse_rate_invalid_is_a_usage_error` |
| RF-3 | T02, T17 | `test_cli_download.py::test_an_invalid_limit_rate_transfers_nothing`, `test_cli_options.py::test_limit_rate_invalid_values_give_the_format` |
| RF-4 | T04, T05, T13, T16 | `test_ratelimit.py::test_p1_average_never_exceeds_the_rate_plus_one_burst`, `test_downloader.py::test_a_real_download_does_not_exceed_the_rate` |
| RF-5 | T09, T11, T12, T13, T14, T18, T20 | `test_downloader.py::test_download_limits_the_manifest_and_the_chunks_with_one_limiter`, `test_downloader.py::test_a_chunk_repeated_after_a_wrong_hash_is_charged_again` |
| RF-6 | T15, T18, T21 | `test_cli_download.py::test_resuming_without_a_limit_builds_no_limiter_and_never_waits`, `test_cli_download.py::test_resuming_with_another_limit_builds_a_limiter_with_the_new_rate` |
| RF-7 | T15 | `test_downloader.py::test_the_limit_is_not_stored_in_any_file`, `test_downloader.py::test_the_state_and_the_manifest_are_the_same_with_and_without_a_limit` |
| RF-8 | T03, T05, T08, T18, T19, T21 | `test_cli_download.py::test_without_a_limit_no_limiter_is_built_and_none_is_passed`, `test_ratelimit.py::test_p3_a_download_that_fits_in_the_capacity_never_sleeps` |
| RF-9 | T19 | `test_cli_download.py::test_the_limit_is_announced_in_a_readable_form`, `test_cli_download.py::test_without_a_limit_there_is_no_message` |
| RF-10 | T06, T07, T08, T14, T20 | `test_cli_download.py::test_a_chunk_with_a_wrong_hash_ends_the_same_way_with_a_limit`, `test_http.py::test_limited_stream_still_rejects_more_data_than_requested` |
| RF-11 | T07, T22 | `test_cli_signals.py::test_a_signal_during_a_limiter_wait_ends_the_download_at_once`, `test_http.py::test_an_interruption_during_the_wait_goes_through_read_untouched` |
| RNF-1 | T01, T23 | `test_architecture.py::test_the_whole_package_only_imports_the_standard_library` |
| RNF-2 | T02, T17, T19, T23 | `test_cli_translation.py::test_download_with_a_limit_is_translated`, `test_cli_translation.py::test_help_texts` |
| RNF-3 | T03, T23 | `test_architecture.py::test_the_rate_limiter_is_a_core_module_without_cli_constructs` |
| RNF-4 | T23 | `test_cli_download.py::test_a_limited_download_leaves_only_the_destination_and_the_manifest` |
| RNF-5 | T04, T05, T16 | `test_ratelimit.py::test_consume_only_uses_the_injected_sleep` |
| RNF-6 | T08 | `test_http.py::test_fetch_bytes_without_limiter_is_unchanged` |
