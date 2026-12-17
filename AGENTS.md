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
- El estado de `watch` contiene códigos de envío del usuario. No lo commitees.
- No inventes datos: si Correos no da un campo, sale `null`.

## Estructura

- `src/correos/http.py`: cliente httpx, reintentos y mapeo de "no encontrado" (204, 404 o 200 con
  `{"code": "404"}`).
- `src/correos/tracking.py`: validación local (UPU S10 con dígito de control, PAQ de 23) y
  normalización de eventos.
- `src/correos/postal.py`: sugerencias, ficha de CP, polígono ESRI -> GeoJSON y punto en polígono.
- `src/correos/places.py`: `/offices` devuelve oficinas, puntos, Citypaq y buzones de una vez; aquí
  se normalizan y se filtran con funciones puras.
- `src/correos/watch.py`: bucle, estado local y webhook.
- `src/correos/views.py`: JSON y tablas de texto. `cli.py`: Typer. `mcp.py`: adaptador opcional.
- `tests/fixtures/`: respuestas reales recortadas.

## Calidad

- La cobertura no debe bajar del 90 % (el adaptador MCP está excluido).
- Un endpoint nuevo necesita fixture real, tests offline, un test live y su entrada en README y
  `skills/correos/SKILL.md`.
