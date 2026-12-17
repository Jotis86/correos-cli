# Seguridad

`correos-cli` solo consulta la API que usa la web pública de Correos. No hay credenciales,
sesiones, tokens ni acciones sobre envíos.

## Reportar un problema

Abre un aviso privado de seguridad en el repositorio o escribe a los mantenedores. No publiques
códigos de envío ni datos personales en un issue.

## Datos locales

En `~/.local/state/correos-cli/` (o `$CORREOS_STATE_DIR`):

- `envios.json`: tu lista de `mis-envios` (códigos y nombres que les pongas).
- `watch.json`: el último estado visto de cada envío vigilado.

Bórralos cuando quieras; no los subas a Git ni los adjuntes a issues.

## Alcance

- No se envía nada a terceros más allá de la consulta a Correos.
- Los avisos de `watch` (`--webhook`, `--ntfy`, `--telegram`) envían el código, el nombre que le
  pusiste y el último estado al servicio que elijas. Úsalos solo con servicios de confianza.
- Los temas de ntfy.sh son públicos: cualquiera que adivine el nombre lee los mensajes. Usa uno
  largo y aleatorio, o tu propio servidor.
- El token de Telegram se lee de `CORREOS_TELEGRAM_TOKEN`; el CLI no lo guarda ni lo imprime.
- El MCP es de solo lectura.
- Este proyecto no está afiliado a Correos.
