# Seguridad

`correos-cli` solo consulta la API que usa la web pública de Correos. No hay credenciales,
sesiones, tokens ni acciones sobre envíos.

## Reportar un problema

Abre un aviso privado de seguridad en el repositorio o escribe a los mantenedores. No publiques
códigos de envío ni datos personales en un issue.

## Datos locales

`correos watch` guarda en `~/.local/state/correos-cli/watch.json` el código de cada envío vigilado
y su último estado. Bórralo cuando quieras; no lo subas a Git ni lo adjuntes a issues.

## Alcance

- No se envía nada a terceros más allá de la consulta a Correos.
- `watch --webhook` envía el estado del envío (código, fase y último evento) a la URL que indiques;
  úsalo solo con un endpoint de confianza.
- El MCP es de solo lectura.
- Este proyecto no está afiliado a Correos.
