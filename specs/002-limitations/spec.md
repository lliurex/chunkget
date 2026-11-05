# Spec 002 — Límite de ancho de banda

## 1. Contexto y objetivo
Una descarga de varios GB con chunkget puede ocupar toda la conexión del descargador y degradar el resto de usos de la red (videollamadas, navegación, otros equipos de un aula o una oficina). Esto es especialmente relevante en conexiones inestables o compartidas, que son el escenario objetivo del proyecto. Objetivo de esta fase: permitir al descargador fijar una velocidad máxima de descarga, de modo que la descarga siga siendo fragmentada, validada y reanudable (spec 001) pero con un consumo de red acotado.

## 2. Usuarios
- **Descargador**: usuario que ejecuta `download` y quiere limitar la red que consume. Es el único usuario afectado en esta fase.
- **Publicador**: no se ve afectado; `make-manifest` no cambia.

## 3. Historias de usuario
- HU-1: Como descargador, quiero indicar una velocidad máxima de descarga para no saturar mi conexión mientras trabajo.
- HU-2: Como descargador, quiero expresar el límite con sufijos habituales (K, M) para no tener que calcular bytes.
- HU-3: Como descargador, quiero que el límite se respete también tras reintentos y reanudaciones para que un corte no me deje sin control sobre el consumo.
- HU-4: Como descargador, quiero que, si no indico límite, la descarga se comporte exactamente como en la spec 001.

## 4. Requisitos funcionales (EARS)
- RF-1: Cuando el descargador indique un límite de velocidad al ejecutar el comando `download`, el sistema limitará la velocidad de transferencia de la descarga a ese valor.
- RF-2: El sistema aceptará el límite como un número entero positivo seguido opcionalmente de un sufijo `K` o `M` (insensible a mayúsculas), interpretado en bytes por segundo con base 1024 (`K` = 1024 B/s, `M` = 1024 K/s). Sin sufijo, el valor se interpreta en bytes por segundo.
- RF-3: Si el valor indicado como límite no es válido (cero, negativo, no numérico, sufijo desconocido o con decimales), entonces el sistema terminará con un error distinto de 0, indicará que el valor no es válido y sugerirá el formato admitido, según RF1.3 de la spec 001, sin haber iniciado ninguna transferencia.
- RF-4: El límite se interpretará como velocidad media global de la descarga: mientras dure la ejecución, la velocidad media sostenida no superará el valor indicado, admitiéndose ráfagas breves por encima del límite.
- RF-5: Mientras exista un límite activo, el sistema lo aplicará al conjunto de la transferencia de datos de la ejecución, incluidos los fragmentos descargados de nuevo por haber fallado su validación (RF10 de la spec 001) y la descarga del manifest cuando este se indique como URL (RF6 de la spec 001).
- RF-6: Cuando el descargador reanude una descarga interrumpida, el sistema aplicará únicamente el límite indicado en esa ejecución; si no se indica ninguno, la descarga no tendrá límite, con independencia del límite usado en ejecuciones anteriores.
- RF-7: El sistema no guardará el límite de velocidad en el fichero de estado ni en el manifest.
- RF-8: Si el descargador no indica límite, el sistema se comportará igual que en la spec 001, sin introducir esperas.
- RF-9: Cuando el comando `download` inicie una transferencia con límite activo, el sistema informará al usuario del límite efectivo aplicado, expresado de forma legible.
- RF-10: El límite de velocidad no alterará la validación de fragmentos, la validación global, el tratamiento de errores ni los códigos de salida definidos en la spec 001; un fragmento descargado con límite se validará igual que uno descargado sin él.
- RF-11: Cuando el descargador interrumpa la ejecución (Ctrl-C) o se produzca un corte de red durante una espera impuesta por el límite, el sistema se comportará como en los casos límite de la spec 001, sin que la espera retrase la salida de forma perceptible.

## 5. Requisitos no funcionales
- RNF-1: Debe funcionar en Ubuntu jammy y noble usando solo funcionalidades y librerías empaquetadas en ambas versiones.
- RNF-2: Todos los mensajes nuevos serán traducibles; el código y los comentarios estarán en inglés (constitución).
- RNF-3: La lógica de limitación será independiente de la interfaz de línea de comandos (RNF4 de la spec 001).
- RNF-4: La limitación no escribirá ficheros adicionales ni temporales (constitución, persistencia sin temporales).
- RNF-5: Las pruebas de la limitación no usarán red externa, solo red local, y no dependerán de esperas largas para ser deterministas.
- RNF-6: Sin límite activo no habrá degradación de rendimiento apreciable respecto a la spec 001.

## 6. Casos límite
- Límite muy bajo (p. ej. 1 B/s) o mayor que la velocidad real de la conexión: en el segundo caso no tiene efecto; en el primero la descarga es válida, aunque extremadamente lenta.
- Límite mayor que el tamaño total del fichero o fichero menor que un fragmento: la descarga se completa sin esperas innecesarias.
- Límite con valores desbordantes o extremadamente grandes (p. ej. `999999999M`): se acepta si es un entero positivo válido y equivale a no limitar en la práctica.
- Valores con espacios, mayúsculas/minúsculas mezcladas (`2m`, `2M`) o sufijos compuestos (`2MB`, `2MiB`): solo se admiten los definidos en RF-2.
- Corte de red a mitad de fragmento con límite activo: se reintenta como en la spec 001 y el tiempo de espera ya consumido no se acumula como crédito de velocidad.
- Reanudación con un límite distinto al de la ejecución anterior: rige el nuevo (RF-6).
- Velocidad de la ejecución afectada por el reloj del sistema (cambios de hora): la medición no debe depender de la hora de pared.

## 7. Fuera de alcance
- Límite de ancho de banda en `make-manifest`, incluida la descarga del fichero de origen (RF3 de la spec 001).
- Valor por defecto configurable y persistente del límite (ni en estado, ni en manifest, ni en configuración global).
- Límites de tamaño de fichero, espacio en disco, número de reintentos, timeouts y duración total.
- Cambiar el límite durante la ejecución (señales, comandos interactivos).
- Programación horaria del límite (p. ej. límite distinto de día y de noche).
- Descargas en paralelo y reparto del límite entre conexiones.
- Unidades en bits por segundo o con prefijos decimales (`kB`, `MB` base 1000).
- Cualquier cambio en el formato del manifest o del fichero de estado.

## 8. Criterios de finalización
- `download` con límite válido produce un fichero idéntico al original, con velocidad media no superior al límite dentro de la tolerancia que fije el plan.
- `download` sin límite se comporta igual que antes de esta fase.
- Un valor de límite inválido termina con código distinto de 0, mensaje traducible y sin transferir datos.
- Una descarga interrumpida y reanudada con límite sigue descargando solo lo pendiente y respeta el límite de la nueva ejecución.
- Existen pruebas que cubren los requisitos RF-1 a RF-11 y `pytest -q` pasa completo.

## 9. Dudas abiertas
- [NECESITA ACLARACIÓN] Tolerancia numérica aceptable para considerar que se cumple RF-4 (p. ej. ±10 % sobre la media) y ventana de ráfaga permitida; se propone fijarla en el plan.
- [NECESITA ACLARACIÓN] ¿El límite incluye la sobrecarga de protocolo (cabeceras HTTP) o solo los bytes de contenido? Se asume solo contenido.
- [NECESITA ACLARACIÓN] ¿Cómo se comporta el límite cuando el servidor responde con redirecciones? Se asume que se aplica a la transferencia total sin distinción.
- [NECESITA ACLARACIÓN] Mensaje y nivel de detalle al informar del límite efectivo (RF-9): ¿una línea inicial o también progreso con velocidad actual?
- [NECESITA ACLARACIÓN] ¿Hace falta una cota máxima aceptada para el valor del límite, o cualquier entero positivo es válido?
