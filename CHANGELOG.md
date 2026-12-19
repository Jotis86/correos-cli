# Cambios

Formato de [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Al publicar, la sección
`## [X.Y.Z]` de la versión se usa como notas de la release de GitHub.

## [0.4.0] - 2026-12-19

### Añadido

- Festivos nacionales y autonómicos sin red (librería `holidays`). `--abierta-a`,
  `--cierra-despues` y `cierra_en_min` usan el horario de "festivos" en un día festivo de la
  comunidad del sitio, que se deduce del CP. Los festivos locales siguen sin conocerse.
- `parado` no cuenta los festivos nacionales.
- `parado` tiene en cuenta el origen: 48 h laborables por defecto y 120 h en los envíos que
  vienen del extranjero (código S10 que no termina en `ES`). `--umbral-horas` lo cambia en
  `seguir`, `mis-envios` y `watch`, y la respuesta trae `umbral_parado_horas`.
- `watch --solo-fases 3,4`: avisa solo en esas fases. Un envío parado se avisa siempre.
- `watch --silencio 23:00-08:00`: los avisos de ese tramo se envían al acabar. Se guardan en
  `watch_pendientes.json`, así que también funciona con `--once` desde cron.
- `correos completion bash|zsh|fish`: script de autocompletado.
- MCP: `correos_seguir` acepta `umbral_horas`.

## [0.3.1] - 2026-12-19

- Publicación en PyPI con Trusted Publishing y release de GitHub automática.
- Instalación con Homebrew (`brew install Jotis86/tap/correos`).
- README: herramientas del MCP. La skill explica cómo instalar el CLI.

## [0.3.0] - 2026-12-17

- `comprobar`: dice si el CP de una dirección es el de Correos.
- `destino`: territorio, impuesto (IVA, IGIC, IPSI) y si hay aduana al enviar a un CP.
- `seguir`, `mis-envios` y `watch`: `dias_en_transito`, `horas_sin_movimiento` y `parado`.
- MCP: `correos_comprobar_direccion` y `correos_destino`.

## [0.2.0] - 2026-12-17

- `mis-envios`: lista local de envíos con nombre.
- `watch --todos` y avisos por escritorio, ntfy, Telegram y webhook.
- Horarios calculados: `--abierta-a`, `--cierra-despues` y `cierra_en_min`.
- `cerca`, `--format geojson`, `cp --lat/--lon` y `seguir --file`.

## [0.1.0] - 2026-12-17

- Primera versión: `seguir`, `validar`, `watch`, `cp`, `zona`, `oficinas`, `puntos`, `citypaq`,
  `buzones` y servidor MCP.
