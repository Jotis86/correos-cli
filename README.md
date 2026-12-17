# correos-cli

CLI de solo lectura para **Correos** (España): seguimiento de envíos, códigos postales, oficinas,
Citypaq, buzones y puntos de conveniencia. **Sin cuenta, sin cookies y sin claves.** Salida JSON
por defecto, pensada para scripts y agentes.

```bash
correos seguir PQ0TST0000000000000001X
correos cp "Rúa Urzaiz 10 Vigo"
correos oficinas 36201 --abierta-ahora
correos citypaq "Plaza de España Vigo"
```

> No es un proyecto oficial de Correos ni está afiliado a la Sociedad Estatal Correos y Telégrafos.
> Usa la misma API interna que la web pública `correos.es`, que puede cambiar sin aviso.

## Instalación

```bash
uv tool install correos-cli            # solo CLI
uv tool install 'correos-cli[mcp]'     # con servidor MCP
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
| `correos validar CÓDIGO [CÓDIGO...]` | Comprueba el formato en local, sin llamar a Correos |
| `correos watch CÓDIGO [--intervalo 15m] [--webhook URL] [--once]` | Vigila un envío y avisa cuando cambia |
| `correos cp "dirección"` | Código postal de una dirección (`--detalle` añade núcleos de población) |
| `correos cp 36201` | Ficha del CP: municipio, provincia, núcleos y CP vecinos |
| `correos zona 36201 [--punto lat,lon \| --direccion "…"]` | Contorno GeoJSON del CP y si un punto cae dentro |
| `correos oficinas LUGAR [--abierta-ahora] [--sabado] [--cita-previa]` | Oficinas cercanas con horario y teléfono |
| `correos puntos LUGAR` | Puntos de conveniencia (comercios) para dejar o recoger paquetes |
| `correos citypaq LUGAR [--incluir-privados]` | Taquillas Citypaq cercanas |
| `correos buzones LUGAR` | Buzones más cercanos |
| `correos mcp` | Servidor MCP por stdio para agentes |

`LUGAR` puede ser un código postal (`36201`), una dirección (`"Gran Vía 1 Madrid"`), `--cp 36201`
o `--lat 42.23 --lon -8.72`. Todos los comandos de lugar aceptan `--radio METROS` y `--limit N`.

Opciones globales (van antes del comando):

- `--format table`: tabla para leer a mano. `--fields a,b,c` elige las columnas.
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

`abierta_ahora` lo calcula Correos. Un día sin servicio sale como `null` en `horario`.

### `correos watch`

Escribe una línea JSON por cada cambio (y la primera comprobación), y termina cuando el envío se
entrega (`--seguir-tras-entrega` para no parar). El intervalo mínimo es de 5 minutos.

```bash
correos watch PQ0TST0000000000000001X --intervalo 30m --webhook https://ntfy.sh/mi-tema
```

Para cron, `--once` hace una sola comprobación y compara con la anterior:

```cron
*/30 * * * * correos watch PQ0TST0000000000000001X --once --webhook https://ntfy.sh/mi-tema
```

El último estado visto se guarda en `~/.local/state/correos-cli/watch.json`
(`$CORREOS_STATE_DIR` para cambiarlo).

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

Herramientas: `correos_seguir`, `correos_validar`, `correos_codigo_postal`, `correos_zona`,
`correos_oficinas`, `correos_puntos`, `correos_citypaq`, `correos_buzones`. Todas son de solo
lectura.

## Límites conocidos

- **API no oficial.** Es la que usa `correos.es` por dentro. Si cambia, los comandos fallan con
  código 7 y hay que actualizar el parser.
- **Sin claves, nunca.** El JavaScript de la web lleva credenciales de cliente; este CLI no las usa.
  Si un endpoint pasa a exigirlas, el comando devuelve un error `blocked` (código 5) y punto.
- **Horario de sábado.** En diciembre de 2026 la API marca "SIN SERVICIO" el sábado en todas las
  oficinas de Madrid, Barcelona y Sevilla, incluidas las principales. `--sabado` filtra con ese
  dato y añade un `aviso`; confirma el horario en la `url` de la oficina.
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

Las fixtures de `tests/fixtures/` son respuestas reales recortadas. En `offices_vigo.json` se ha
añadido a mano un horario de sábado a una oficina para poder probar `--sabado`.

## Licencia

MIT
