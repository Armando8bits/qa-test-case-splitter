# Generador de Artefactos QA

> **Créditos:** este proyecto es una optimización de rendimiento y de consumo de recursos
> basada en el proyecto original de **Jonathan Plasencia**. Ver [Créditos](#créditos).

Toma un JSON de casos de prueba (`QA-CASOS-PARSEADOS`) y un archivo `.proto`, reparte los casos entre testers y genera:

| Artefacto | Contenido |
|---|---|
| `postman_collection.json` | Colección Postman 2.1, una carpeta por tester |
| `distribucion_ejecucion_por_tester.zip` | Un `.txt` por tester con precondiciones, ejecución del SP y postcondiciones |
| `comandos_grpcurl_por_tester.zip` | Una carpeta por tester con todos sus comandos `grpcurl` |
| `casos_detallados_por_tester.zip` | Un `.txt` por caso con las secciones Sybase, REST y gRPC |

Hay dos formas de usarlo, con la misma lógica:

- **Modo gráfico (web local):** una página en tu navegador.
- **Modo CLI:** menú de consola o una sola línea de comandos.

**Requisitos:** Python 3.10 o superior. **No hay que instalar nada** (solo librería estándar).

## Estructura

```
project/
├── cli_menu/            Modo CLI, y la lógica compartida (qa_cli/)
├── web_menu/            Modo gráfico (servidor local + HTML/CSS/JS)
│   └── tests/           Tests (unittest)
├── MANUAL_USUARIO.txt   Manual de usuario paso a paso
└── README.md
```

`web_menu` importa `cli_menu/qa_cli`, así que las dos carpetas deben permanecer juntas.

---

## Modo gráfico

```powershell
python web_menu/main.py
```

Abre el navegador por defecto en `http://127.0.0.1:47831/`. Para terminar, usa el botón **Cerrar** de la página o Ctrl+C en la consola.

| Opción | Efecto |
|---|---|
| `--port N` | Puerto inicial. Por defecto **47831**, poco común para no chocar con otros proyectos. Si está ocupado, prueba los 20 siguientes. |
| `--no-browser` | No abre el navegador automáticamente. |

Cómo funciona:
- El servidor escucha solo en `127.0.0.1` y rechaza peticiones con `Host` u `Origin` que no sean locales.
- No guarda estado ni archivos: todo se genera en memoria y se descarga desde el navegador.
- Al cerrar el servidor no queda nada que limpiar.

## Modo CLI

Interactivo, con menú:

```powershell
python cli_menu/main.py
```

```
1) Cargar y validar JSON + .proto
2) Configurar testers
3) Generar artefactos
4) Ver resumen actual
5) Salir
```

No interactivo, en una sola línea:

```powershell
python cli_menu/main.py --json "C:\ruta\QA-CASOS-PARSEADOS.json" --proto "C:\ruta\servicio.proto" --testers "Ana,Beto,Carlos"
```

| Parámetro | Descripción |
|---|---|
| `--json` | Ruta del archivo JSON |
| `--proto` | Ruta del archivo `.proto` |
| `--testers` | Nombres separados por comas (los repetidos se numeran) |

Los tres son obligatorios juntos. Si usas rutas con espacios, ponlas entre comillas dobles. En Windows también puedes usar `py` en lugar de `python`.

Los archivos se guardan en `output/` (raíz del proyecto). Este modo guarda copia en disco; el gráfico no.

---

## Reglas de distribución

- Los casos se asignan de forma **secuencial**, en el orden del JSON.
- El reparto es **lo más equitativo posible**: 58 casos entre 5 testers dan 12, 12, 12, 11 y 11.
- **No** se agrupa por escenario ni por grupo funcional.
- Los nombres de testers no pueden estar vacíos y tienen un máximo de **40 caracteres**.
- Si hay **nombres repetidos**, no es un error: se numeran (`Ana`, `Ana` → `Ana 1`, `Ana 2`) y se muestra un aviso. Lo mismo ocurre con nombres que darían el mismo archivo, como `Ana` y `ana` (Windows no distingue mayúsculas) o `A/B` y `A:B` (los caracteres `\ / : * ? " < > |` se cambian por `_`). Así ningún tester pierde sus casos al descomprimir.
- Se necesitan **al menos 2 testers** (con uno no hay nada que repartir).
- No puede haber más testers que casos.

## Formato del JSON de entrada

Debe ser un objeto con dos secciones:

- `metadata`, con los campos obligatorios `sp_objetivo`, `base_datos`, `base_url`, `endpoint`, `grpc_host` y `grpc_service_method`. Opcionales: `total_casos`, `total_grupos`, `microservicio` y `fecha_generacion`.
- `casos_prueba`, una lista no vacía donde cada caso tiene al menos `id` y `nombre`.

El archivo `.proto` se usa solo por su **nombre**, para armar los comandos `grpcurl`. No se lee su contenido.

## Tests

```powershell
python -m unittest discover -s web_menu/tests -v
```

Cubren la API, el servidor HTTP, la seguridad, el manejo de puertos y la regla de nombres de testers. No cubren el JavaScript del navegador.

## Logs

Ambos modos escriben en `logs/app_cli.log`.

## Errores comunes

| Mensaje | Qué hacer |
|---|---|
| `El archivo JSON no existe` / `El archivo .proto no existe` (CLI) | Revisa la ruta; si tiene espacios, usa comillas. |
| `JSON invalido (linea X, columna Y)` | El JSON tiene un error de sintaxis en esa posición. |
| `Faltan campos obligatorios en metadata` | Completa los campos que indica el mensaje. |
| `No existe la seccion 'casos_prueba' o esta vacia` | El JSON no trae casos. |
| Error de testers | Menos de 2 testers, nombre vacío o de más de 40 caracteres, o más testers que casos. |
| El puerto está ocupado | No hace falta hacer nada: el modo gráfico usa el siguiente libre. La URL aparece en la consola. |
| No aparecen archivos en `output` (CLI) | Revisa `app_cli.log` y los permisos de escritura. |

## Uso con scripts

Si siempre procesas la misma estructura, el modo CLI no interactivo sirve para integrarlo en un `.bat` o en automatizaciones.

## Créditos

El proyecto original, el concepto y la lógica de generación de artefactos son autoría de
**Jonathan Plasencia**. Esta versión no cambia lo que se genera: es una **optimización de
rendimiento y de consumo de recursos** sobre ese trabajo, que consistió en:

- Eliminar las dependencias externas (Streamlit, pandas y openpyxl): ahora solo usa la
  librería estándar de Python y no hay nada que instalar.
- Reemplazar la interfaz de Streamlit por una página web local ligera (HTML, CSS y JavaScript)
  servida por un servidor mínimo, y mantener el modo CLI.
- Compartir la lógica entre el modo CLI y el modo gráfico, sin duplicarla.
- Añadir tests y ajustes de usabilidad y validación en la interfaz.
