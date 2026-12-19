# correos-cli

CLI de solo lectura para Correos sin cuenta. Lee `README.md` antes de cambiar comportamiento.

## Comandos

- Ejecuta el CLI desde el checkout con `./scripts/run.sh ...` (pone `src/` en `PYTHONPATH`).
- No uses `uv run correos` para desarrollo: en macOS el `.pth` editable puede llevar `UF_HIDDEN`
  y Python 3.12+ lo ignora. Usa `./scripts/run.sh` o `./scripts/fix-venv.sh`.
- Prefiere `./scripts/sync.sh` a `uv sync`.
- Tests y lint: `./scripts/check.sh`. Live: `CORREOS_LIVE=1 .venv/bin/python -m pytest -m live`.

## Seguridad y ética

- **Nunca uses las claves de la web** (`client_id`, `client_secret`, clave de suscripción) aunque
  aparezcan en el JavaScript de correos.es. Si un endpoint las exige, el comando falla con
  `blocked` y se documenta.
- Solo lectura: nada de modificar entregas, pagar aduanas ni otras acciones.
- No añadas comandos que vuelquen en bloque oficinas, buzones o CP (el aviso legal lo prohíbe).
- Mantén el User-Agent honesto, el pacing (`config.PACING_SECONDS`) y el mínimo de `watch`.
- El estado (`watch.json`, `watch_pendientes.json`, `envios.json`) contiene códigos de envío del
  usuario. No lo commitees.
- El MCP lee `mis-envios` pero no lo modifica.
- No inventes datos: si Correos no da un campo, sale `null`.

## Estructura

- `src/correos/http.py`: cliente httpx, reintentos y mapeo de "no encontrado" (204, 404 o 200 con
  `{"code": "404"}`).
- `src/correos/tracking.py`: validación local (UPU S10 con dígito de control, PAQ de 23),
  normalización de eventos y `parado` (más de 48 h laborables sin eventos).
- `src/correos/postal.py`: sugerencias, ficha de CP, polígono ESRI -> GeoJSON y punto en polígono.
- `src/correos/postal.py` también tiene `check_address` (`comprobar`): solo acepta sugerencias con
  la misma calle, número y municipio/provincia. No lo relajes: la primera sugerencia de Correos
  a veces es de otro pueblo.
- `src/correos/destino.py`: territorio, impuesto y aduana por CP, sin red. No fijes umbrales de
  valor ni documentos: enlaza la información oficial.
- `src/correos/places.py`: `/offices` devuelve oficinas, puntos, Citypaq y buzones de una vez; aquí
  se normalizan y se filtran con funciones puras.
- `src/correos/hours.py`: interpreta horarios ("DE 08:30 A 20:30", "10:00-17:00"), `--abierta-a`
  y `cierra_en_min`. Funciones puras con `moment` inyectable; Canarias va con su hora.
- `src/correos/festivos.py`: festivos nacionales y autonómicos con la librería `holidays`, sin red;
  la comunidad sale del CP. `hours` los usa con el CP del sitio; `parado`, solo los nacionales.
- `src/correos/shipments.py`: lista local de `mis-envios` (`envios.json`).
- `src/correos/watch.py`: bucle sobre uno o varios envíos y estado local (`watch.json`). `Policy`
  decide qué se avisa (`--solo-fases`) y cuándo (`--silencio`); los avisos aplazados van a
  `watch_pendientes.json`. Un envío parado se avisa siempre.
- `src/correos/notify.py`: webhook, ntfy, Telegram y escritorio. Un aviso que falla no corta
  `watch`. El token de Telegram solo se lee de variables de entorno; no lo escribas en ficheros.
- `src/correos/views.py`: JSON y tablas de texto. `cli.py`: Typer. `mcp.py`: adaptador opcional.
- `tests/fixtures/`: respuestas reales recortadas.

## Calidad

- La cobertura no debe bajar del 90 % (el adaptador MCP está excluido).
- Cada cambio visible va en `CHANGELOG.md`, bajo `## [Sin publicar]`. Al publicar, esa sección
  pasa a `## [X.Y.Z] - fecha` y es la nota de la release.
- Un endpoint nuevo necesita fixture real, tests offline, un test live y su entrada en README y
  `skills/correos/SKILL.md`.
