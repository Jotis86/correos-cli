# correos-cli

CLI de solo lectura para **Correos** (España): seguimiento de envíos, códigos postales, oficinas,
Citypaq, buzones y puntos de conveniencia. **Sin cuenta, sin cookies y sin claves.** Salida JSON
por defecto, pensada para scripts y agentes.

```bash
correos seguir PQ0TST0000000000000001X
correos mis-envios add PQ0TST0000000000000001X --nombre zapatillas
correos watch --todos --notificar
correos comprobar "Gran Vía 1, 28004 Madrid"     # ¿está bien el CP? (no: es 28013)
correos destino 35001                            # ¿hay aduana para enviar a Canarias?
correos cerca 36201
correos oficinas 36201 --abierta-a "sábado 11:00"
```

> No es un proyecto oficial de Correos ni está afiliado a la Sociedad Estatal Correos y Telégrafos.
> Usa la misma API interna que la web pública `correos.es`, que puede cambiar sin aviso.

## Instalación

```bash
uv tool install correos-cli            # solo CLI
uv tool install 'correos-cli[mcp]'     # con servidor MCP
brew install Jotis86/tap/correos       # Homebrew (macOS y Linux), sin MCP
```

Desde el checkout:

```bash
./scripts/sync.sh
./scripts/run.sh --help
```

## Comandos

| Comando | Qué hace |
| --- | --- |
| `correos seguir CÓDIGO [CÓDIGO...]` | Estado, fase y eventos del envío (últimos ~6 meses) |
| `correos seguir --file codigos.txt` | Muchos a la vez (uno por línea, `-` para stdin, máximo 50) |
| `correos validar CÓDIGO [CÓDIGO...]` | Comprueba el formato en local, y el país de origen en los internacionales |
| `correos mis-envios` | Estado de todos tus envíos guardados (`--local` para no consultar) |
| `correos mis-envios add CÓDIGO --nombre "zapatillas"` | Guarda un envío con nombre |
| `correos mis-envios rm CÓDIGO\|NOMBRE` | Lo quita de la lista |
| `correos mis-envios limpiar [--no-encontrados]` | Quita los entregados (y los que Correos ya no conoce) |
| `correos watch CÓDIGO` / `correos watch --todos` | Vigila envíos y avisa cuando cambian |
| `correos cp "dirección"` | Código postal de una dirección (`--detalle` añade núcleos de población) |
| `correos cp 36201` | Ficha del CP: municipio, provincia, núcleos y CP vecinos |
| `correos cp --lat 40.4169 --lon -3.7035` | CP de unas coordenadas, comprobado con el contorno |
| `correos comprobar "Calle X 5, 36201 Vigo"` | ¿Es correcto el CP de la dirección? Antes de enviar |
| `correos destino CP [--desde CP]` | Territorio, impuesto y si hay aduana (Canarias, Ceuta, Melilla). Sin red |
| `correos zona 36201 [--punto lat,lon \| --direccion "…"]` | Contorno GeoJSON del CP y si un punto cae dentro |
| `correos cerca LUGAR [--abierta-ahora]` | La oficina, Citypaq, punto y buzón más cercanos (una sola consulta) |
| `correos oficinas LUGAR [--abierta-ahora] [--sabado] [--cita-previa]` | Oficinas cercanas con horario y teléfono |
| `correos puntos LUGAR` | Puntos de conveniencia (comercios) para dejar o recoger paquetes |
| `correos citypaq LUGAR [--incluir-privados]` | Taquillas Citypaq cercanas |
| `correos buzones LUGAR` | Buzones más cercanos |
| `correos completion bash\|zsh\|fish` | Script de autocompletado para tu shell |
| `correos mcp` | Servidor MCP por stdio para agentes |

`LUGAR` puede ser un código postal (`36201`), una dirección (`"Gran Vía 1 Madrid"`), `--cp 36201`
o `--lat 42.23 --lon -8.72`. Todos los comandos de lugar aceptan `--radio METROS` y `--limit N`.

`oficinas`, `puntos` y `citypaq` aceptan además filtros de horario calculados por el CLI:

- `--abierta-a "sábado 11:00"`: abiertas en ese momento. Vale `hoy`, `mañana`, `lunes`…`domingo`,
  una hora sola (`18:30`, hoy) o una fecha (`2026-12-24 10:00`).
- `--cierra-despues 20:00`: que sigan abiertas después de esa hora (ese día, u hoy).

Cada resultado trae `cierra_en_min`: minutos hasta el cierre si está abierta ahora.

En domingo y en los festivos nacionales y de la comunidad autónoma del sitio (por su CP) se usa
el horario de "festivos". Los festivos salen de la librería
[`holidays`](https://pypi.org/project/holidays/), sin red; los locales no se conocen.

Opciones globales (van antes del comando):

- `--format table`: tabla para leer a mano. `--fields a,b,c` elige las columnas.
- `--format geojson`: los resultados con coordenadas como `FeatureCollection`, para abrir en
  [geojson.io](https://geojson.io) o QGIS. `zona` ya sale en GeoJSON.
- `--timeout SEGUNDOS`.
- `--version`.

## Salida

### `correos seguir`

```json
{
  "codigo": "PQ0TST0000000000000001X",
  "estado": "ENTREGADO",
  "fase": 4,
  "resumen": "Entregado",
  "ultimo_evento": "2026-04-13T14:50:51",
  "entregado": true,
  "aduanas": false,
  "envios_asociados": [],
  "eventos": [
    {
      "fecha": "2026-04-08T13:10:02",
      "fase": 2,
      "estado": "EN CAMINO",
      "resumen": "Admitido.",
      "detalle": "El envío ha tenido admisión en origen.",
      "unidad": "2145004"
    }
  ],
  "num_eventos": 9
}
```

Además, `dias_en_transito`, `horas_sin_movimiento`, `parado` y `umbral_parado_horas`. Un envío
sin entregar que pasa más de **2 días laborables** (48 h) sin eventos sale como
`"parado": true`. Si viene del extranjero (código S10 que no termina en `ES`), el umbral es de
**5 días laborables** (120 h), porque en aduana y en tránsito internacional pasan días sin
eventos. No cuentan los fines de semana ni los festivos nacionales. `--umbral-horas N` cambia el
umbral en `seguir`, `mis-envios` y `watch`. `watch` avisa cuando un envío se para:
`⚠️ zapatillas: … quizá toque reclamar`.

Fases que devuelve Correos: `2` EN CAMINO, `3` EN ENTREGA, `4` ENTREGADO. Las fechas son hora
local española sin zona, en ISO 8601. Con varios códigos la salida es
`{"envios": [...], "count", "encontrados", "entregados"}`, y los que no existen llevan
`"encontrado": false`.

### `correos oficinas`

```json
{
  "lugar": {"consulta": "36201", "texto": "36201, Vigo, Pontevedra, Galicia, ESP", "lat": 42.239, "lon": -8.714},
  "tipo": "oficinas",
  "resultados": [
    {
      "id": "3600011",
      "nombre": "VIGO OP",
      "tipo": "OFICINA PRINCIPAL",
      "direccion": "Pra. De Compostela 3",
      "codigo_postal": "36201",
      "distancia_m": 599,
      "telefono": "986438144",
      "abierta_ahora": true,
      "cita_previa": true,
      "abre_sabado": false,
      "horario": {"lunes": "DE 08:30 A 20:30", "sabado": null, "festivos": null},
      "url": "https://sqr.correos.es/gmbof3600011"
    }
  ],
  "count": 1
}
```

`abierta_ahora` lo calcula Correos; `cierra_en_min`, el CLI con el horario. Un día sin servicio
sale como `null` en `horario`.

### `correos comprobar`

```json
{
  "consulta": "Gran Vía 1, 28004 Madrid",
  "cp_escrito": "28004",
  "numero": "1",
  "correcto": false,
  "cp_correos": "28013",
  "direccion_correos": "Calle Gran Vía 1, 28013, Madrid, Madrid, Comunidad de Madrid, ESP",
  "confianza": "alta",
  "motivo": "según Correos el CP de esa dirección es el 28013, no el 28004"
}
```

Solo acepta una sugerencia de Correos con la misma calle, el mismo número y el mismo municipio (o
provincia): para "Gran Vía 1 Madrid", la primera sugerencia de Correos es de Arganda del Rey. Si no
hay ninguna fiable, sale con código 4 y las sugerencias que vio. Sin número, `confianza` es `baja`:
en calles largas el CP cambia con el número (Urzaiz 10 es 36201; Urzaiz 150, 36205).
`"correcto": false` es una respuesta, no un error: sale con 0.

### `correos destino`

Territorio (`peninsula`, `baleares`, `canarias`, `ceuta`, `melilla`), impuesto (`IVA`, `IGIC`,
`IPSI`) y `aduana_mercancias`. Canarias, Ceuta y Melilla están fuera del territorio del IVA de la
UE, así que los envíos con mercancía entre ellas y la Península o Baleares pasan aduana; los de
solo documentos, no. Con `--desde CP` tiene en cuenta el origen (por defecto, Península). No
fija umbrales de valor ni documentos exactos: enlaza la
[información aduanera de Correos](https://www.correos.es/es/es/atencion-al-cliente/informacion-aduanera).

### `correos mis-envios`

Tu lista se guarda en `~/.local/state/correos-cli/envios.json` y no sale de tu ordenador.

```bash
correos mis-envios add PQ0TST0000000000000001X --nombre zapatillas
correos --format table mis-envios
```

```text
nombre      codigo                   estado     resumen    ultimo_evento
----------  -----------------------  ---------  ---------  -------------------
zapatillas  PQ0TST0000000000000001X  ENTREGADO  Entregado  2026-04-13T14:50:51
```

### `correos watch`

Escribe una línea JSON por cada cambio (y en la primera comprobación) y puede avisarte:

| Opción | Aviso |
| --- | --- |
| `--notificar` | Notificación de escritorio (macOS; en Linux, `notify-send`) |
| `--ntfy TEMA` | Mensaje en [ntfy.sh](https://ntfy.sh) (o `--ntfy https://tu-servidor/tema`) |
| `--telegram` | Mensaje de tu bot: exporta `CORREOS_TELEGRAM_TOKEN` y `CORREOS_TELEGRAM_CHAT` |
| `--webhook URL` | POST con el evento en JSON |

Los mensajes son legibles: `📦 zapatillas: EN ENTREGA · En reparto`. El resultado de cada aviso
sale en `avisos` (`{"ntfy": true, …}`); si uno falla, la vigilancia sigue.

- `correos watch CÓDIGO`: termina cuando se entrega (`--seguir-tras-entrega` para no parar).
- `correos watch --todos`: vigila tu lista de `mis-envios` y **no termina**. Relee la lista en cada
  vuelta, así que los envíos que añadas entran solos, y deja de consultar los entregados.
- El intervalo mínimo es de 5 minutos (`--intervalo 15m` por defecto).
- `--solo-fases 3,4`: avisa solo cuando el envío está en esas fases (2 en camino, 3 en entrega,
  4 entregado). Un envío parado se avisa siempre. Los demás cambios salen en stdout con
  `"aviso": "omitido"`.
- `--silencio 23:00-08:00`: los avisos de ese tramo se aplazan (`"aviso": "aplazado"`) y se
  envían en la primera comprobación fuera de él (`"aviso": "enviado_tras_silencio"`). Si el
  envío de `correos watch CÓDIGO` se entrega de noche, espera a que acabe el silencio para avisar.

Para cron, `--once` hace una sola comprobación y compara con la anterior:

```cron
*/30 * * * * correos watch --todos --once --ntfy mi-tema-secreto
```

El último estado visto se guarda en `~/.local/state/correos-cli/watch.json`, y los avisos
aplazados en `watch_pendientes.json` (`$CORREOS_STATE_DIR` para cambiar la carpeta). Así
`--silencio` funciona también con `--once` desde cron. Los temas de ntfy.sh son públicos: elige uno difícil de
adivinar.

## Códigos de salida

| Código | Significado |
| --- | --- |
| 0 | Éxito (también `zona` con `"dentro": false`) |
| 1 | Error interno |
| 2 | Argumentos inválidos (código o CP mal formado, opciones incompatibles) |
| 4 | Sin datos: envío desconocido o caducado, dirección no encontrada |
| 5 | Correos no responde, timeout o bloqueo |
| 7 | La API ha cambiado de formato |

Los errores van a stderr como `{"error": {"type", "message", "exit_code"}}`.

## MCP

```bash
uv tool install 'correos-cli[mcp]'
claude mcp add correos -- correos-mcp
```

Herramientas: `correos_seguir`, `correos_validar`, `correos_mis_envios`, `correos_codigo_postal`
(dirección, CP o lat/lon), `correos_comprobar_direccion`, `correos_destino`, `correos_zona`,
`correos_cerca`, `correos_oficinas` (con `abierta_a` y `cierra_despues`), `correos_puntos`,
`correos_citypaq`, `correos_buzones`. Todas son de solo lectura: el MCP puede leer tu lista de
envíos, pero no cambiarla.

## Límites conocidos

- **API no oficial.** Es la que usa `correos.es` por dentro. Si cambia, los comandos fallan con
  código 7 y hay que actualizar el parser.
- **Sin claves, nunca.** El JavaScript de la web lleva credenciales de cliente; este CLI no las usa.
  Si un endpoint pasa a exigirlas, el comando devuelve un error `blocked` (código 5) y punto.
- **Horario de sábado.** En diciembre de 2026 la API marca "SIN SERVICIO" el sábado en todas las
  oficinas de Madrid, Barcelona y Sevilla, incluidas las principales. `--sabado` filtra con ese
  dato y añade un `aviso`; confirma el horario en la `url` de la oficina.
- **Horarios calculados.** `--abierta-a`, `--cierra-despues` y `cierra_en_min` usan el horario
  publicado por Correos, en la hora del sitio (en Canarias, una hora menos). El domingo y los
  festivos nacionales y autonómicos usan el horario de "festivos". Los **festivos locales** no se
  conocen: un festivo local se calcula como un día normal.
- **`destino` es orientativo.** Se calcula con el CP y reglas generales; los umbrales y
  documentos los fija Correos/Aduanas y cambian.
- **`parado` solo descuenta los festivos nacionales**: no sabe en qué comunidad está el envío.
  Correos a veces no registra eventos durante días, sobre todo en envíos internacionales (y en
  los que salen de España con código S10 `…ES`, que usan el umbral nacional). Tómalo como aviso,
  no como prueba de pérdida.
- **Lugar ambiguo.** Para un lugar escrito se usa la primera sugerencia de Correos. Revisa
  `lugar.texto` en la respuesta; si no es lo que querías, pasa un CP o `--lat/--lon`.
- **No incluido:** aduanas, cambiar la entrega y la calculadora de precios. Las dos primeras piden
  datos del envío o son acciones; la calculadora rechaza llamadas que no vengan de su web.
- **Uso razonable.** Una petición cada 0,5 s como mínimo y `watch` no baja de 5 minutos. No uses el
  CLI para volcar en bloque oficinas o códigos postales: el aviso legal de Correos prohíbe
  reproducir sus contenidos sin autorización.

## Desarrollo

```bash
./scripts/check.sh                       # ruff, mypy y pytest con cobertura (offline)
CORREOS_LIVE=1 .venv/bin/python -m pytest -m live   # contra la API real
```

Para publicar una versión: sube `version` en `pyproject.toml`, cambia `## [Sin publicar]` por
`## [X.Y.Z] - fecha` en `CHANGELOG.md`, haz commit y crea el tag (`git tag -a vX.Y.Z -m "…"` y
`git push origin vX.Y.Z`). El workflow `publish` pasa los tests, sube el paquete a PyPI y crea la
release de GitHub con esa sección del CHANGELOG (o con el mensaje del tag si no la encuentra).
`./scripts/release-notes.sh X.Y.Z` enseña las notas que saldrán.

Las fixtures de `tests/fixtures/` son respuestas reales recortadas. En `offices_vigo.json` se ha
añadido a mano un horario de sábado a una oficina para poder probar `--sabado`.

## Licencia

MIT
