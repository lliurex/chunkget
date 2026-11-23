# Spec 003 - Repository
## 1. Problema que quiere resolver

 Se quiere que el usuario sin conocer la url desde donde se tiene que descargar un fichero, pueda crear un repositorio local de información que posteriormente se usara para descargar esos ficheros mediante chunkget.

## 2. Contexto

Existen usuarios que quieren descargar ficheros muy grandes ( >3Gb ) en un entorno donde la conexión se puede perder o donde deban interrumpir la descarga de este fichero pero no perder el tiempo invertido. El usuario esta en un ordenador con LliureX. Se va a poder conectar a un servidor que tenga soporte para el funcionamiento de chunkget ya que sera la herramienta con la que se realizaran las descargas de los ficheros.

## 3. Objetivo

Se ha de crear una herramienta llamada cgsrv que tendra los siguientes comandos:
 * update: Crea o actualiza un listado con los ficheros que puede descargar el sistema de los origenes que tenga configurados. Este listado se llamara a partir de ahora pool. 
 * list: Lista todos los ficheros disponibles en pool para ser descargados. 
 * search: Busca entre los ficheros del pool que coincidan con una busqueda difusa de una palabra proporcionada. 
 * Se permite usar ficheros temporales para la actualizacion del pool.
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
 * gestionar que usuarios tienen privilegios para ejecutar las tareas. Solo pueden hacerlo usuarios con privilegios
 * Dar soporte a otras plataformas que no sean linux.
 * crear una gestion de los distintos origenes. Los origenes se indicaran con una url en un fichero que creara un administrador del equipo

## 5. Comportamiento esperado

 * El administrador del equipo configura uno o varios origenes de ficheros
 * Un usuario con privilegios actualiza la informacion de estos origenes.
 * Si el pool no existe cuando se hace un update, se crea en ese comportamiento.
 * El usuario busca el fichero que quiere descargar ya sea con `list` para verlos todos o mediante `search` para buscar uno especifico
 * Al mostrar el listado de los ficheros disponibles se mostrara con un prefijo indicando el origen. En caso de ser el mismo fichero se agruparan pero se seguiran mostrando los distintos origenes.
 * cualquier usuario podra llamar la funcion `list` o `search` sin requerir identificacion ni autenticacion. `update` solo se podra llamar con un usuario privilegiado que debera ser implementado con soporte para polkit, sudo o root.
 * Las configuraciones, los pools y los manifest que se descarguen han de ser globales del equipo, no de usuario.
 * Cualquier cosa necesaria para relacionar manifests con origenes tendra que ir en el pool. No se modifica ningun manifest.

## 6. Requisitos funcionales
 * RF-1: Estructura de configuracion
    - Sera un fichero tipo ini file que contendra la seccion `options`, que contendra opciones de la ejecucion del servicio. Las otras secciones se trataran como los diferentes origenes
    - Existira tambien un directorio con terminacion `.d` que se podran dejar configuraciones extras y se leeran despues del fichero original.
    - El fichero de configuracion original y la ruta de configuraciones extras se definiran en el plan.
    - Las secciones de origenes tendran obligatoriamente un atributo llamado `url`, que definira la url a consultar para obtener la informacion.
    - En el momento de consulta, al campo `url` se le añadira al final `chunkget.index`, que contendra el nombre de los manifest que ha de descargarse de ese origen.
 * RF-2: Estructura del pool
    - Se creara un directorio por cada uno de los origenes configurados
    - Cada directorio de los origenes contendra los manifests que indique el `chunkget.index` de origen.
    - Si se necesita añadir informacion a alguno de esos manifests, se creara un unico fichero llamado info.json que relacionara el manifest de su directorio con la informacion extra que quiera asociar.

## 7. Criterios de aceptacion

 - Cuando un usuario ejecute `update`, el sistema consulta los origenes y actualiza la información local con la remota. Han de ser iguales en caso de que origen este en un estado valido (responda, no este corrupt, etc)
 - Cuando un usuario ejecute `list` se mostrara todos los ficheros que puede descargar segun su informacion local de todos los origenes disponibles. Si no hay resultados se indica que hay 0 resultados.
 - Cuando un usuario ejecute `search` solo se mostraran aquellos ficheros que coincidan mediante una busqueda difusa proporcionada por el usuario. Se normaliza el texto para que sea en minusculas y sin acentos. Si no hay resultados se indica que hay 0 resultados
 - Cualquier resultado de busqueda (`list`/`search`) se debera mostrar normalizado en minusculas , con el prefijo de su origen y agrupado en caso de que dos origenes distribuyan el mismo fichero. Para comprobar que es el mismo fichero se podra usar el global_hash del manifest del chunkget.
 - La busqueda difusa sera mediante una expresion regular con la libreria estandar de python
 - Las configuraciones,los pools y los manifest para actualizar han de ser globales del equipo.
 - `update` solo podra ser lanzado por un usuario root, que sudo permita o que lo permita una regla de polkit.
## 8. Restricciones

 - Se debe poder ejecutar en un sistema linux basado en ubuntu jammy o posteriores.

## 9. Casos limites

 * EC-01: El servidor remoto no esta accesible al hacer un update
   - Comportamiento esperado: Los datos locales del pool se mantienen sin actualizar ese pool. Se procede a seguir analizando el resto de pools.
 * EC-02: El fichero remoto esta corrupto
   - Comportamiento esperado: Los datos locales del pool se mantienen sin actualizar ese pool. Se procede a seguir analizando el resto de pools.
 * EC-03: Fichero de configuración de orígenes inexistente, vacio, mal formado o con esquema no soportado
   - Comportamiento esperado: al actualizar se informara del error y se ignorara esa fuente. Se procede a seguir analizando el resto de pools.
 * EC-04: Fichero de configuracion duplicadas: 
   - Comportamiento esperado: al actualizar se informara al usuario y solo se actualiza ese pool una vez. Se procede a seguir analizando el resto de pools.
 * EC-04: Pool vacio o inexistente antes de su uso.
   - Comportamiento esperado: se avisa al usuario de que no hay pool o que esta vacio. Si se esta actualizando y no existe, se crea.

## 10. Notas
 * En plan se implementara el canal mediante dbus de sistema con comprobacion de polkit y se asumira python3-dbus como dependencia.
 * 
