# Spec 003 - Repository
## 1. Problema que quiere resolver

 Se quiere que el usuario sin conocer la url desde donde se tiene que descargar un fichero, pueda crear un repositorio local de información que posteriormente se usara para descargar esos ficheros mediante chunkget.

## 2. Contexto

Existen usuarios que quieren descargar ficheros muy grandes ( >3Gb ) en un entorno donde la conexión se puede perder o donde deban interrumpir la descarga de este fichero pero no perder el tiempo invertido. El usuario esta en un ordenador con LliureX. Se va a poder conectar a un servidor que tenga soporte para el funcionamiento de chunkget ya que sera la herramienta con la que se realizaran las descargas de los ficheros.

## 3. Objetivo

Se define `pool` como el directorio que contiene la informacion necesaria ( tanto manifests como ficheros con informacion adicional ) para consultar y gestionar las descargas de ficheros de un origen.

Se ha de crear una herramienta llamada cgsrv que tendra los siguientes comandos:
 * update: Crea o actualiza un pool con los datos de una fuente remota a modo de base de datos para que pueda usarse por el resto de herramientas.
 * list: lista todos los ficheros que puede instalar de un repositorio que se le indique y que sea valido. Si no se le da ningun repositorio por defecto muestra todos los que sean validos.
 * search: Busca entre todos los pools que sean validos que coincidan con una expresion regular.
 * Se permite usar ficheros temporales para la actualizacion de los ficheros de un pool.

# 4. Alcance

### Incluye

 * creacion de una herramienta llamada cgsrv funcional desde el primer momento.
 * configuraciones del servicio para origenes
 * estructura de los indices en origenes y posibles ficheros necesarios en origen.
 * estructura del pool y ficheros necesarios.
 * canal de comunicacion entre servicio que ejecuta las acciones y lo que solicita el usuario.

### No incluye

 * Gestionar las descargas.
 * Compartir los ficheros descargados con otros ordenadores ( spec futura )
 * Gestion de usuarios que tienen permisos
 * Dar soporte a otras plataformas que no sean linux.
 * crear una gestion de los distintos origenes. Los origenes se indicaran mediante ficheros de configuracion.

## 5. Comportamiento esperado

 * El administrador del equipo configura uno o varios origenes de ficheros.
 * Un usuario con privilegios actualiza la informacion de estos origenes.
 * Cuando se realiza un update, por cada pool valido si este no existe en el sistema, se crea los ficheros necesarios para su funcionamiento.
 * El usuario busca el fichero que quiere descargar ya sea con `list` o mediante `search` para buscar algo que coincida con la cadena facilitada.
 * Los resultados obtenidos con `list` o `search` de los ficheros disponibles se mostraran ordenados alfabeticamente por el nombre del fichero con un prefijo indicando el origen. En caso de ser el mismo fichero se agruparan pero se seguiran mostrando los distintos origenes.
 * cualquier usuario podra llamar la funcion `list` o `search` sin requerir identificacion ni autenticacion. 
 * `update` solo se podra llamar con un usuario privilegiado que debera ser implementado con soporte para polkit, sudo o root.
 * Las configuraciones, los pools y los manifest que se descarguen han de ser globales del equipo, no de usuario.
 * Cualquier dato necesaria para relacionar manifests con origenes tendra que ir en el pool. No se añaden campos a los manifest descargados de origen.

## 6. Requisitos funcionales

 * RF-1: Estructura de configuracion
    - RF-1.1: Sera un fichero tipo ini file, codificado en UTF-8, que contendra la seccion `options`, que contendra opciones de la ejecucion del servicio. Las otras secciones se trataran como los diferentes origenes.
    - RF-1.2: Existira tambien un directorio con terminacion `.d` en el que se podran dejar configuraciones extras y que se leeran despues del fichero original. Solo se leen los ficheros terminados en `.conf` que no esten ocultos, en orden alfabetico (independiente del idioma del sistema). El resto se ignoran.
    - RF-1.3: El fichero de configuracion original y la ruta de configuraciones extras se definiran en el plan. Si no existe el fichero original pero si hay ficheros en el directorio `.d`, la configuracion es valida.
    - RF-1.4: Solo se tienen en cuenta los ficheros de configuracion que pertenezcan a root,que no puedan ser modificados por otros usuarios pero si que lo pueden leer. El resto se ignoran avisando al usuario.
    - RF-1.5: Los comentarios ocupan una linea completa y empiezan por `#` o `;`. No se admiten comentarios al final de una linea. Los valores se leen de forma literal: no existe una seccion de valores por defecto heredada por las demas ni sustitucion de variables.
    - RF-1.6: Cada fichero se valida por separado. Un fichero con errores de sintaxis o con una seccion repetida dentro de el mismo se ignora completo, avisando al usuario, y se sigue con el resto de ficheros.
    - RF-1.7: La seccion `options` puede aparecer en varios ficheros. Cada opcion toma el valor del ultimo fichero leido que la defina. Las opciones, sus valores por defecto y sus rangos se definen en el plan. Como minimo existiran opciones para: la version del formato de configuracion. Valores como el tiempo maximo de espera de red, y de los manifests y un certificado adicional de confianza para servidores internos, podran ser definidos por el administrador si fuese necesario.
    - RF-1.8: Si una opcion tiene un valor no valido se avisa al usuario y se usa su valor por defecto, salvo las opciones de certificado: un valor no valido en ellas aborta el `update` sin modificar el pool.
    - RF-1.9: Si la version del formato de configuracion es superior a la soportada se avisa al usuario y se intenta leer igualmente.
    - RF-1.10: El nombre de un origen es el nombre de su seccion. Solo puede contener letras minusculas sin acentos, digitos, `-` y `_`, ha de empezar por letra o digito y tener como maximo 63 caracteres. `options` es un nombre reservado. Un origen con un nombre no valido se ignora avisando al usuario. 
    - RF-1.11: Las secciones de origenes tendran obligatoriamente un atributo llamado `url`, que definira la url a consultar para obtener la informacion, y opcionalmente un atributo `enabled` (`yes`/`no`, por defecto `yes`) para desactivar el origen sin borrarlo.
    - RF-1.12: El campo `url` ha de usar el esquema `http` o `https`, tener servidor y no puede contener credenciales, parametros de consulta (`?`) ni fragmento (`#`). Se normaliza: esquema y servidor en minusculas, sin puerto por defecto, sin segmentos `.` ni `..`. Si la url no termina con `/` se debera añadir mediante logica. Un origen con una `url` no valida se ignora avisando al usuario.
    - RF-1.13: Las claves desconocidas, tanto en `options` como en los origenes, se ignoran avisando al usuario, para que una configuracion escrita para una version posterior de cgsrv no rompa una anterior.
 * RF-2: Estructura del pool
    - RF-2.1: Se creara un directorio por cada uno de los origenes configurados y activos, con el nombre del origen (RF-1.10).
    - RF-2.2: Cada directorio de los origenes contendra los manifests que indique el `chunkget.index` de origen.
    - RF-2.3: El pool contendra un fichero llamado `info.json`, que contendra una marca temporal como un campo del fichero, y un listado que relacione los manifest de chunkget que se haya descargado con nuevas claves que se necesiten.
 * RF-3: Comportamiento de `update`
    - RF-3.1: Cuando se ejecuta `update` se obtiene todos los origenes desde la configuracion que esten activos. Por cada uno de estos origenes al campo `url` de un pool de la configuracion se le añadira al final `chunkget.index` y se obtendra ese fichero para procesarlo.
    - RF-3.2: Por cada fichero `chunkget.index` procesado se ha de comprobar que existe una estructura de pool para el. Sino existe se crea.
    - RF-3.3: Por cada fichero `chunkget.index` si la marca temporal del `info.json` y del `chunkget.index` que tambien esta dentro del fichero difieren antes de la actualizacion, se descargaran en el directorio de pool correspondiente los ficheros indicados en `chunkget.index` marcados como `chunkget.manifest`. Aquellos manifests que esten en local pero no esten en el `chunkget.manifest` seran borrados. A continuacion se actualiza la marca temporal en `info.json`. Este caso tambien aplica si no existe el fichero `info.json`.
    - RF-3.3.1: Si la lista de `chunkget.manifest` esta vacia, no se borra nada.
    - RF-3.3.2: Los ficheros marcados como `chunkget.manifest` se almacenan en local en forma codificada, para evitar discrepancias.
    - RF-3.4: Cuando se ejecuta `update` si en el directorio que contiene los pools, existe algun pool que no esta definido en ninguna configuración, se borrara el directorio pool correspondiente con el nombre de origen (RF-1.10) sin seguir symlinks.
    - RF-3.5: Si el fichero `info.json` esta corrupto, se elimina este y se comporta como si se estuviese creando un pool nuevo.
 * RF-4: Comportamiento de `list` y `search`
    - RF-4.1: La configuracion se lee en cada `search` y `list`
    - RF-4.2: Si a `list` se le pasa un argumento, se buscara si se tiene un pool que coincida el nombre con el argumento. Si es asi se mostrara los nombres del fichero que indique los manifest que haya en local de ese pool. En caso contrario no mostrara nada.
    - RF-4.3: Si a `list` no se le pasa ningun argumento, se comportara como si RF-4.2 pero con todos los pools que tenga habilitado.
    - RF-4.4: El nombre de seccion en las configuraciones que definan los origenes son el prefijo que se muestra en `list`/`search` y el nombre de su directorio en el pool. (RF-1.10) 
    - RF-4.5: Tanto `search` como `list` obtienen los pools de la configuracion, y posteriormente consultan los datos en los directorios de cafa uno de ellos. Si un pool no esta habilitado, no se muestran valores de este, pero se informa de que ese pool esta deshabilitado.
    - RF-4.6: `list` y `search` consultan la configuracion para obtener los repositorios que ha de leer. Estos seran aquellos que tengan una contentan una configuracion que no este deshabilitada.
    - RF-4.7: El resultado obtenido tanto de `list` como de `search` mostrara, el nombre precedido de origen al que pertenece (RF-1.10) y el tamaño del fichero.
 * RF-5: info.json
    - RF-5.1: el fichero tendra un campo llamado `timestamp` que sera un float que sera una marca de tiempo
    - RF-5.2: el fichero tendra una lista de objetos. Cada objeto tendra un atributo llamado file, que hara referencia al fichero con el que esta relacionado. Otro atributo sera params, que sera un objeto con opciones que pueda necesitar para extender la informacion de los manifests.
 * RF-6: chunkget.index
    - RF-6.1: el fichero tendra un campo llamado `timestamp` que sera un float que sera una marca de tiempo
    - RF-6.2: el fichero tendra una lista con los nombres de los manifests que esta exportando llamada `chunkget.manifest`. Estos nombres seran rutas relativas a partir de donde este el fichero chunkget.index y servira para descargarse mediante el comando `update`
    

## 7. Criterios de aceptacion

 - Cuando un usuario ejecute `update`, el sistema consulta la configuracion, obtiene los origenes y actualiza la información local con la remota.  
 - Cuando un usuario ejecute `list` sin argumentos se mostrara todos los ficheros que puede descargar segun su informacion local de todos los origenes habilitados. Si no hay resultados se indica que hay 0 resultados.
 - Cuando un usuario ejecute `list` con un argumento se mostrara todos los ficheros que puede descargar de un origen segun su informacion local. Si no hay resultados se indica que hay 0 resultados.
 - Cuando un usuario ejecute `search` solo se mostraran aquellos ficheros que coincidan mediante una busqueda que coincida con una expresion regular proporcionada por el usuario. Se ignorara diferencia entre mayusculas y minusculas. Si no hay resultados se indica que hay 0 resultados
 - Cualquier resultado de busqueda (`list`/`search`) se mostrara con el prefijo de su origen y agrupado en caso de que dos origenes distribuyan el mismo fichero. Para comprobar que es el mismo fichero se podra usar el global_hash del manifest del chunkget.
 - La busqueda mediante expresion regular sera mediante la libreria estandar de python.
 - Las configuraciones,los pools y los manifest para actualizar han de ser globales del equipo.
 - `update` solo podra ser lanzado por un usuario root, que sudo permita o que lo permita una regla de polkit.

## 8. Restricciones

 - Se debe poder ejecutar en un sistema linux basado en ubuntu jammy o posteriores.

## 9. Casos borde

 * CB-01: Un origen no esta accesible al hacer un update
   - Comportamiento esperado: Los datos locales del pool al que haga referencia ese origen se mantienen sin actualizar. Se procede a seguir analizando el resto de pools.
 * CB-02: El fichero remoto esta corrupto.
   - Comportamiento esperado: Los datos locales del pool se mantienen sin actualizar ese pool. Se procede a seguir analizando el resto de pools. Se informa al usuario.
 * CB-03: Fichero de configuración mal formado, con una seccion repetida dentro del mismo fichero o con permisos inseguros
   - Comportamiento esperado: al actualizar se informara del error y se ignorara ese fichero completo. Se procede a seguir analizando el resto de ficheros. No se elimina ningun directorio del pool en ese `update` (RF-2).
 * CB-04: Origen con nombre no valido, sin `url`, con `url` mal formada o con esquema no soportado (file://, ftp://)
   - Comportamiento esperado: al actualizar se informara del error y se ignorara ese origen. Se procede a seguir analizando el resto de origenes. No se borra la informacion local si es que existia.
 * CB-05: Origenes duplicados: el mismo nombre de origen en varios ficheros o la misma `url` normalizada en origenes con nombres distintos
   - Comportamiento esperado: al actualizar se informara al usuario, se usara el ultimo leido y solo se actualiza ese pool una vez. Se procede a seguir analizando el resto de pools.
 * CB-06: Configuracion inexistente para un pool que existe en el sistema de ficheros.
   - Comportamiento esperado: al actualizar se informara del error y se borra el pool.
 * CB-07: Pool vacio o inexistente antes de su uso pero definido en la configuracion.
   - Comportamiento esperado: se avisa al usuario de que no hay pool o que esta vacio. Si se esta actualizando y no existe, se crea.

## 10. Notas
 * En plan se implementara el canal mediante dbus de sistema con comprobacion de polkit y se asumira python3-dbus como dependencia.
